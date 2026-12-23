from urllib.parse import urlsplit

import pytest

from backend.app.services.official_tax_sources import official_tax_source


@pytest.mark.parametrize("country,code,year", [
    ("CA", "T4", 2025), ("CA", "T2", 2027), ("US", "T4", 2026),
    ("CA", "UNVERIFIED", 2026), ("CA", "T4?company_id=private", 2026),
])
def test_unverified_match_never_invents_an_official_edition(country, code, year):
    assert official_tax_source(country, code, year) is None


def test_public_originals_are_static_and_do_not_claim_filing_or_population():
    for code in ("T2", "T4", "T5018", "CO-17", "RL-1"):
        source = official_tax_source("CA", code, 2026)
        assert source is not None
        assert source["document_kind"] == "government_blank_original"
        assert source["automatic_population_supported"] is False
        assert source["government_submission_supported"] is False
        for key in ("page_fr", "page_en", "pdf_fr", "pdf_en"):
            url = urlsplit(source[key])
            assert url.scheme == "https"
            assert url.hostname in {"www.canada.ca", "www.revenuquebec.ca"}
            assert not url.query and not url.fragment and not url.username
        source["pdf_languages"].append("not-an-official-language")
        assert "not-an-official-language" not in official_tax_source("CA", code, 2026)["pdf_languages"]
