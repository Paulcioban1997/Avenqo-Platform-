"""Copy the company-space data-mode strings from shared/locales/global_v3.json into the Flutter catalogs.

The web reads global_v3.json directly; Flutter cannot load files outside its package, so this keeps
both clients on the same wording. Run from the repository root after editing global_v3.json:

    python3 frontend/scripts/sync_data_mode_strings.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GLOBAL_V3 = ROOT / "shared" / "locales" / "global_v3.json"
CATALOGS = ROOT / "frontend" / "assets" / "i18n"

# Flutter key -> English key in global_v3.json.
DATA_MODE_KEYS: dict[str, str] = {
    "modesLabel": "Data modes",
    "globalLabel": "Global Data",
    "liveLabel": "Real-Time Data",
    "historyLabel": "Historical Data",
    "globalDescription": "Your company’s sites whose location is already stored.",
    "liveDescription": "Authorized events, sector activity and synchronization status.",
    "historyDescription": "Imported documents, periods, reports and selected sources.",
    "snapshotNotice": "An imported file is a snapshot, not a real-time feed.",
    "noInventedCoordinates": "No coordinates are invented.",
    "storedSites": "Stored sites",
    "country": "Country",
    "city": "City",
    "timezone": "Timezone",
    "dayNight": "Day / night",
    "daytime": "Daytime",
    "nightTime": "Night-time",
    "siteData": "Data for this site",
    "openLive": "Open real-time data",
    "openHistory": "Open historical data",
    "noSites": "No company has explicit business coordinates yet. No fictional marker is displayed.",
    "enterCity": "Enter the official city",
    "mapUnavailable": "The stored-site map is unavailable.",
    "refresh": "Refresh",
    "industry": "Industry",
    "notProvided": "not provided",
    "humanResources": "Human Resources",
}

# Regional catalogues kept on disk for older installs reuse their base language.
LEGACY_ALIASES = {
    "fr-CA": "fr",
    "en-US": "en",
    "es-ES": "es",
    "es-LatAm": "es",
    "pt-PT": "pt",
    "pt-BR": "pt",
}


def main() -> None:
    global_v3: dict[str, dict[str, str]] = json.loads(GLOBAL_V3.read_text(encoding="utf-8"))
    for path in sorted(CATALOGS.glob("*.json")):
        code = path.stem
        if code.startswith("_"):
            continue
        source = global_v3[LEGACY_ALIASES.get(code, code)]
        catalog = json.loads(path.read_text(encoding="utf-8"))
        catalog["dataModes"] = {key: source[english] for key, english in DATA_MODE_KEYS.items()}
        catalog.setdefault("agents", {})["hrName"] = source["Human Resources"]
        path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
