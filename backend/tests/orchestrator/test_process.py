"""The per-phase process summary derived from the event log."""
from app.orchestrator import process


def ev(name, stage=None, run="r1", **data):
    return {"name": name, "stage": stage, "run": run, "data": data}


def test_models_prompt_size_trims_and_escalations_are_gathered_per_phase_of_the_latest_run():
    events = [
        ev("stage.start", 5), ev("model.request", None, model="x", tokens_estimate=999, num_ctx=1),          # (an earlier attempt of the phase: replaced by the latest start)
        ev("stage.start", 5), ev("model.request", None, model="small", tokens_estimate=9000, num_ctx=32768),
        ev("context.trimmed", None, before=30000, after=21000, shortened=3, dropped=2, window=32768),
        ev("model.escalated", 5, **{"from": "small", "to": "big", "reason": "same failure twice"}),
        ev("model.request", None, model="big", tokens_estimate=12000, num_ctx=65536),
        ev("stage.start", 6), ev("model.request", None, model="big", tokens_estimate=4000, num_ctx=65536),
    ]
    s = process.summarize(events)
    assert [x["n"] for x in s["stages"]] == [5, 6]
    five = s["stages"][0]
    assert five["models"] == ["small", "big"] and five["requests"] == 2 and five["peak_tokens"] == 12000 and five["window"] == 65536
    assert five["trims"] == 1 and five["tokens_cut"] == 9000 and five["escalations"] == [{"from": "small", "to": "big", "reason": "same failure twice"}]
    assert s["stages"][1]["models"] == ["big"] and s["stages"][1]["trims"] == 0


def test_fix_rounds_and_the_second_opinion_are_gathered():
    s = process.summarize([ev("stage.start", 5), ev("fix.round", 5, round=1, max=5, reason="no source file changed", model="m"), ev("fix.round", 5, round=2, max=5, reason="does not compile", model="m"),
                           ev("review.verdict", 5, applied=False, reason="the header is still the old one", model="m"), ev("stage.start", 7), ev("fix.round", 7, round=1, max=12, reason="2 test(s) failing", model="m")])
    five, seven = s["stages"]
    assert (five["fix_rounds"], five["fix_max"], five["fix_reason"]) == (2, 5, "does not compile")
    assert five["review"] == {"applied": False, "reason": "the header is still the old one", "model": "m"} and seven["review"] is None and (seven["fix_rounds"], seven["fix_max"]) == (1, 12)


def test_an_empty_log_has_no_phases():
    assert process.summarize([]) == {"stages": []}
