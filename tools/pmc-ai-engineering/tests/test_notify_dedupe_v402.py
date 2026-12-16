from pmc_ai.notify_dedupe import DedupeNotifier


def test_dedupe_suppresses_identical_within_ttl():
    n = DedupeNotifier(ttl_s=60.0)
    seen = []
    assert n.emit("ch", "same", lambda c, m: seen.append((c, m))) is True
    assert n.emit("ch", "same", lambda c, m: seen.append((c, m))) is False
    assert n.emit("ch", "other", lambda c, m: seen.append((c, m))) is True
    assert seen == [("ch", "same"), ("ch", "other")]
