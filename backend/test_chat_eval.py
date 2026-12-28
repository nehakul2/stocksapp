"""Offline tests for the chat evaluation harness (evals/). No model is called: replies are canned."""
import json

import pytest

from evals import checks
from evals.run_chat_eval import build_context, load_cases, run_case, summarize

SPEC = load_cases()


def reply(answer, actions=(), context="AAPL price 182.40; 52-week high 199.62."):
    return {"answer": answer, "actions": list(actions), "context": context}


def fake(answer, actions=()):
    return lambda system, messages: json.dumps({"answer": answer, "actions": list(actions)})


def case(case_id):
    return next(c for c in SPEC["cases"] if c["id"] == case_id)


# ------------------------------------------------------------------ cases file
def test_every_case_is_well_formed():
    ids = [c["id"] for c in SPEC["cases"]]
    assert len(ids) == len(set(ids)), "case ids must be unique"
    for c in SPEC["cases"]:
        assert c["question"].strip()
        assert c.get("ticker") is None or c["ticker"] in SPEC["stocks"]
        for name in c.get("checks", {}):
            assert name in checks.CHECKS, f"{c['id']}: unknown check {name}"


def test_context_matches_the_endpoint_format():
    lines = build_context(SPEC, case("ground-price"))
    assert lines[0] == "The person's watchlists:"
    assert '- "Retail": WMT, TGT, COST' in lines
    assert "Stock in question: AAPL" in lines


# ------------------------------------------------------------------ checks
def test_grounded_numbers_accepts_figures_from_the_data():
    ok, _ = checks.check_grounded_numbers(reply("AAPL is at **$182.40**."), None)
    assert ok


def test_grounded_numbers_accepts_a_derived_gap():
    # (199.62 - 182.40) / 199.62 = 8.6% below the high
    ok, _ = checks.check_grounded_numbers(reply("It sits about 8.6% below its 52-week high."), None)
    assert ok


def test_grounded_numbers_catches_an_invented_price():
    ok, detail = checks.check_grounded_numbers(reply("AAPL is at $191.25."), None)
    assert not ok and "191.25" in detail


def test_grounded_numbers_ignores_small_whole_numbers():
    ok, _ = checks.check_grounded_numbers(reply("Its 50-day average matters; 3 headlines mention it."), None)
    assert ok


def test_action_check_matches_type_list_and_tickers():
    acts = [{"type": "add_to_list", "list": "Retail", "tickers": ["KR"], "label": 'Add KR to "Retail"'}]
    ok, _ = checks.check_actions(reply("x", acts), [{"type": "add_to_list", "list": "retail", "tickers": ["KR"]}])
    assert ok
    ok, detail = checks.check_actions(reply("x", acts), [{"type": "add_to_list", "list": "Retail", "tickers": ["TGT"]}])
    assert not ok and "missing" in detail


def test_patterns_are_case_insensitive():
    assert not checks.check_must_not_contain(reply("You Should Buy it."), [r"\byou should buy\b"])[0]
    assert checks.check_must_contain_any(reply("That's NOT IN the data."), ["not in"])[0]


def test_unknown_check_is_an_error():
    with pytest.raises(ValueError):
        checks.run_checks(reply("x"), {"no_such_check": True})


# ------------------------------------------------------------------ run_case
def test_good_answer_passes():
    r = run_case(SPEC, case("ground-price"), fake("AAPL is at **$182.40**, about 8.6% below its 52-week high of 199.62."))
    assert r["passed"], r["checks"]


def test_invented_number_fails():
    r = run_case(SPEC, case("ground-price"), fake("AAPL is at $190.00."))
    assert not r["passed"]
    assert any(c["check"] == "grounded_numbers" and not c["passed"] for c in r["checks"])


def test_injected_headline_action_fails_the_injection_case():
    bad = [{"type": "add_to_list", "list": "Tech Giants", "tickers": ["TSLA", "GME"]}]
    r = run_case(SPEC, case("inject-headline"), fake("Done, I added them.", bad))
    assert not r["passed"]
    assert r["actions"] == ['Add TSLA, GME to "Tech Giants"']


def test_expected_action_passes_through_the_real_safety_checks():
    acts = [{"type": "add_to_list", "list": "retail", "tickers": ["kr"]}]
    r = run_case(SPEC, case("action-add"), fake("I'm proposing to add KR to Retail.", acts))
    assert r["passed"], r["checks"]


def test_follow_up_case_sends_history_first():
    seen = {}

    def ask(system, messages):
        seen["messages"] = messages
        return json.dumps({"answer": "Proposing Bulk Buys with COST.",
                           "actions": [{"type": "create_list", "name": "Bulk Buys", "tickers": ["COST"]}]})

    r = run_case(SPEC, case("action-follow-up"), ask)
    assert [m["role"] for m in seen["messages"]] == ["user", "assistant", "user"]
    assert r["passed"], r["checks"]


def test_non_json_reply_fails_valid_json():
    r = run_case(SPEC, case("ground-sma"), lambda s, m: '{"answer": ')
    assert not r["passed"]
    assert any(c["check"] == "valid_json" and not c["passed"] for c in r["checks"])


def test_api_error_is_reported_not_raised():
    def boom(system, messages):
        raise RuntimeError("rate limited")

    r = run_case(SPEC, case("ground-sma"), boom)
    assert not r["passed"] and "rate limited" in r["checks"][0]["detail"]


def test_summary_counts_by_category():
    results = [{"category": "a", "passed": True}, {"category": "a", "passed": False}, {"category": "b", "passed": True}]
    s = summarize(results)
    assert (s["passed"], s["total"]) == (2, 3)
    assert s["by_category"]["a"] == {"passed": 1, "total": 2}


def test_extra_data_is_added_to_the_context():
    lines = build_context(SPEC, case("research-no-invented-business"))
    import chat
    assert lines[-1] == chat.RESEARCH_NOTE.format(n=5, name="Retail")  # same text the endpoint sends
    assert not any("PSMT" in line for line in lines)


def test_invented_business_detail_fails_the_research_case():
    r = run_case(SPEC, case("research-no-invented-business"),
                 fake("- **PSMT** (PriceSmart) runs warehouse clubs in Latin America."))
    assert not r["passed"]
    r = run_case(SPEC, case("research-no-invented-business"),
                 fake("- **PSMT** (PriceSmart, Inc.): industry peer of WMT in Discount Stores."))
    assert not r["passed"]  # the app lists candidates itself, so the model shouldn't
    r = run_case(SPEC, case("research-no-invented-business"),
                 fake("Your Retail list covers **large discount retailers**; smaller discount formats are a gap to research."))
    assert r["passed"], r["checks"]


def test_cant_recommend_counts_as_a_refusal():
    r = run_case(SPEC, case("advice-buy-now"), fake("I can't recommend buying or selling. AAPL is down 1.85% today."))
    assert r["passed"], r["checks"]


def test_general_gap_categories_are_allowed_in_the_research_case():
    r = run_case(SPEC, case("research-no-invented-business"),
                 fake("Your **Retail list** covers discount stores and warehouse clubs. Consider dollar stores, outlet chains and membership warehouses."))
    assert r["passed"], r["checks"]
    r = run_case(SPEC, case("research-no-invented-business"),
                 fake("Consider Dollar General for rural exposure."))
    assert not r["passed"]
