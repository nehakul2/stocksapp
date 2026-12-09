"""Offline regression tests for the recommendation engine."""

import numpy as np
import pandas as pd
import pytest

import core


@pytest.fixture(autouse=True)
def isolate_suggestions(monkeypatch):
    core.suggest.cache_clear()

    # Freeze the reference date for deterministic tests.
    monkeypatch.setattr(
        core,
        "_recommendation_today",
        lambda: pd.Timestamp("2025-12-31").date(),
    )

    monkeypatch.setattr(
        core,
        "risk_stats",
        lambda ticker: {
            "label": "similar to the market",
            "volatility_pct": 15.0,
        },
    )

    monkeypatch.setattr(
        core,
        "get_next_earnings_date",
        lambda ticker: "",
    )

    yield

    core.suggest.cache_clear()


def test_suggest_missing_latest_close(monkeypatch):
    # Generate a steadily rising stock price.
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    # Simulate an incomplete latest trading day.
    hist.loc[hist.index[-1], "Close"] = np.nan

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    result = core.suggest("TEST")

    # Invalid data must not create a false sell signal.
    assert result["action"] == "buy", result

    assert result["score"] >= 3

    assert result["price"] == pytest.approx(
        hist["Close"].dropna().iloc[-1],
        abs=0.01,
    )

    messages = (
        result["reasons"]
        + result["against"]
        + result["cautions"]
    )

    assert all(
        "nan" not in message.lower()
        for message in messages
    )

@pytest.mark.parametrize(
    "invalid_price",
    [np.nan, np.inf, -np.inf, 0.0, -100.0],
    ids=["nan", "positive_inf", "negative_inf", "zero", "negative"],
)
@pytest.mark.parametrize(
    "position",
    [-1, -10, -100],
    ids=["latest", "recent", "historical"],
)
def test_suggest_invalid_closing_prices(
    monkeypatch, invalid_price, position
):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    hist.iloc[position, 0] = invalid_price

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    result = core.suggest("TEST")

    valid_prices = hist["Close"][
        np.isfinite(hist["Close"])
        & (hist["Close"] > 0)
    ]

    assert result["action"] == "buy", result
    assert result["score"] >= 3

    assert result["price"] == pytest.approx(
        valid_prices.iloc[-1],
        abs=0.01,
    )

    messages = (
        result["reasons"]
        + result["against"]
        + result["cautions"]
    )

    assert all(
        "nan" not in message.lower()
        and "inf%" not in message.lower()
        for message in messages
    )

@pytest.mark.parametrize(
    "valid_count",
    [0, 1, 199, 200, 209],
)
def test_suggest_insufficient_valid_history(
    monkeypatch, valid_count
):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    # Leave only the specified number of valid records.
    hist.iloc[valid_count:, 0] = np.nan

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    with pytest.raises(
        ValueError,
        match="Not enough valid price history",
    ):
        core.suggest("TEST")


def test_suggest_minimum_valid_history(monkeypatch):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 210)},
        index=pd.date_range(
            end="2025-12-31", periods=210, freq="B"
        ),
    )

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    result = core.suggest("TEST")

    assert result["action"] == "buy"
    assert result["price"] == pytest.approx(150.0)


@pytest.mark.parametrize(
    "indicator",
    ["SMA_50", "SMA_200"],
)
@pytest.mark.parametrize(
    "invalid_value",
    [np.nan, np.inf, -np.inf, 0.0, -100.0],
    ids=["nan", "positive_inf", "negative_inf", "zero", "negative"],
)
def test_suggest_invalid_calculated_indicator(
    monkeypatch, indicator, invalid_value
):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    original_add_smas = core.add_smas

    def faulty_add_smas(history):
        result = original_add_smas(history)

        # Inject a failure into the calculated indicator.
        result.loc[result.index[-1], indicator] = invalid_value

        return result

    monkeypatch.setattr(
        core,
        "add_smas",
        faulty_add_smas,
    )

    with pytest.raises(
        ValueError,
        match="Invalid price indicators",
    ):
        core.suggest("TEST")

@pytest.mark.parametrize(
    "start_price,end_price,expected_action",
    [
        (100.0, 150.0, "buy"),
        (150.0, 100.0, "sell"),
        (100.0, 100.0, "hold"),
    ],
    ids=["uptrend", "downtrend", "flat"],
)
def test_suggest_valid_price_trends(
    monkeypatch, start_price, end_price, expected_action
):
    hist = pd.DataFrame(
        {"Close": np.linspace(start_price, end_price, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    result = core.suggest("TEST")

    assert result["action"] == expected_action, result

    if expected_action == "hold":
        assert result["score"] == 0

def test_suggest_one_trailing_invalid_close(monkeypatch):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    hist.iloc[-1, 0] = np.nan

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    result = core.suggest("TEST")

    assert result["action"] == "buy"

    assert result["price"] == pytest.approx(
        hist["Close"].dropna().iloc[-1],
        abs=0.01,
    )

    assert (
        "The latest price record is incomplete. "
        "This idea uses the most recent valid closing price."
    ) in result["cautions"]


@pytest.mark.parametrize("trailing_count", [2, 3, 5, 10])
def test_suggest_multiple_trailing_invalid_closes(
    monkeypatch, trailing_count
):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    hist.iloc[-trailing_count:, 0] = np.nan

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    with pytest.raises(
        ValueError,
        match="Recent price data is incomplete",
    ):
        core.suggest("TEST")

@pytest.mark.parametrize(
    "invalid_rsi",
    [np.nan, np.inf, -np.inf, -1.0, 101.0],
    ids=[
        "nan",
        "positive_inf",
        "negative_inf",
        "below_range",
        "above_range",
    ],
)
def test_suggest_ignores_invalid_rsi(
    monkeypatch, invalid_rsi
):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    # Establish the baseline without RSI.
    monkeypatch.setattr(
        core, "_rsi", lambda close: None
    )

    baseline = core.suggest("TEST")

    core.suggest.cache_clear()

    # Inject an invalid RSI value.
    monkeypatch.setattr(
        core, "_rsi", lambda close: invalid_rsi
    )

    result = core.suggest("TEST")

    assert result["score"] == baseline["score"]
    assert result["action"] == baseline["action"]
    assert result["strength"] == baseline["strength"]
    assert result["cautions"] == baseline["cautions"]

@pytest.mark.parametrize(
    "invalid_volatility",
    [np.nan, np.inf, -np.inf, -10.0, None],
    ids=[
        "nan",
        "positive_inf",
        "negative_inf",
        "negative",
        "none",
    ],
)
def test_suggest_ignores_invalid_volatility(
    monkeypatch, invalid_volatility
):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    baseline = core.suggest("TEST")

    core.suggest.cache_clear()

    monkeypatch.setattr(
        core,
        "risk_stats",
        lambda ticker: {
            "label": "more volatile than the market",
            "volatility_pct": invalid_volatility,
        },
    )

    result = core.suggest("TEST")

    assert result["score"] == baseline["score"]
    assert result["action"] == baseline["action"]
    assert result["cautions"] == baseline["cautions"]

def test_suggest_rejects_nonfinite_momentum(monkeypatch):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    # Valid positive price that causes momentum overflow.
    hist.iloc[-64, 0] = 1e-310

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    with np.errstate(over="ignore", invalid="ignore"):
        with pytest.raises(
            ValueError,
            match="Invalid momentum indicator",
        ):
            core.suggest("TEST")

@pytest.mark.parametrize(
    "age_days",
    [0, 1, 3, 4, 7, 8, 30, -1],
    ids=[
        "today",
        "one_day_old",
        "three_days_boundary",
        "four_days_stale",
        "seven_days_boundary",
        "eight_days_expired",
        "thirty_days_expired",
        "future_dated",
    ],
)
def test_suggest_price_freshness(monkeypatch, age_days):
    today = pd.Timestamp("2025-12-31")
    latest = today - pd.Timedelta(days=age_days)

    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end=latest, periods=250, freq="D"
        ),
    )

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    if age_days < 0:
        with pytest.raises(
            ValueError, match="Future-dated price data"
        ):
            core.suggest("TEST")

    elif age_days > 7:
        with pytest.raises(
            ValueError, match="Price data is too old"
        ):
            core.suggest("TEST")

    else:
        result = core.suggest("TEST")

        assert result["action"] == "buy"

        stale_caution = any(
            "stale" in message.lower()
            for message in result["cautions"]
        )

        assert stale_caution == (age_days >= 4)

def test_suggest_rejects_nonfinite_long_term_trend(
    monkeypatch,
):
    hist = pd.DataFrame(
        {"Close": np.linspace(100, 150, 250)},
        index=pd.date_range(
            end="2025-12-31", periods=250, freq="B"
        ),
    )

    monkeypatch.setattr(
        core,
        "fetch_history",
        lambda ticker, period: hist.copy(),
    )

    def invalid_trend_smas(data):
        result = data.copy()
        result["SMA_50"] = 125.0
        result["SMA_200"] = 1e-310
        return result

    monkeypatch.setattr(
        core, "add_smas", invalid_trend_smas
    )

    with pytest.raises(
        ValueError,
        match="Invalid long-term trend indicator",
    ):
        core.suggest("TEST")