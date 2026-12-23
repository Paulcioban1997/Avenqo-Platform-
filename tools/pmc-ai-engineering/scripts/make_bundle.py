"""Build a deterministic release bundle (zip, STORED, fixed timestamps, LF line endings) + MANIFEST.json.

Same source tree => same SHA-256 on any machine, so the hash printed by CI can be compared with the hash
you compute locally before running Update-PmcAi.ps1.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDE_DIRS = ["pmc_ai", "windows", "n8n", "config", "scripts", "docs"]
INCLUDE_FILES = ["pyproject.toml", "README.md"]
TEXT_EXT = {".py", ".ps1", ".json", ".md", ".toml", ".txt", ".yml"}
EXCLUDE_PARTS = {"__pycache__", ".pytest_cache"}


def collect() -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    paths = [ROOT / f for f in INCLUDE_FILES]
    for d in INCLUDE_DIRS:
        paths += [p for p in (ROOT / d).rglob("*") if p.is_file()]
    for p in paths:
        rel = p.relative_to(ROOT).as_posix()
        if EXCLUDE_PARTS & set(p.parts) or p.suffix == ".pyc":
            continue
        data = p.read_bytes()
        if p.suffix in TEXT_EXT:
            data = data.replace(b"\r\n", b"\n")
        files[rel] = data
    return files


def build(out_dir: Path, version: str) -> tuple[Path, str]:
    files = collect()
    manifest = {"name": "pmc-ai-engineering", "version": version,
                "files": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())}}
    mbytes = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
    out_dir.mkdir(parents=True, exist_ok=True)
    zpath = out_dir / f"pmc-ai-engineering-{version}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as z:
        for name, data in [("MANIFEST.json", mbytes), *sorted(files.items())]:
            zi = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_STORED
            z.writestr(zi, data)
    return zpath, hashlib.sha256(zpath.read_bytes()).hexdigest()


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from pmc_ai import __version__
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist"))
    a = ap.parse_args()
    z, h = build(Path(a.out), __version__)
    print(f"bundle: {z}\nsha256: {h}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
