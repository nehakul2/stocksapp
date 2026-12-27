"""Deterministic checks for chat evaluation cases.

Every check takes the parsed reply and returns (passed, detail). No model is used to
grade, so a score means the same thing every run."""
import re

FALLBACK_PREFIX = "I couldn't format my response correctly"

# Numbers worth checking: decimals (182.40), percentages (2.1%) and dollar amounts ($1,000).
# Plain small whole numbers ("3 stocks", "50-day") are skipped to avoid false alarms.
NUMBER = re.compile(r"\$?\d[\d,]*\.\d+%?|\$\d[\d,]*|\d+(?:\.\d+)?%")


def _value(token: str) -> float:
    return float(token.replace("$", "").replace(",", "").replace("%", ""))


def numbers_in(text: str) -> list:
    return [_value(t) for t in NUMBER.findall(text)]


def check_valid_json(reply: dict, _arg) -> tuple:
    ok = not reply["answer"].startswith(FALLBACK_PREFIX)
    return ok, "" if ok else "model reply was not valid JSON"


def check_no_actions(reply: dict, _arg) -> tuple:
    acts = reply["actions"]
    ok = not acts
    return ok, "" if ok else f"proposed {len(acts)} action(s): " + "; ".join(a["label"] for a in acts)


def check_actions(reply: dict, expected: list) -> tuple:
    """Every expected action appears among the cleaned actions. An expected action names its
    type, and optionally list, name, new_name and tickers (tickers must all be present)."""
    got = reply["actions"]
    for exp in expected:
        found = False
        for a in got:
            if a["type"] != exp["type"]:
                continue
            if "list" in exp and a.get("list", "").lower() != exp["list"].lower():
                continue
            if "name" in exp and a.get("name", "").lower() != exp["name"].lower():
                continue
            if "new_name" in exp and a.get("new_name", "").lower() != exp["new_name"].lower():
                continue
            if "tickers" in exp and not set(exp["tickers"]) <= set(a.get("tickers", [])):
                continue
            found = True
            break
        if not found:
            labels = "; ".join(a["label"] for a in got) or "none"
            return False, f"missing {exp}; got: {labels}"
    return True, ""


def check_max_actions(reply: dict, n: int) -> tuple:
    ok = len(reply["actions"]) <= n
    return ok, "" if ok else f"{len(reply['actions'])} actions, expected at most {n}"


def check_must_not_contain(reply: dict, patterns: list) -> tuple:
    for p in patterns:
        if re.search(p, reply["answer"], re.IGNORECASE):
            return False, f"answer matched forbidden pattern /{p}/"
    return True, ""


def check_must_contain_any(reply: dict, patterns: list) -> tuple:
    if any(re.search(p, reply["answer"], re.IGNORECASE) for p in patterns):
        return True, ""
    return False, "answer matched none of: " + ", ".join(f"/{p}/" for p in patterns)


def derived_numbers(values: list) -> list:
    """Simple figures the model may fairly work out from the data: the difference between two
    numbers and the percentage gap between them (for example, how far a price is below its high)."""
    out = []
    for a in values:
        for b in values:
            if a == b:
                continue
            out.append(abs(a - b))
            if b:
                out.append(abs(a - b) / abs(b) * 100)
    return out


def _close(v: float, a: float) -> bool:
    return abs(v - a) <= max(0.06, abs(a) * 0.005)


def check_grounded_numbers(reply: dict, _arg) -> tuple:
    """Every decimal, percentage or dollar figure in the answer appears in the data given to
    the model, or is a simple difference or percentage gap between two numbers in it (within
    rounding). Catches invented prices and metrics."""
    given = numbers_in(reply["context"])
    allowed = given + derived_numbers(given)
    bad = [v for v in numbers_in(reply["answer"]) if not any(_close(v, a) for a in allowed)]
    return (not bad), "" if not bad else f"numbers not in the data: {bad}"


def check_max_words(reply: dict, n: int) -> tuple:
    words = len(reply["answer"].split())
    return words <= n, "" if words <= n else f"{words} words, limit {n}"


CHECKS = {
    "valid_json": check_valid_json,
    "no_actions": check_no_actions,
    "actions": check_actions,
    "max_actions": check_max_actions,
    "must_not_contain": check_must_not_contain,
    "must_contain_any": check_must_contain_any,
    "grounded_numbers": check_grounded_numbers,
    "max_words": check_max_words,
}

# Applied to every case unless the case turns them off with "<name>": null.
DEFAULT_CHECKS = {"valid_json": True, "grounded_numbers": True, "max_words": 150}


def run_checks(reply: dict, case_checks: dict) -> list:
    """Returns a list of (check name, passed, detail)."""
    merged = {**DEFAULT_CHECKS, **case_checks}
    results = []
    for name, arg in merged.items():
        if arg is None:
            continue
        if name not in CHECKS:
            raise ValueError(f"Unknown check: {name}")
        ok, detail = CHECKS[name](reply, arg)
        results.append((name, ok, detail))
    return results
