
from unittest.mock import Mock

import pandas as pd
import pytest

import core


def make_history(dates, prices):
    return pd.DataFrame(
        {
            "Open": prices,
            "High": [p + 2 for p in prices],
            "Low": [p - 2 for p in prices],
            "Close": prices,
            "Volume": [1000] * len(prices),
        },
        index=pd.DatetimeIndex(dates, name="Date"),
    )


def mock_yahoo_history(monkeypatch, history):
    ticker = Mock()
    ticker.history.return_value = history.copy(deep=True)

    monkeypatch.setattr(
        core.yf, "Ticker", Mock(return_value=ticker)
    )

    return ticker


@pytest.fixture(autouse=True)
def clear_history_cache():
    core.fetch_history.cache_clear()
    yield
    core.fetch_history.cache_clear()


# HIST-01: Valid chronological records
def test_history_preserves_valid_records(monkeypatch):
    history = make_history(
        ["2026-11-02", "2026-11-03", "2026-11-04"],
        [100, 105, 110],
    )

    ticker = mock_yahoo_history(monkeypatch, history)

    result = core.fetch_history("TEST", "2y")

    pd.testing.assert_frame_equal(result, history)
    ticker.history.assert_called_once_with(period="2y")


# HIST-02: Out-of-order records
def test_history_sorts_out_of_order_records(monkeypatch):
    history = make_history(
        ["2026-11-04", "2026-11-02", "2026-11-03"],
        [110, 100, 105],
    )

    mock_yahoo_history(monkeypatch, history)

    result = core.fetch_history("TEST", "2y")

    pd.testing.assert_frame_equal(
        result, history.sort_index()
    )


# HIST-03: Identical duplicate records
def test_history_removes_identical_duplicates(monkeypatch):
    history = make_history(
        ["2026-11-02", "2026-11-02", "2026-11-03"],
        [100, 100, 105],
    )

    mock_yahoo_history(monkeypatch, history)

    result = core.fetch_history("TEST", "2y")

    expected = history.iloc[[0, 2]]

    pd.testing.assert_frame_equal(result, expected)


# HIST-04: Conflicting duplicate records
def test_history_rejects_conflicting_duplicates(monkeypatch):
    history = make_history(
        ["2026-11-02", "2026-11-02", "2026-11-03"],
        [100, 120, 105],
    )

    mock_yahoo_history(monkeypatch, history)

    with pytest.raises(ValueError, match="(?i)duplicate"):
        core.fetch_history("TEST", "2y")


# HIST-05: Preserve timezone
def test_history_preserves_timezone(monkeypatch):
    history = make_history(
        ["2026-11-02", "2026-11-03", "2026-11-04"],
        [100, 105, 110],
    )

    history.index = history.index.tz_localize(
        "America/New_York"
    )

    mock_yahoo_history(monkeypatch, history)

    result = core.fetch_history("TEST", "2y")

    pd.testing.assert_frame_equal(result, history)


# HIST-06: Empty historical data
def test_history_rejects_empty_data(monkeypatch):
    mock_yahoo_history(monkeypatch, pd.DataFrame())

    with pytest.raises(ValueError, match="No price history"):
        core.fetch_history("TEST", "2y")


# HIST-07: Single historical record
def test_history_preserves_single_record(monkeypatch):
    history = make_history(
        ["2026-11-02"],
        [100],
    )

    mock_yahoo_history(monkeypatch, history)

    result = core.fetch_history("TEST", "2y")

    pd.testing.assert_frame_equal(result, history)


# HIST-08: Unordered records with identical duplicates
def test_history_sorts_and_removes_duplicates(monkeypatch):
    history = make_history(
        [
            "2026-11-04",
            "2026-11-02",
            "2026-11-04",
            "2026-11-03",
        ],
        [110, 100, 110, 105],
    )

    mock_yahoo_history(monkeypatch, history)

    result = core.fetch_history("TEST", "2y")

    expected = history.iloc[[1, 3, 0]]

    pd.testing.assert_frame_equal(result, expected)


# HIST-09: Identical records with different timestamps
# on the same trading date
def test_history_removes_same_date_duplicates(monkeypatch):
    history = make_history(
        [
            "2026-11-02 09:30:00",
            "2026-11-02 16:00:00",
            "2026-11-03 16:00:00",
        ],
        [100, 100, 105],
    )

    history.index = history.index.tz_localize(
        "America/New_York"
    )

    mock_yahoo_history(monkeypatch, history)

    result = core.fetch_history("TEST", "2y")

    expected = history.iloc[[0, 2]]

    pd.testing.assert_frame_equal(result, expected)


# HIST-10: Conflicting prices on the same trading date
def test_history_rejects_same_date_conflicts(monkeypatch):
    history = make_history(
        [
            "2026-11-02 09:30:00",
            "2026-11-02 16:00:00",
            "2026-11-03 16:00:00",
        ],
        [100, 120, 105],
    )

    history.index = history.index.tz_localize(
        "America/New_York"
    )

    mock_yahoo_history(monkeypatch, history)

    with pytest.raises(ValueError, match="(?i)duplicate"):
        core.fetch_history("TEST", "2y")


# HIST-11: Same closing price but conflicting volume
def test_history_rejects_conflicting_volume(monkeypatch):
    history = make_history(
        ["2026-11-02", "2026-11-02", "2026-11-03"],
        [100, 100, 105],
    )

    history.iloc[1, history.columns.get_loc("Volume")] = 2000

    mock_yahoo_history(monkeypatch, history)

    with pytest.raises(ValueError, match="(?i)duplicate"):
        core.fetch_history("TEST", "2y")



# HIST-12: Reject non-datetime indexes
def test_history_rejects_invalid_date_index(monkeypatch):
    history = make_history(
        ["2026-11-02", "2026-11-03"],
        [100, 105],
    )

    history.index = pd.Index(["invalid", "unknown"])

    mock_yahoo_history(monkeypatch, history)

    with pytest.raises(ValueError, match="(?i)date index"):
        core.fetch_history("TEST", "2y")


# HIST-13: Reject missing timestamps
def test_history_rejects_missing_timestamps(monkeypatch):
    history = make_history(
        ["2026-11-02", None, "2026-11-04"],
        [100, 105, 110],
    )

    mock_yahoo_history(monkeypatch, history)

    with pytest.raises(ValueError, match="(?i)missing timestamp"):
        core.fetch_history("TEST", "2y")


# HIST-14: Validate incompatible index types before sorting
def test_history_rejects_mixed_index_types(monkeypatch):
    history = make_history(
        ["2026-11-02", "2026-11-03"],
        [100, 105],
    )

    history.index = pd.Index(
        [123, "invalid"],
        dtype="object",
    )

    mock_yahoo_history(monkeypatch, history)

    with pytest.raises(ValueError, match="(?i)date index"):
        core.fetch_history("TEST", "2y")
