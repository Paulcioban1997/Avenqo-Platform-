"""`python -m pmc_ai.engines status [--size S|M|L|XL]`: which engines are usable here, and what would be selected. Read-only."""
from __future__ import annotations

import argparse
import json
import sys

from ..config import load_config
from ..runtime import build
from .supervisor import build_supervisor


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pmc_ai.engines")
    ap.add_argument("command", choices=["status"])
    ap.add_argument("--config", default=None)
    ap.add_argument("--size", default="M", choices=["S", "M", "L", "XL"])
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    _store, orch, _app = build(cfg)
    sup = orch.engines or build_supervisor(cfg, orch.store, router=orch.router, providers=orch.providers, installed=None)
    print(json.dumps(sup.status(a.size), indent=1, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
