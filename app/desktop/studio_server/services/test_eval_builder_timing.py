from app.desktop.studio_server.services.eval_builder_timing import CallTimings


def test_summary_is_empty_with_no_calls():
    assert CallTimings().summary() == {}


def test_summary_per_role_with_nearest_rank_percentiles():
    timings = CallTimings()
    for ms in [100, 300, 200, 400, 1000]:
        timings.record("agent", ms)
    timings.record("judge", 50)
    # A clock step backwards never makes a negative duration.
    timings.record("judge", -5)

    summary = timings.summary()

    assert set(summary) == {"agent", "judge"}
    agent = summary["agent"]
    assert (agent.calls, agent.total_ms, agent.p50_ms, agent.p95_ms) == (
        5,
        2000,
        300,
        1000,
    )
    judge = summary["judge"]
    assert (judge.calls, judge.total_ms, judge.p50_ms, judge.p95_ms) == (2, 50, 0, 50)
