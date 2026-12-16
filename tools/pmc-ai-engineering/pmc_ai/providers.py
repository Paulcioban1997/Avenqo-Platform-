"""Model providers: local Ollama over HTTP and external CLIs (e.g. Codex) with quota detection."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from .router import ModelSpec, Router
from .scrub import scrub_secrets
from .state import Store


class ProviderError(Exception):
    pass


class ProviderUnavailable(ProviderError):
    """Cannot connect / model missing / server down (retry later or fail over)."""


class ProviderTimeout(ProviderError):
    pass


class QuotaExceeded(ProviderError):
    def __init__(self, message: str, retry_after_s: float = 5 * 3600) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


QUOTA_PATTERNS = re.compile(r"(?i)(rate.?limit|quota|usage limit|too many requests|\b429\b|credits? (?:exhausted|depleted)|limit reached)")


class OllamaProvider:
    def __init__(self, base_url: str = "http://127.0.0.1:11434", timeout_s: float = 600.0, num_ctx: int = 8192,
                 keep_alive: str = "5m", num_gpu: int | None = None, heavy_num_gpu: int | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.num_ctx = num_ctx
        self.keep_alive = keep_alive
        # RAM/VRAM routing on small GPUs: heavy models (e.g. 30B on 8GB VRAM) must not try full CUDA load.
        self.num_gpu = num_gpu
        self.heavy_num_gpu = heavy_num_gpu

    def _post(self, path: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
        req = urllib.request.Request(self.base_url + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8-sig"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ProviderUnavailable(f"model not found on Ollama: {body.get('model')}") from exc
            raise ProviderUnavailable(f"Ollama HTTP {exc.code}") from exc
        except TimeoutError as exc:
            raise ProviderTimeout(f"Ollama timed out after {timeout}s") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise ProviderTimeout(f"Ollama timed out after {timeout}s") from exc
            raise ProviderUnavailable(f"Ollama unreachable: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise ProviderUnavailable("Ollama returned invalid JSON") from exc

    def list_models(self) -> set[str]:
        try:
            with urllib.request.urlopen(self.base_url + "/api/tags", timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8-sig"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderUnavailable(f"Ollama unreachable: {exc}") from exc
        return {m["name"] for m in data.get("models", [])} | {m["name"].split(":")[0] for m in data.get("models", [])}

    def chat(self, model: ModelSpec, messages: list[dict[str, str]], *, json_mode: bool = False,
             timeout_s: float | None = None) -> str:
        opts: dict[str, Any] = {
            "num_ctx": min(model.ctx, self.num_ctx) if self.num_ctx else model.ctx,
            "temperature": 0.1,
        }
        gpu = self.heavy_num_gpu if model.heavy and self.heavy_num_gpu is not None else self.num_gpu
        if gpu is not None:
            opts["num_gpu"] = int(gpu)
        body: dict[str, Any] = {
            "model": model.name, "messages": messages, "stream": False, "keep_alive": self.keep_alive,
            "options": opts,
        }
        if json_mode:
            body["format"] = "json"
        data = self._post("/api/chat", body, timeout_s or self.timeout_s)
        content = (data.get("message") or {}).get("content")
        if not isinstance(content, str):
            raise ProviderUnavailable("Ollama response without message.content")
        return content


class ExternalCliProvider:
    """Runs a configured CLI (argv from local config, never from missions). Prompt goes via stdin."""

    ENV_ALLOW = ("PATH", "SYSTEMROOT", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "CODEX_HOME",
                 "OPENAI_API_KEY", "LANG")

    def __init__(self, argv: list[str], timeout_s: float = 900.0, workdir: str | None = None) -> None:
        if not argv or not all(isinstance(a, str) for a in argv):
            raise ValueError("argv must be a non-empty list of strings")
        self.argv = argv
        self.timeout_s = timeout_s
        self.workdir = workdir

    def chat(self, model: ModelSpec, messages: list[dict[str, str]], *, json_mode: bool = False,
             timeout_s: float | None = None) -> str:
        prompt = "\n\n".join(f"[{m['role']}]\n{m['content']}" for m in messages)
        env = {k: v for k, v in os.environ.items() if k in self.ENV_ALLOW}
        try:
            cp = subprocess.run(self.argv, input=prompt, capture_output=True, text=True, encoding="utf-8",
                                timeout=timeout_s or self.timeout_s, cwd=self.workdir, env=env, shell=False)
        except FileNotFoundError as exc:
            raise ProviderUnavailable(f"external CLI not found: {self.argv[0]}") from exc
        except subprocess.TimeoutExpired as exc:
            raise ProviderTimeout(f"external CLI timed out after {exc.timeout}s") from exc
        combined = (cp.stderr or "") + "\n" + (cp.stdout or "")
        if cp.returncode != 0:
            if QUOTA_PATTERNS.search(combined):
                raise QuotaExceeded(scrub_secrets(combined[-300:]))
            raise ProviderUnavailable(f"external CLI exit {cp.returncode}: {scrub_secrets(combined[-300:])}")
        if QUOTA_PATTERNS.search(cp.stderr or "") and not (cp.stdout or "").strip():
            raise QuotaExceeded(scrub_secrets((cp.stderr or "")[-300:]))
        return cp.stdout


def call_with_failover(router: Router, store: Store, size: str, messages: list[dict[str, str]], providers: dict[str, Any], *,
                       owner: str, json_mode: bool = True, clock: Callable[[], float] = time.time) -> dict[str, Any]:
    """Try candidates in order. Quota errors flip the provider to 'exhausted' so later calls skip it.

    Returns {text, model, provider, degraded, attempts:[...]}. Raises ProviderUnavailable if every candidate failed
    and QuotaExceeded is never fatal while a local candidate remains.
    """
    plan = router.plan(size)
    attempts: list[dict[str, str]] = []
    busy = 0
    for cand in plan.candidates:
        m = cand.model
        prov = providers.get(m.provider)
        if prov is None:
            attempts.append({"model": m.name, "result": "no_provider"})
            continue
        if not router.acquire_model(m, owner):
            attempts.append({"model": m.name, "result": "heavy_model_busy"})
            busy += 1
            continue
        try:
            text = prov.chat(m, messages, json_mode=json_mode)
            return {"text": text, "model": m.name, "provider": m.provider, "degraded": cand.degraded,
                    "split_recommended": plan.split_recommended, "attempts": attempts}
        except QuotaExceeded as exc:
            store.mark_quota_exhausted(m.provider, clock() + exc.retry_after_s, str(exc))
            attempts.append({"model": m.name, "result": "quota_exceeded"})
        except (ProviderUnavailable, ProviderTimeout) as exc:
            attempts.append({"model": m.name, "result": f"{type(exc).__name__}: {scrub_secrets(str(exc))[:160]}"})
        finally:
            router.release_model(m, owner)
    err = ProviderUnavailable("no model produced an answer: " + json.dumps(attempts))
    err.busy = busy  # type: ignore[attr-defined]
    raise err
