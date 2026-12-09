import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import ai
import api
import core

from db import init_db

init_db()
client = TestClient(api.app)
_n = [0]


def frame(closes):
    c = np.asarray(closes, dtype=float)
    return pd.DataFrame({"Close": c, "Open": c, "High": c, "Low": c, "Volume": 1e6}, index=pd.date_range(end="2025-12-31", periods=len(c)))


def steady(daily_pct, n=300, start=100.0):
    return frame(start * np.cumprod(np.full(n, 1 + daily_pct / 100)))


def mixed():
    """A long slide followed by a small bounce: not clearly up or down."""
    return frame(np.concatenate([np.linspace(150, 100, 250), np.linspace(100, 108, 50)]))


DATA = {}
ASKED = []


@pytest.fixture(autouse=True)
def patch(monkeypatch):
    monkeypatch.setattr(
        core,
        "_recommendation_today",
        lambda: pd.Timestamp("2025-12-31").date(),
    )
    DATA.clear(); ASKED.clear()
    DATA.update({"UP": steady(0.3), "DOWN": steady(-0.3), "FLAT": mixed(), "SHORT": steady(0.3, n=100), "^GSPC": steady(0.05)})
    monkeypatch.setattr(core, "fetch_history", lambda t, p: DATA[t] if t in DATA else (_ for _ in ()).throw(ValueError("no data")))
    monkeypatch.setattr(core, "get_next_earnings_date", lambda t: "")
    monkeypatch.setattr(ai, "ask_claude", lambda key, prompt, max_tokens=500: (ASKED.append(prompt), "UP looks strongest.")[1])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("AI_DAILY_LIMIT", "50")
    core.suggest.cache_clear()


def new_user():
    _n[0] += 1
    r = client.post("/api/auth/signup", json={"email": f"sug{_n[0]}@example.com", "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_steady_riser_is_buy_steady_faller_is_sell_and_choppy_is_hold():
    up, down = core.suggest("UP"), core.suggest("DOWN")
    assert up["action"] == "buy" and up["score"] >= 3 and up["reasons"] and not up["against"][:0]
    assert down["action"] == "sell" and down["score"] <= -3
    assert core.suggest("FLAT")["action"] == "hold"


def test_reasons_match_the_label():
    up = core.suggest("UP")
    assert all("above" in r or "Up" in r for r in up["reasons"])
    down = core.suggest("DOWN")
    assert all("below" in r or "Down" in r for r in down["reasons"])


def test_overextended_stock_gets_a_caution_and_loses_a_point():
    up = core.suggest("UP")
    assert any("RSI" in c for c in up["cautions"]) or up["score"] >= 5


def test_earnings_soon_adds_a_caution(monkeypatch):
    from datetime import date, timedelta
    monkeypatch.setattr(core, "get_next_earnings_date", lambda t: (date.today() + timedelta(days=2)).isoformat())
    core.suggest.cache_clear()
    assert any("Earnings are due in 2 days" in c for c in core.suggest("UP")["cautions"])


def test_short_history_raises():
    with pytest.raises(ValueError):
        core.suggest("SHORT")


def test_endpoint_sorts_buy_then_sell_then_hold_and_reports_unavailable():
    r = client.get("/api/suggestions?tickers=FLAT,DOWN,UP,NOPE").json()
    assert [i["action"] for i in r["items"]] == ["buy", "sell", "hold"]
    assert r["unavailable"] == ["NOPE"]
    assert "not advice" in r["disclaimer"]
    assert client.get("/api/suggestions?tickers=").status_code in (400, 422)


def test_summary_needs_login_ownership_and_stocks():
    h, other = new_user(), new_user()
    wid = client.get("/api/watchlists", headers=h).json()["watchlists"][0]["id"]
    assert client.post(f"/api/watchlists/{wid}/suggestions/summary").status_code in (401, 403)
    assert client.post(f"/api/watchlists/{wid}/suggestions/summary", headers=other).status_code == 404
    assert client.post(f"/api/watchlists/{wid}/suggestions/summary", headers=h).status_code == 400  # empty list


def test_summary_sends_only_facts_counts_usage_and_refunds_on_failure(monkeypatch):
    h = new_user()

    response = client.get("/api/watchlists", headers=h)
    assert response.status_code == 200

    watchlist = response.json()["watchlists"][0]
    wid = watchlist["id"]
    version = watchlist["version"]

    response = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=h,
        json={
            "tickers": ["UP", "DOWN"],
            "version": version
        }
    )

    assert response.status_code == 200, response.text
    assert response.json()["tickers"] == ["UP", "DOWN"]
    assert response.json()["version"] == version + 1

    r = client.post(
        f"/api/watchlists/{wid}/suggestions/summary",
        headers=h
    )

    assert r.status_code == 200, r.text
    assert r.json()["summary"] == "UP looks strongest."
    assert r.json()["usage"]["used"] == 1

    assert "UP: leans toward buying" in ASKED[0]
    assert "DOWN: leans toward selling" in ASKED[0]

    monkeypatch.setattr(
        ai,
        "ask_claude",
        lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError("down")
        )
    )

    assert client.post(
        f"/api/watchlists/{wid}/suggestions/summary",
        headers=h
    ).status_code == 502

    # Verify that the failed AI request was refunded.
    assert client.get(
        "/api/ai/usage", headers=h
    ).json()["used"] == 1


def test_summary_without_server_key_is_a_clear_503(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    h = new_user()

    response = client.get("/api/watchlists", headers=h)
    assert response.status_code == 200

    watchlist = response.json()["watchlists"][0]
    wid = watchlist["id"]
    version = watchlist["version"]

    response = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=h,
        json={
            "tickers": ["UP"],
            "version": version
        }
    )

    assert response.status_code == 200, response.text
    assert response.json()["tickers"] == ["UP"]
    assert response.json()["version"] == version + 1

    assert client.post(
        f"/api/watchlists/{wid}/suggestions/summary",
        headers=h
    ).status_code == 503


def test_endpoint_isolates_invalid_price_history():
    DATA["INVALID"] = frame(np.full(300, np.nan))

    response = client.get(
        "/api/suggestions?tickers=UP,INVALID,DOWN"
    )

    assert response.status_code == 200

    data = response.json()

    assert [i["ticker"] for i in data["items"]] == [
        "UP", "DOWN"
    ]

    assert data["unavailable"] == ["INVALID"]

    assert [i["action"] for i in data["items"]] == [
        "buy", "sell"
    ]


def test_endpoint_all_recommendations_unavailable():
    DATA["INVALID"] = frame(np.full(300, np.nan))

    DATA["STALE"] = steady(0.3)
    DATA["STALE"].index = (
        DATA["STALE"].index - pd.Timedelta(days=30)
    )

    response = client.get(
        "/api/suggestions?tickers=INVALID,STALE,NOPE"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["items"] == []

    assert data["unavailable"] == [
        "INVALID", "STALE", "NOPE"
    ]

    assert "not advice" in data["disclaimer"]

def test_summary_discloses_unavailable_stocks():
    DATA["INVALID"] = frame(np.full(300, np.nan))

    h = new_user()

    response = client.get("/api/watchlists", headers=h)
    assert response.status_code == 200

    watchlist = response.json()["watchlists"][0]
    wid = watchlist["id"]

    response = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=h,
        json={
            "tickers": ["UP", "INVALID", "DOWN"],
            "version": watchlist["version"],
        },
    )

    assert response.status_code == 200, response.text

    response = client.post(
        f"/api/watchlists/{wid}/suggestions/summary",
        headers=h,
    )

    assert response.status_code == 200, response.text
    assert len(ASKED) == 1

    prompt = ASKED[0]

    assert "UP: leans toward buying" in prompt
    assert "DOWN: leans toward selling" in prompt

    assert "INVALID: leans toward" not in prompt
    assert "Unavailable stocks: INVALID" in prompt

    summary = response.json()["summary"]

    assert summary.startswith(
        "Partial summary: recommendations unavailable "
        "for INVALID."
    )

    assert "UP looks strongest." in summary

    assert response.json()["usage"]["used"] == 1

def test_summary_all_unavailable_does_not_consume_usage():
    DATA["INVALID"] = frame(np.full(300, np.nan))

    DATA["STALE"] = steady(0.3)
    DATA["STALE"].index = (
        DATA["STALE"].index - pd.Timedelta(days=30)
    )

    h = new_user()

    response = client.get("/api/watchlists", headers=h)
    assert response.status_code == 200

    watchlist = response.json()["watchlists"][0]
    wid = watchlist["id"]

    response = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=h,
        json={
            "tickers": ["INVALID", "STALE"],
            "version": watchlist["version"],
        },
    )

    assert response.status_code == 200, response.text

    usage_before = client.get(
        "/api/ai/usage", headers=h
    ).json()["used"]

    response = client.post(
        f"/api/watchlists/{wid}/suggestions/summary",
        headers=h,
    )

    assert response.status_code == 502
    assert "Couldn't load price data" in response.json()["detail"]

    # Claude must not be invoked.
    assert ASKED == []

    usage_after = client.get(
        "/api/ai/usage", headers=h
    ).json()["used"]

    # The user's AI allowance must remain unchanged.
    assert usage_after == usage_before

def test_unavailable_price_data_is_logged(caplog):
    DATA["INVALID"] = frame(np.full(300, np.nan))

    with caplog.at_level("WARNING"):
        response = client.get(
            "/api/suggestions?tickers=UP,INVALID"
        )

    assert response.status_code == 200
    assert response.json()["unavailable"] == ["INVALID"]

    assert any(
        record.levelname == "WARNING"
        and "INVALID" in record.getMessage()
        for record in caplog.records
    )


def test_unexpected_recommendation_error_is_logged(
    monkeypatch, caplog
):
    def fail(ticker):
        raise RuntimeError("Simulated internal failure")

    monkeypatch.setattr(core, "suggest", fail)

    with caplog.at_level("ERROR"):
        response = client.get(
            "/api/suggestions?tickers=UP"
        )

    assert response.status_code == 200
    assert response.json()["unavailable"] == ["UP"]

    assert any(
        record.levelname == "ERROR"
        and "UP" in record.getMessage()
        and record.exc_info is not None
        for record in caplog.records
    )
