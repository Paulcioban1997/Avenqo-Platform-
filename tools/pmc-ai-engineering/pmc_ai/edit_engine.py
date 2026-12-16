"""Structured edit engine with unique-match enforcement.

Replaces free-form diff/"SEARCH/REPLACE" application (the source of OpenCode
"Invalid or ambiguous edit" and Aider SEARCH/REPLACE failures) with a strict,
validated, all-or-nothing contract:

  {"edits": [
     {"op": "replace", "path": "a/b.py", "search": "old", "replace": "new"},
     {"op": "create",  "path": "a/new.py", "content": "..."},
     {"op": "delete",  "path": "a/old.py"}
  ]}

Rules: `search` must match EXACTLY ONCE (0 or >1 matches is an error that tells the
caller what to fix); paths are confined to the repo root; secret files and .git are
never writable; BOM and CRLF/LF conventions of each file are preserved; every edit is
validated in memory first and files are written atomically (rollback on failure).
"""
from __future__ import annotations

import difflib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from .scrub import is_secret_path
from .util import atomic_write_bytes

BOM = b"\xef\xbb\xbf"
MAX_EDITS = 200
MAX_FILE_BYTES = 2_000_000


class EditError(Exception):
    def __init__(self, code: str, message: str, index: int | None = None, path: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.index = index
        self.path = path

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": str(self), "edit_index": self.index, "path": self.path}


@dataclass
class Applied:
    path: str
    op: str
    fuzzy: str = ""


@dataclass
class EditResult:
    applied: list[Applied] = field(default_factory=list)
    files_changed: list[str] = field(default_factory=list)


def _is_windows_junction_or_symlink(path: Path) -> bool:
    """True for symlinks and Windows directory junctions (reparse points)."""
    try:
        if path.is_symlink():
            return True
    except OSError:
        return False
    if os.name != "nt":
        return False
    try:
        import ctypes
        GetFileAttributesW = ctypes.windll.kernel32.GetFileAttributesW  # type: ignore[attr-defined]
        INVALID = 0xFFFFFFFF
        FILE_ATTRIBUTE_REPARSE_POINT = 0x400
        attrs = GetFileAttributesW(str(path))
        if attrs == INVALID:
            return False
        return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)
    except Exception:  # noqa: BLE001
        return False


def safe_relpath(root: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel.strip():
        raise EditError("bad_path", "path must be a non-empty string")
    norm = rel.replace("\\", "/")
    p = PurePosixPath(norm)
    if p.is_absolute() or re.match(r"^[A-Za-z]:", norm) or ".." in p.parts:
        raise EditError("path_escape", f"path escapes repository root: {rel}", path=rel)
    if ".git" in p.parts:
        raise EditError("forbidden_path", f"writing inside .git is forbidden: {rel}", path=rel)
    if is_secret_path(norm):
        raise EditError("secret_path", f"secret-like files are never editable: {rel}", path=rel)
    root_r = root.resolve()
    # Walk each path component: refuse symlink/junction hops that escape the repo (T05).
    cur = root_r
    for part in p.parts:
        cur = cur / part
        if _is_windows_junction_or_symlink(cur) or cur.is_symlink():
            try:
                target = cur.resolve()
            except OSError as exc:
                raise EditError("symlink_unresolvable", f"cannot resolve reparse point: {rel}", path=rel) from exc
            if root_r != target and root_r not in target.parents:
                raise EditError("symlink_escape", f"symlink/junction escapes repository root: {rel}", path=rel)
    full = (root_r / Path(*p.parts)).resolve()
    if root_r != full and root_r not in full.parents:
        raise EditError("path_escape", f"path resolves outside repository root: {rel}", path=rel)
    return full


def _split(data: bytes) -> tuple[bool, str, str]:
    """Return (has_bom, eol, text-with-LF-only)."""
    has_bom = data.startswith(BOM)
    if has_bom:
        data = data[len(BOM):]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EditError("not_utf8", "file is not valid UTF-8; refusing to edit") from exc
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    eol = "\r\n" if crlf > lf else "\n"
    return has_bom, eol, text.replace("\r\n", "\n")


def _join(has_bom: bool, eol: str, text: str) -> bytes:
    if eol == "\r\n":
        text = text.replace("\n", "\r\n")
    raw = text.encode("utf-8")
    return BOM + raw if has_bom else raw


def _norm_incoming(s: str) -> str:
    return s.lstrip("\ufeff").replace("\r\n", "\n")


def _find_unique(text: str, search: str, idx: int, path: str) -> tuple[int, int, str]:
    """Return (start, end, fuzzy_note). Exact unique match first, then trailing-whitespace tolerant unique match."""
    count = text.count(search)
    if count == 1:
        s = text.index(search)
        return s, s + len(search), ""
    if count > 1:
        raise EditError("ambiguous_match", f"search text matches {count} times in {path}; add surrounding lines to make it unique", idx, path)
    # trailing-whitespace tolerant (still must be unique)
    t_lines = text.split("\n")
    s_lines = search.split("\n")
    strip = lambda ls: [x.rstrip() for x in ls]  # noqa: E731
    t_s, s_s = strip(t_lines), strip(s_lines)
    n = len(s_s)
    hits = [i for i in range(len(t_s) - n + 1) if t_s[i:i + n] == s_s] if n and any(x.strip() for x in s_s) else []
    if len(hits) == 1:
        i = hits[0]
        start = sum(len(x) + 1 for x in t_lines[:i])
        end = start + sum(len(x) + 1 for x in t_lines[i:i + n]) - 1
        return start, end, "trailing_whitespace"
    if len(hits) > 1:
        raise EditError("ambiguous_match", f"search text matches {len(hits)} times (ignoring trailing whitespace) in {path}", idx, path)
    first = next((x.strip() for x in s_lines if x.strip()), "")
    near = difflib.get_close_matches(first, [x.strip() for x in t_lines if x.strip()], n=1, cutoff=0.6) if first else []
    hint = f"; closest existing line: {near[0][:120]!r}" if near else ""
    raise EditError("no_match", f"search text not found in {path}{hint}", idx, path)


def validate_edits(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict) and "edits" in raw:
        raw = raw["edits"]
    if not isinstance(raw, list) or not raw:
        raise EditError("bad_schema", "edits must be a non-empty list")
    if len(raw) > MAX_EDITS:
        raise EditError("too_many_edits", f"at most {MAX_EDITS} edits per mission step")
    out: list[dict[str, Any]] = []
    for i, e in enumerate(raw):
        if not isinstance(e, dict):
            raise EditError("bad_schema", "each edit must be an object", i)
        op = e.get("op")
        allowed = {"replace": {"op", "path", "search", "replace"}, "create": {"op", "path", "content"}, "delete": {"op", "path"}}
        if op not in allowed:
            raise EditError("bad_op", f"unknown op {op!r}; expected replace|create|delete", i)
        extra = set(e) - allowed[op]
        if extra:
            raise EditError("bad_schema", f"unexpected keys for {op}: {sorted(extra)}", i)
        req = allowed[op] - {"op"}
        for k in req:
            if k not in e or not isinstance(e[k], str):
                raise EditError("bad_schema", f"{op} edit requires string field {k!r}", i)
        if op == "replace" and e["search"] == "":
            raise EditError("empty_search", "search must not be empty (use create for new files)", i, e["path"])
        out.append(e)
    return out


def apply_edits(root: Path, raw_edits: Any, dry_run: bool = False) -> EditResult:
    edits = validate_edits(raw_edits)
    root = Path(root)
    staged: dict[Path, bytes | None] = {}
    original: dict[Path, bytes | None] = {}
    result = EditResult()

    def current(full: Path) -> bytes | None:
        if full in staged:
            return staged[full]
        if full.exists():
            if full.is_dir():
                raise EditError("is_dir", f"{full} is a directory")
            return full.read_bytes()
        return None

    for i, e in enumerate(edits):
        rel = e["path"]
        full = safe_relpath(root, rel)
        if full not in original:
            original[full] = full.read_bytes() if full.exists() and full.is_file() else None
        op = e["op"]
        if op == "create":
            if current(full) is not None:
                raise EditError("exists", f"create refused, file already exists: {rel} (use replace)", i, rel)
            content = e["content"]
            if len(content.encode("utf-8")) > MAX_FILE_BYTES:
                raise EditError("too_large", f"content too large for {rel}", i, rel)
            staged[full] = _join(False, "\n", _norm_incoming(content))
            result.applied.append(Applied(rel, op))
        elif op == "delete":
            if current(full) is None:
                raise EditError("missing", f"delete refused, file not found: {rel}", i, rel)
            staged[full] = None
            result.applied.append(Applied(rel, op))
        else:
            data = current(full)
            if data is None:
                raise EditError("missing", f"replace refused, file not found: {rel}", i, rel)
            if len(data) > MAX_FILE_BYTES:
                raise EditError("too_large", f"file too large to edit safely: {rel}", i, rel)
            has_bom, eol, text = _split(data)
            search = _norm_incoming(e["search"])
            repl = _norm_incoming(e["replace"])
            start, end, note = _find_unique(text, search, i, rel)
            new_text = text[:start] + repl + text[end:]
            staged[full] = _join(has_bom, eol, new_text)
            result.applied.append(Applied(rel, op, note))

    changed = [f for f, b in staged.items() if b != original.get(f)]
    result.files_changed = sorted({str(f.relative_to(root.resolve())).replace("\\", "/") for f in changed})
    if dry_run:
        return result

    written: list[Path] = []
    try:
        for full, data in staged.items():
            if data == original.get(full):
                continue
            if data is None:
                full.unlink()
            else:
                atomic_write_bytes(full, data)
            written.append(full)
    except BaseException:
        for full in written:
            orig = original.get(full)
            if orig is None:
                full.unlink(missing_ok=True)
            else:
                atomic_write_bytes(full, orig)
        raise
    return result


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_model_edits(text: str) -> list[dict[str, Any]]:
    """Extract and validate the edit list from raw model output (handles fences, BOM, prose around JSON)."""
    text = text.lstrip("\ufeff").strip()
    candidates: list[str] = [text]
    candidates += [m.group(1).strip() for m in _FENCE.finditer(text)]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    start, end = text.find("["), text.rfind("]")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    last: Exception | None = None
    for c in candidates:
        try:
            return validate_edits(json.loads(c))
        except (json.JSONDecodeError, EditError) as exc:
            last = exc
    raise EditError("bad_model_output", f"model output is not a valid structured edit list: {last}")
