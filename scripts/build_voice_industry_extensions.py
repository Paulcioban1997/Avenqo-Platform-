"""Build localized Voice suggestions for AVENQO's 24 additional sectors.

Actions are explicitly translated, scoped to a localized business activity,
and are suggestions only; they do not grant access to records or tools.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.company_sector_extensions import EXTENDED_SECTORS, extension_labels

ACTIONS = ("description", "information", "request", "schedule", "documents", "routing", "status", "quote", "incident")
VARIANTS = {"fr-FR": "fr", "en-GB": "en", "ar-EG": "ar"}

# category, icon, existing representative stock-image ID, four scoped actions
# Each action's index points to the sector's first (0) or second (1) subactivity.
PROFILES = {
    "forestry": ("professional", "🌲", "agriculture", (("quote", 0), ("schedule", 0), ("information", 1), ("request", 1))),
    "fish_aquaculture": ("professional", "🐟", "agriculture", (("request", 0), ("status", 0), ("information", 1), ("quote", 1))),
    "mining_resources": ("professional", "⛏️", "manufacturing", (("documents", 0), ("incident", 0), ("quote", 1), ("routing", 1))),
    "energy_utilities": ("professional", "⚡", "manufacturing", (("request", 0), ("schedule", 0), ("incident", 1), ("routing", 1))),
    "environment_waste": ("professional", "♻️", "cleaning_services", (("schedule", 0), ("information", 0), ("incident", 1), ("quote", 1))),
    "architecture_engineering": ("property", "📐", "construction", (("schedule", 0), ("quote", 0), ("documents", 1), ("status", 1))),
    "civil_infrastructure": ("property", "🏗️", "construction", (("status", 0), ("incident", 0), ("documents", 1), ("routing", 1))),
    "online_commerce": ("commerce", "🛒", "retail", (("information", 0), ("status", 0), ("request", 1), ("routing", 1))),
    "banking": ("finance_legal", "🏦", "finance", (("information", 0), ("schedule", 0), ("documents", 1), ("routing", 1))),
    "accountancy": ("finance_legal", "🧾", "finance", (("documents", 0), ("status", 0), ("schedule", 1), ("routing", 1))),
    "scientific_research": ("professional", "🔬", "education", (("documents", 0), ("schedule", 0), ("request", 1), ("routing", 1))),
    "artificial_intelligence": ("professional", "🧠", "it_services", (("request", 0), ("quote", 0), ("status", 1), ("schedule", 1))),
    "robotics": ("professional", "🤖", "manufacturing", (("quote", 0), ("schedule", 0), ("incident", 1), ("status", 1))),
    "cybersecurity": ("professional", "🔐", "it_services", (("schedule", 0), ("request", 0), ("incident", 1), ("routing", 1))),
    "media_journalism": ("professional", "📰", "telecom", (("request", 0), ("routing", 0), ("schedule", 1), ("information", 1))),
    "aviation_aerospace": ("transport", "✈️", "transport", (("information", 0), ("routing", 0), ("documents", 1), ("request", 1))),
    "maritime": ("transport", "⚓", "transport", (("status", 0), ("documents", 0), ("schedule", 1), ("routing", 1))),
    "rail": ("transport", "🚆", "transport", (("quote", 0), ("status", 0), ("information", 1), ("routing", 1))),
    "arts_entertainment": ("hospitality", "🎭", "events", (("information", 0), ("request", 0), ("schedule", 1), ("routing", 1))),
    "fashion_textile": ("commerce", "🧵", "retail", (("schedule", 0), ("quote", 0), ("status", 1), ("request", 1))),
    "private_security": ("professional", "🛡️", "insurance", (("request", 0), ("schedule", 0), ("incident", 1), ("routing", 1))),
    "community_nonprofit": ("professional", "🤝", "hr_recruitment", (("information", 0), ("schedule", 0), ("request", 1), ("routing", 1))),
    "home_services": ("property", "🏠", "cleaning_services", (("quote", 0), ("schedule", 0), ("request", 1), ("routing", 1))),
    "crafts": ("commerce", "🛠️", "manufacturing", (("quote", 0), ("request", 0), ("schedule", 1), ("status", 1))),
}

OUTPUT = ROOT / "web/src/lib/i18n/voice-industry-extensions.generated.json"

def build() -> dict:
    rows = {}
    for line in Path(__file__).with_name("voice_industry_extension_actions.txt").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        locale, *values = line.split("|")
        if locale in rows or len(values) != len(ACTIONS) or not all(value.strip() for value in values):
            raise ValueError(f"Invalid Voice action translations: {locale}")
        rows[locale] = dict(zip(ACTIONS, values, strict=True))
    locales = set(extension_labels(EXTENDED_SECTORS[0][0]))
    if set(rows) != locales - set(VARIANTS) or set(PROFILES) != {entry[0] for entry in EXTENDED_SECTORS}:
        raise ValueError("Voice profiles or locale translations incomplete")
    profiles = {
        key: {
            "imageFrom": value[2],
            "capabilityModules": [
                "retail" if key == "online_commerce" and action in {"request", "status"} else
                "crm" if action in {"request", "schedule", "quote"} else None
                for action, _ in value[3]
            ],
        }
        for key, value in PROFILES.items()
    }
    catalogs = {}
    for locale in sorted(locales):
        phrases = rows[VARIANTS.get(locale, locale)]
        industries = {}
        for entry in EXTENDED_SECTORS:
            code = entry[0]
            category, icon, _, actions = PROFILES[code]
            activities = [extension_labels(code, i)[locale] for i in range(2)]
            industries[code] = {
                "name": extension_labels(code)[locale],
                "desc": f"{phrases['description']} : {activities[0]} · {activities[1]}",
                "category": category,
                "icon": icon,
                "suggestedCapabilities": [f"{phrases[action]} : {activities[index]}" for action, index in actions],
            }
        catalogs[locale] = industries
    return {"profiles": profiles, "locales": catalogs}

def render() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=2) + "\n"

def write() -> None:
    OUTPUT.write_text(render(), encoding="utf-8")

if __name__ == "__main__":
    if "--check" in sys.argv:
        if OUTPUT.read_text(encoding="utf-8") != render():
            raise SystemExit("Voice industry extension catalog is stale")
    else:
        write()
