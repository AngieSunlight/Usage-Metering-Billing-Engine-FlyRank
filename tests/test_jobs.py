import background_jobs as jobs


def test_retries_then_alerts(caplog, monkeypatch):
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)  # skip the real waiting
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        raise RuntimeError("boom")

    assert jobs.run_with_retries(flaky) is None
    assert calls["n"] == 3
    assert any("ALERT" in r.getMessage() for r in caplog.records)