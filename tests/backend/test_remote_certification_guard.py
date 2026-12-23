from tests.remote_certification_guard import refuse_production_url


def test_production_hosts_are_refused():
    for url in (
        "https://avenqo.ca/pricing",
        "https://www.avenqo.ca/",
        "https://api.avenqo.ca/health",
        "https://sandbox.avenqo.ca/",
    ):
        try:
            refuse_production_url(url)
        except RuntimeError:
            continue
        raise AssertionError(url)


def test_local_and_explicit_preview_hosts_are_allowed():
    refuse_production_url("http://127.0.0.1:3000/pricing")
    refuse_production_url("https://example.vercel.app/")
