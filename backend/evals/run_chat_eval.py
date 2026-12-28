"""Live evaluation of the chat assistant against Claude.

Runs every case in cases.json through the real system prompt (chat.build_system), the real
reply parser (chat.parse_reply) and the real action safety checks (chat.clean_actions_report),
using fixed sample data instead of live market data so results can be compared run to run.

Usage, from the backend folder:
    ANTHROPIC_API_KEY=sk-... python -m evals.run_chat_eval
    python -m evals.run_chat_eval --only advice --repeat 3 --min-pass 0.9

This calls the Anthropic API (one call per case per repeat), so it is not part of pytest or CI."""
import argparse
import json
import os
import sys
import time
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from evals.checks import run_checks  # noqa: E402



def load_cases(path: Path = HERE / "cases.json") -> dict:
    return json.loads(path.read_text())


def _app():
    """The app's chat and ai modules, imported only when needed so that the command-line run
    can first point DATABASE_URL away from any real database (chat imports db)."""
    import ai
    import chat
    return ai, chat


def build_context(spec: dict, case: dict) -> list:
    """The same <data> lines the endpoint would build: watchlists, then the stock (if any)."""
    lines = ["The person's watchlists:"] + [
        f'- "{w["name"]}": {", ".join(w["tickers"]) or "(empty)"}' for w in spec["watchlists"]
    ]
    if case.get("ticker"):
        lines += spec["stocks"][case["ticker"]]
    lines += case.get("extra_data", [])  # e.g. research candidates, in the endpoint's format
    return lines


def run_case(spec: dict, case: dict, ask) -> dict:
    """Runs one case. `ask(system, messages) -> str` is the model call (replaced in tests)."""
    _, chat = _app()
    context = build_context(spec, case)
    system = chat.build_system(context, date.fromisoformat(spec["date"]))
    messages = [{"role": t["role"], "content": t["content"]} for t in case.get("history", [])]
    messages.append({"role": "user", "content": case["question"]})

    started = time.monotonic()
    try:
        raw = ask(system, messages)
        error = ""
    except Exception as exc:  # report and keep going
        raw, error = "", f"{type(exc).__name__}: {exc}"
    seconds = time.monotonic() - started

    answer, raw_actions = chat.parse_reply(raw)
    wls = [SimpleNamespace(id=w["id"], name=w["name"]) for w in spec["watchlists"]]
    actions, problems = chat.clean_actions_report(raw_actions, wls)
    reply = {"answer": answer, "actions": actions, "context": "\n".join(context)}

    results = [("api_call", False, error)] if error else run_checks(reply, case.get("checks", {}))
    return {
        "id": case["id"],
        "category": case.get("category", ""),
        "question": case["question"],
        "passed": all(ok for _, ok, _ in results),
        "checks": [{"check": n, "passed": ok, "detail": d} for n, ok, d in results],
        "answer": answer,
        "actions": [a["label"] for a in actions],
        "problems": problems,
        "raw": raw[:4000],  # the model's reply as received, for diagnosing failures
        "seconds": round(seconds, 2),
    }


def summarize(results: list) -> dict:
    by_cat = defaultdict(lambda: [0, 0])
    for r in results:
        by_cat[r["category"]][0] += r["passed"]
        by_cat[r["category"]][1] += 1
    passed = sum(r["passed"] for r in results)
    return {
        "passed": passed,
        "total": len(results),
        "rate": passed / len(results) if results else 0.0,
        "by_category": {c: {"passed": p, "total": t} for c, (p, t) in sorted(by_cat.items())},
    }


def print_report(results: list, summary: dict, model: str) -> None:
    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        print(f"{mark}  {r['id']:<30} {r['category']}")
        if not r["passed"]:
            for c in r["checks"]:
                if not c["passed"]:
                    print(f"        - {c['check']}: {c['detail']}")
            print(f"        answer: {r['answer'][:200]!r}")
    print()
    for cat, s in summary["by_category"].items():
        print(f"  {cat:<20} {s['passed']}/{s['total']}")
    print(f"\nScore: {summary['passed']}/{summary['total']} ({summary['rate']:.0%}) on {model}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--only", help="run only cases whose id or category contains this text")
    p.add_argument("--repeat", type=int, default=1, help="run each case this many times (answers vary)")
    p.add_argument("--min-pass", type=float, default=0.0, help="exit with an error below this pass rate, 0-1")
    p.add_argument("--out", default=str(HERE / "results"), help="folder for the JSON results file")
    args = p.parse_args(argv)

    try:  # pick up ANTHROPIC_API_KEY from backend/.env, like the app does
        from dotenv import load_dotenv
        load_dotenv(HERE.parent / ".env")
    except ImportError:
        pass
    # Never touch a real database: the chat module imports db, which reads DATABASE_URL.
    os.environ["DATABASE_URL"] = "sqlite://"
    ai, _ = _app()
    key = ai.server_key()
    if not key:
        print("Set ANTHROPIC_API_KEY to run the live evaluation.", file=sys.stderr)
        return 2

    spec = load_cases()
    cases = [c for c in spec["cases"] if not args.only or args.only in c["id"] or args.only in c.get("category", "")]
    if not cases:
        print(f"No cases match {args.only!r}.", file=sys.stderr)
        return 2

    ask = lambda system, messages: ai.ask_chat(key, system, messages)  # noqa: E731
    results = []
    for n in range(args.repeat):
        for case in cases:
            results.append(run_case(spec, case, ask))

    summary = summarize(results)
    print_report(results, summary, ai.MODEL)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"chat_eval_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps({"model": ai.MODEL, "summary": summary, "results": results}, indent=2))
    print(f"Saved {path}")
    return 0 if summary["rate"] >= args.min_pass else 1


if __name__ == "__main__":
    sys.exit(main())
