"""A tiny GitHub REST double served over a REAL local HTTP socket, so the production GitHubApi client (urllib, headers, JSON,
error mapping) is exercised for real. What is simulated: GitHub's behaviour (it is not GitHub). Branch tips come from the
real local bare git remote used by the test, so PR head shas are genuine commit ids."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class FakeGitHub:
    def __init__(self, bare_path, repo: str = "owner/proj", base: str = "integration/test") -> None:
        self.bare, self.repo, self.base = str(bare_path), repo, base
        self.prs: dict[int, dict] = {}
        self.merge_mode = "ok"  # ok | blocked | conflict
        self.requests: list[dict] = []
        self.head_override: dict[int, str] = {}
        self.base_override: dict[int, str] = {}
        self._lock = threading.Lock()
        owner = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                return

            def _reply(self, code, body):
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _body(self):
                n = int(self.headers.get("Content-Length", "0"))
                return json.loads(self.rfile.read(n) or b"{}") if n else {}

            def _handle(self, method):
                u = urlparse(self.path)
                body = self._body() if method in ("POST", "PUT") else {}
                with owner._lock:
                    owner.requests.append({"method": method, "path": u.path, "query": u.query, "body": body,
                                           "auth": self.headers.get("Authorization", "")})
                    code, res = owner._route(method, u.path, parse_qs(u.query), body)
                self._reply(code, res)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def do_PUT(self):
                self._handle("PUT")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()

    def _tip(self, branch: str) -> str | None:
        cp = subprocess.run(["git", "--git-dir", self.bare, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], capture_output=True, text=True)
        return cp.stdout.strip() or None

    def _render(self, n: int) -> dict:
        pr = self.prs[n]
        head_sha = self.head_override.get(n) or self._tip(pr["head"]) or "0" * 40
        return {"number": n, "html_url": f"https://github.com/{self.repo}/pull/{n}", "state": pr["state"], "merged": pr["merged"],
                "draft": pr["draft"], "title": pr["title"], "head": {"ref": pr["head"], "sha": head_sha},
                "base": {"ref": self.base_override.get(n, pr["base"])}, "merge_commit_sha": pr.get("merge_commit_sha")}

    def _route(self, method, path, query, body):
        m = re.fullmatch(rf"/repos/{re.escape(self.repo)}/pulls(?:/(\d+))?(/merge)?", path)
        if not m:
            return 404, {"message": "Not Found"}
        n, merge = (int(m.group(1)) if m.group(1) else None), bool(m.group(2))
        if method == "GET" and n is None:
            head = query.get("head", [""])[0].split(":", 1)[-1]
            return 200, [self._render(k) for k, v in self.prs.items() if v["head"] == head]
        if method == "POST" and n is None:
            if self._tip(body["head"]) is None:
                return 422, {"message": "Validation Failed: head branch does not exist"}
            k = len(self.prs) + 1
            self.prs[k] = {"head": body["head"], "base": body["base"], "title": body["title"], "body": body["body"], "state": "open",
                           "merged": False, "draft": bool(body.get("draft"))}
            return 201, self._render(k)
        if method == "GET" and n in self.prs and not merge:
            return 200, self._render(n)
        if method == "PUT" and merge and n in self.prs:
            pr, cur = self.prs[n], self._render(n)
            if body.get("sha") != cur["head"]["sha"]:
                return 409, {"message": "Head branch was modified. Review and try the merge again."}
            if self.merge_mode == "blocked":
                return 405, {"message": "At least 1 approving review is required by reviewers with write access."}
            if self.merge_mode == "conflict":
                return 409, {"message": "Merge conflict"}
            pr["merged"], pr["state"] = True, "closed"
            pr["merge_commit_sha"] = hashlib.sha1(("merge:" + cur["head"]["sha"]).encode()).hexdigest()
            return 200, {"merged": True, "sha": pr["merge_commit_sha"], "message": "Pull Request successfully merged"}
        return 404, {"message": "Not Found"}

    def human_merge(self, n: int) -> str:
        pr = self.prs[n]
        pr["merged"], pr["state"] = True, "closed"
        pr["merge_commit_sha"] = hashlib.sha1(("human:" + str(n)).encode()).hexdigest()
        return pr["merge_commit_sha"]
