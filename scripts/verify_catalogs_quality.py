"""Verify all 54 runtime Voice industries across the 44 supported locales."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
I18N = ROOT / "web/src/lib/i18n"

legacy = json.loads((I18N / "voice-industry-catalogs.generated.json").read_text(encoding="utf-8"))
extension = json.loads((I18N / "voice-industry-extensions.generated.json").read_text(encoding="utf-8"))
taxonomy = json.loads((ROOT / "web/src/lib/sectors/company-sector-taxonomy.generated.json").read_text(encoding="utf-8"))
expected_ids = {item["code"] for item in taxonomy["sectors"]}
assert len(expected_ids) == 54
assert set(legacy) == set(extension["locales"]) == set(taxonomy["locales"])
assert len(legacy) == 44

catalogs = {}
for locale, catalog in legacy.items():
    extra = extension["locales"][locale]
    assert not set(catalog["industries"]) & set(extra), locale
    assert set(extra) == set(extension["profiles"]), locale
    catalogs[locale] = {**catalog["industries"], **extra}
    assert set(catalogs[locale]) == expected_ids, locale

leaks = []
for loc, industries in catalogs.items():
    for ind_id, item in industries.items():
        caps = item["suggestedCapabilities"]
        if not item["name"].strip() or not item["desc"].strip():
            leaks.append((loc, ind_id, "EMPTY LABEL"))
        if len(caps) < 3 or len(set(caps)) != len(caps) or not all(c.strip() for c in caps):
            leaks.append((loc, ind_id, "INCOMPLETE CAPABILITIES"))
        if loc in ("en", "en-GB", "fr", "fr-FR"):
            continue
        for source in ("en", "fr"):
            matches = set(caps) & set(catalogs[source][ind_id]["suggestedCapabilities"])
            if matches:
                leaks.append((loc, ind_id, f"{source.upper()}_LEAK: {matches}"))

if leaks:
    for leak in leaks[:20]:
        print(leak)
    raise SystemExit(f"FAILED: {len(leaks)} catalog quality failures")

print(f"SUCCESS: 54 industries × 44 locales; no exact FR/EN capability leaks across 40 non-EN/FR locales.")
