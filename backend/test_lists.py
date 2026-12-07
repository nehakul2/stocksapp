import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api
import core

from db import init_db

init_db()
client = TestClient(api.app)
_n = [0]


def new_user():
    _n[0] += 1
    r = client.post("/api/auth/signup", json={"email": f"lists{_n[0]}@example.com", "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def history(closes, n=260):
    """`closes` are the final closes; earlier days are flat at 100."""
    c = np.full(n, 100.0)
    c[-len(closes):] = closes
    idx = pd.date_range("2025-01-01", periods=n)
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=idx)


PRICES = {"TGT": [100, 110], "WMT": [100, 90]}


@pytest.fixture(autouse=True)
def patch(monkeypatch):
    monkeypatch.setattr(core, "fetch_history", lambda t, p: history(PRICES[t]) if t in PRICES else (_ for _ in ()).throw(ValueError("no data")))


# ---- watchlists
def test_new_user_gets_one_empty_default_list():
    h = new_user()
    lists = client.get("/api/watchlists", headers=h).json()["watchlists"]
    assert [(w["name"], w["tickers"]) for w in lists] == [("My Watchlist", [])]


def test_existing_single_list_is_carried_into_first_watchlist():
    from db import SessionLocal, User, WatchlistItem
    h = new_user()
    uid = client.get("/api/me", headers=h).json()["id"]
    with SessionLocal() as db:
        db.add(WatchlistItem(user_id=uid, ticker="TGT", position=0))
        db.add(WatchlistItem(user_id=uid, ticker="WMT", position=1))
        db.commit()
    lists = client.get("/api/watchlists", headers=h).json()["watchlists"]
    assert lists[0]["tickers"] == ["TGT", "WMT"]


def test_create_rename_delete_and_rules():
    h = new_user()
    first = client.get("/api/watchlists", headers=h).json()["watchlists"][0]
    r = client.post("/api/watchlists", headers=h, json={"name": "  Retirement  "})
    assert r.status_code == 201 and r.json()["name"] == "Retirement"
    assert client.post("/api/watchlists", headers=h, json={"name": "Retirement"}).status_code == 409
    assert client.post("/api/watchlists", headers=h, json={"name": "   "}).status_code == 400
    wid = r.json()["id"]
    assert client.patch(f"/api/watchlists/{wid}", headers=h, json={"name": "Tech"}).json()["name"] == "Tech"
    assert client.patch(f"/api/watchlists/{wid}", headers=h, json={"name": "My Watchlist"}).status_code == 409
    assert client.delete(f"/api/watchlists/{wid}", headers=h).status_code == 200
    assert client.delete(f"/api/watchlists/{first['id']}", headers=h).status_code == 400  # last one stays


def test_max_ten_watchlists():
    h = new_user()
    client.get("/api/watchlists", headers=h)
    for i in range(9):
        assert client.post("/api/watchlists", headers=h, json={"name": f"L{i}"}).status_code == 201
    assert client.post("/api/watchlists", headers=h, json={"name": "one too many"}).status_code == 400


def test_tickers_are_normalized_and_lists_are_private():
    a, b = new_user(), new_user()

    watchlist = client.get(
        "/api/watchlists", headers=a
    ).json()["watchlists"][0]

    wid = watchlist["id"]
    version = watchlist["version"]

    r = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=a,
        json={
            "tickers": ["tgt", "TGT", ".DJI"],
            "version": version
        }
    )

    assert r.status_code == 200
    assert r.json()["tickers"] == ["TGT", "^DJI"]
    assert r.json()["version"] == version + 1

    assert client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=b,
        json={
            "tickers": ["X"],
            "version": r.json()["version"]
        }
    ).status_code == 404

    assert client.delete(
        f"/api/watchlists/{wid}", headers=b
    ).status_code == 404


def test_legacy_endpoints_use_first_watchlist():
    h = new_user()

    before = client.get(
        "/api/watchlist", headers=h
    )
    assert before.status_code == 200

    version = before.json()["version"]

    response = client.put(
        "/api/watchlist",
        headers=h,
        json={
            "tickers": ["WMT"],
            "version": version
        }
    )

    assert response.status_code == 200
    assert response.json()["version"] == version + 1

    watchlists = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"]

    assert watchlists[0]["tickers"] == ["WMT"]
    assert watchlists[0]["version"] == version + 1

def test_legacy_endpoint_rejects_stale_version():
    h = new_user()

    # Retrieve the initial watchlist.
    before = client.get(
        "/api/watchlist", headers=h
    ).json()

    version = before["version"]

    # Client A updates the watchlist.
    response_a = client.put(
        "/api/watchlist",
        headers=h,
        json={
            "tickers": ["TGT"],
            "version": version
        }
    )

    assert response_a.status_code == 200

    # Client B attempts to update using the stale version.
    response_b = client.put(
        "/api/watchlist",
        headers=h,
        json={
            "tickers": ["WMT"],
            "version": version
        }
    )

    assert response_b.status_code == 409

    # Verify Client A's changes were preserved.
    after = client.get(
        "/api/watchlist", headers=h
    ).json()

    assert after["tickers"] == ["TGT"]
    assert after["version"] == version + 1

def test_legacy_update_without_version_is_rejected():
    h = new_user()

    before = client.get(
        "/api/watchlist", headers=h
    ).json()

    version = before["version"]

    # Older client attempts an update without a version.
    response = client.put(
        "/api/watchlist",
        headers=h,
        json={"tickers": ["TGT", "WMT"]}
    )

    assert response.status_code == 422

    # Verify that the rejected request changed nothing.
    after = client.get(
        "/api/watchlist", headers=h
    ).json()

    assert after["tickers"] == before["tickers"]
    assert after["version"] == version

    # A version-aware client submits a valid update.
    response = client.put(
        "/api/watchlist",
        headers=h,
        json={
            "tickers": ["AAPL"],
            "version": version
        }
    )

    assert response.status_code == 200
    assert response.json()["version"] == version + 1

    # Verify the valid update was persisted.
    final = client.get(
        "/api/watchlist", headers=h
    ).json()

    assert final["tickers"] == ["AAPL"]
    assert final["version"] == version + 1




def test_stale_watchlist_update_is_rejected():
    h = new_user()

    # Both browsers load the same watchlist.
    watchlist = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"][0]

    wid = watchlist["id"]
    version = watchlist["version"]

    # Browser A updates the watchlist.
    response_a = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=h,
        json={
            "tickers": ["TGT"],
            "version": version
        }
    )

    assert response_a.status_code == 200

    # Browser B submits an outdated version.
    response_b = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=h,
        json={
            "tickers": ["WMT"],
            "version": version
        }
    )

    assert response_b.status_code == 409

    # Verify Browser A's changes are preserved.
    final_watchlist = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"][0]

    assert final_watchlist["tickers"] == ["TGT"]
    assert final_watchlist["version"] == version + 1

def test_watchlist_update_rolls_back_on_failure(monkeypatch):
    from sqlalchemy.orm import Session

    h = new_user()

    watchlist = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"][0]

    wid = watchlist["id"]

    # Establish the initial committed state.
    response = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=h,
        json={
            "tickers": ["TGT", "WMT"],
            "version": watchlist["version"]
        }
    )
    assert response.status_code == 200

    before = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"][0]

    # Simulate a failure before commit.
    def failing_commit(self):
        self.flush()
        raise RuntimeError("Simulated database failure")

    with monkeypatch.context() as m:
        m.setattr(Session, "commit", failing_commit)

        with pytest.raises(
            RuntimeError,
            match="Simulated database failure"
        ):
            client.put(
                f"/api/watchlists/{wid}/tickers",
                headers=h,
                json={
                    "tickers": ["AAPL"],
                    "version": before["version"]
                }
            )

    # Verify the original committed state.
    after = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"][0]

    assert after["version"] == before["version"]
    assert after["tickers"] == ["TGT", "WMT"]

def test_updating_second_watchlist_preserves_first():
    h = new_user()

    # Retrieve the first watchlist.
    first = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"][0]

    # Populate the first watchlist.
    response = client.put(
        f"/api/watchlists/{first['id']}/tickers",
        headers=h,
        json={
            "tickers": ["TGT", "WMT"],
            "version": first["version"]
        }
    )

    assert response.status_code == 200

    # Create a second watchlist.
    response = client.post(
        "/api/watchlists",
        headers=h,
        json={"name": "Technology"}
    )

    assert response.status_code == 201

    second_id = response.json()["id"]

    # Retrieve both watchlists.
    watchlists = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"]

    before = {w["id"]: w for w in watchlists}

    # Update only the second watchlist.
    response = client.put(
        f"/api/watchlists/{second_id}/tickers",
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT"],
            "version": before[second_id]["version"]
        }
    )

    assert response.status_code == 200

    # Retrieve the final database state.
    watchlists = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"]

    after = {w["id"]: w for w in watchlists}

    # First watchlist must remain unchanged.
    assert after[first["id"]]["tickers"] == ["TGT", "WMT"]
    assert after[first["id"]]["version"] == before[first["id"]]["version"]

    # Second watchlist must contain the new tickers.
    assert after[second_id]["tickers"] == ["AAPL", "MSFT"]
    assert after[second_id]["version"] == before[second_id]["version"] + 1


def test_watchlist_update_returns_new_version():
    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    original_version = wl["version"]

    response = client.put(
        f"/api/watchlists/{wl['id']}/tickers",
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT"],
            "version": original_version
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["tickers"] == ["AAPL", "MSFT"]
    assert data["version"] == original_version + 1

    # Use the returned version for the next update
    # without making another GET request.

    response = client.put(
        f"/api/watchlists/{wl['id']}/tickers",
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT", "GOOGL"],
            "version": data["version"]
        }
    )

    assert response.status_code == 200
    assert response.json()["version"] == original_version + 2


def test_legacy_update_returns_new_version():
    h = new_user()

    original = client.get(
        "/api/watchlist",
        headers=h
    ).json()

    original_version = original["version"]

    response = client.put(
        "/api/watchlist",
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT"],
            "version": original_version
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["tickers"] == ["AAPL", "MSFT"]
    assert data["version"] == original_version + 1

    # Verify the returned version can be reused.

    response = client.put(
        "/api/watchlist",
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT", "GOOGL"],
            "version": data["version"]
        }
    )

    assert response.status_code == 200
    assert response.json()["version"] == original_version + 2

def test_parallel_watchlist_updates_same_version():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    h = new_user()

    # Retrieve the initial watchlist.
    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    watchlist_id = wl["id"]
    original_version = wl["version"]

    url = f"/api/watchlists/{watchlist_id}/tickers"

    # Two different updates using the same version.
    payload_a = {
        "tickers": ["AAPL", "MSFT", "GOOGL"],
        "version": original_version
    }

    payload_b = {
        "tickers": ["AAPL", "MSFT", "AMZN"],
        "version": original_version
    }

    # Synchronize both worker threads.
    barrier = Barrier(2)

    def update_watchlist(payload):
        barrier.wait(timeout=10)

        response = client.put(
            url,
            headers=h,
            json=payload
        )

        return {
            "status": response.status_code,
            "body": response.json(),
            "payload": payload
        }

    # Execute both updates in parallel.
    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(
            update_watchlist, payload_a
        )

        future_b = executor.submit(
            update_watchlist, payload_b
        )

        result_a = future_a.result()
        result_b = future_b.result()

    results = [result_a, result_b]

    # Exactly one request must succeed.
    statuses = sorted(r["status"] for r in results)

    assert statuses == [200, 409], results

    winner = next(
        r for r in results if r["status"] == 200
    )

    loser = next(
        r for r in results if r["status"] == 409
    )

    # Retrieve the final database state.
    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"]

    final_wl = next(
        w for w in final if w["id"] == watchlist_id
    )

    # Version must increment exactly once.
    assert final_wl["version"] == original_version + 1

    # Only the winning request's data must persist.
    assert final_wl["tickers"] == winner["payload"]["tickers"]

    # Successful response must contain the correct version.
    assert winner["body"]["version"] == original_version + 1

    # The rejected request must not overwrite the data.
    assert final_wl["tickers"] != loser["payload"]["tickers"]

    print("\nRequest A:", result_a)
    print("Request B:", result_b)
    print("Final watchlist:", final_wl)

def test_ten_parallel_watchlist_updates():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    watchlist_id = wl["id"]
    original_version = wl["version"]

    url = f"/api/watchlists/{watchlist_id}/tickers"

    stocks = [
        "AAPL",
        "MSFT",
        "GOOGL",
        "AMZN",
        "NVDA",
        "META",
        "TSLA",
        "WMT",
        "TGT",
        "COST"
    ]

    barrier = Barrier(len(stocks))

    def update_watchlist(ticker):
        payload = {
            "tickers": [ticker],
            "version": original_version
        }

        barrier.wait(timeout=10)

        response = client.put(
            url,
            headers=h,
            json=payload
        )

        return {
            "ticker": ticker,
            "status": response.status_code,
            "body": response.json()
        }

    # Execute all ten requests concurrently.
    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(
            executor.map(update_watchlist, stocks)
        )

    successful = [
        r for r in results if r["status"] == 200
    ]

    conflicts = [
        r for r in results if r["status"] == 409
    ]

    # Exactly one winner and nine conflicts.
    assert len(successful) == 1, results
    assert len(conflicts) == 9, results

    winner = successful[0]

    # Retrieve the final database state.
    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"]

    final_wl = next(
        w for w in final if w["id"] == watchlist_id
    )

    # Version must increment exactly once.
    assert final_wl["version"] == original_version + 1

    # Only the winning ticker should persist.
    assert final_wl["tickers"] == [winner["ticker"]]

    # Validate successful response.
    assert winner["body"]["version"] == original_version + 1
    assert winner["body"]["tickers"] == [winner["ticker"]]

    print("\nConcurrent update results:")

    for result in results:
        print(
            f"{result['ticker']}: "
            f"HTTP {result['status']}"
        )

    print("Successful requests:", len(successful))
    print("Conflicting requests:", len(conflicts))
    print("Winning ticker:", winner["ticker"])
    print("Final watchlist:", final_wl)

def test_parallel_updates_to_different_watchlists():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    h = new_user()

    # Retrieve the default watchlist.
    first = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    # Create a second watchlist.
    response = client.post(
        "/api/watchlists",
        headers=h,
        json={"name": "Technology"}
    )

    assert response.status_code in (200, 201)

    # Retrieve both watchlists.
    watchlists = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"]

    first = next(
        w for w in watchlists
        if w["id"] == first["id"]
    )

    second = next(
        w for w in watchlists
        if w["name"] == "Technology"
    )

    barrier = Barrier(2)

    def update_watchlist(wl, tickers):
        barrier.wait(timeout=10)

        response = client.put(
            f"/api/watchlists/{wl['id']}/tickers",
            headers=h,
            json={
                "tickers": tickers,
                "version": wl["version"]
            }
        )

        return {
            "status": response.status_code,
            "body": response.json()
        }

    # Execute independent updates concurrently.
    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(
            update_watchlist,
            first,
            ["TGT", "WMT", "COST"]
        )

        future_b = executor.submit(
            update_watchlist,
            second,
            ["AAPL", "MSFT", "NVDA"]
        )

        result_a = future_a.result()
        result_b = future_b.result()

    # Both requests must succeed.
    assert result_a["status"] == 200, result_a
    assert result_b["status"] == 200, result_b

    # Retrieve final database state.
    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"]

    final_first = next(
        w for w in final
        if w["id"] == first["id"]
    )

    final_second = next(
        w for w in final
        if w["id"] == second["id"]
    )

    # Verify independent data updates.
    assert final_first["tickers"] == [
        "TGT", "WMT", "COST"
    ]

    assert final_second["tickers"] == [
        "AAPL", "MSFT", "NVDA"
    ]

    # Each version should increment independently.
    assert final_first["version"] == first["version"] + 1

    assert final_second["version"] == second["version"] + 1

    assert result_a["body"]["version"] == final_first["version"]
    assert result_b["body"]["version"] == final_second["version"]

    print("\nRequest A:", result_a)
    print("Request B:", result_b)
    print("First watchlist:", final_first)
    print("Second watchlist:", final_second)

def test_parallel_updates_by_different_users():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    # Create two independent authenticated users.
    h_a = new_user()
    h_b = new_user()

    wl_a = client.get(
        "/api/watchlists",
        headers=h_a
    ).json()["watchlists"][0]

    wl_b = client.get(
        "/api/watchlists",
        headers=h_b
    ).json()["watchlists"][0]

    assert wl_a["id"] != wl_b["id"]

    tickers_a = ["TGT", "WMT", "COST"]
    tickers_b = ["AAPL", "MSFT", "NVDA"]

    barrier = Barrier(2)

    def update_watchlist(headers, wl, tickers):
        barrier.wait(timeout=10)

        response = client.put(
            f"/api/watchlists/{wl['id']}/tickers",
            headers=headers,
            json={
                "tickers": tickers,
                "version": wl["version"]
            }
        )

        return {
            "status": response.status_code,
            "body": response.json()
        }

    # Execute requests concurrently.
    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(
            update_watchlist, h_a, wl_a, tickers_a
        )

        future_b = executor.submit(
            update_watchlist, h_b, wl_b, tickers_b
        )

        result_a = future_a.result()
        result_b = future_b.result()

    # Both updates must succeed.
    assert result_a["status"] == 200, result_a
    assert result_b["status"] == 200, result_b

    # Verify each user's final watchlist.
    final_a = client.get(
        "/api/watchlists",
        headers=h_a
    ).json()["watchlists"]

    final_b = client.get(
        "/api/watchlists",
        headers=h_b
    ).json()["watchlists"]

    assert len(final_a) == 1
    assert len(final_b) == 1

    assert final_a[0]["id"] == wl_a["id"]
    assert final_b[0]["id"] == wl_b["id"]

    assert final_a[0]["tickers"] == tickers_a
    assert final_b[0]["tickers"] == tickers_b

    assert final_a[0]["version"] == wl_a["version"] + 1
    assert final_b[0]["version"] == wl_b["version"] + 1

    # Validate authorization.
    # User A attempts to update User B's watchlist.
    unauthorized = client.put(
        f"/api/watchlists/{wl_b['id']}/tickers",
        headers=h_a,
        json={
            "tickers": ["TSLA"],
            "version": final_b[0]["version"]
        }
    )

    assert unauthorized.status_code == 404

    # Verify User B's data remains unchanged.
    verified_b = client.get(
        "/api/watchlists",
        headers=h_b
    ).json()["watchlists"][0]

    assert verified_b == final_b[0]

    print("\nUser A response:", result_a)
    print("User B response:", result_b)
    print("User A watchlist:", final_a)
    print("User B watchlist:", final_b)
    print("Unauthorized update:", unauthorized.status_code)
    print("User B data remains unchanged")

def test_parallel_add_and_remove_tickers():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    url = f"/api/watchlists/{wl['id']}/tickers"

    # Establish the initial watchlist.
    original_tickers = ["AAPL", "MSFT", "GOOGL"]

    response = client.put(
        url,
        headers=h,
        json={
            "tickers": original_tickers,
            "version": wl["version"]
        }
    )

    assert response.status_code == 200

    original_version = response.json()["version"]

    # Browser A adds NVDA.
    add_tickers = [
        "AAPL", "MSFT", "GOOGL", "NVDA"
    ]

    # Browser B removes MSFT.
    remove_tickers = ["AAPL", "GOOGL"]

    barrier = Barrier(2)

    def update_watchlist(operation, tickers):
        barrier.wait(timeout=10)

        response = client.put(
            url,
            headers=h,
            json={
                "tickers": tickers,
                "version": original_version
            }
        )

        return {
            "operation": operation,
            "status": response.status_code,
            "body": response.json(),
            "tickers": tickers
        }

    # Execute both operations concurrently.
    with ThreadPoolExecutor(max_workers=2) as executor:
        future_add = executor.submit(
            update_watchlist,
            "ADD",
            add_tickers
        )

        future_remove = executor.submit(
            update_watchlist,
            "REMOVE",
            remove_tickers
        )

        result_add = future_add.result()
        result_remove = future_remove.result()

    results = [result_add, result_remove]

    # Exactly one operation must succeed.
    assert sorted(
        r["status"] for r in results
    ) == [200, 409], results

    winner = next(
        r for r in results if r["status"] == 200
    )

    loser = next(
        r for r in results if r["status"] == 409
    )

    # Verify final database state.
    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    assert final["version"] == original_version + 1
    assert final["tickers"] == winner["tickers"]

    assert winner["body"]["tickers"] == final["tickers"]
    assert winner["body"]["version"] == final["version"]

    # Validate business behavior.
    if winner["operation"] == "ADD":
        assert "NVDA" in final["tickers"]
        assert "MSFT" in final["tickers"]
    else:
        assert "MSFT" not in final["tickers"]
        assert "NVDA" not in final["tickers"]

    print("\nADD operation:", result_add)
    print("REMOVE operation:", result_remove)
    print("Winning operation:", winner["operation"])
    print("Rejected operation:", loser["operation"])
    print("Final watchlist:", final)

def test_parallel_named_and_legacy_updates():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    h = new_user()

    # Retrieve the default watchlist using the named API.
    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    watchlist_id = wl["id"]
    original_version = wl["version"]

    # Retrieve the same watchlist using the legacy API.
    legacy = client.get(
        "/api/watchlist",
        headers=h
    ).json()

    # Both endpoints must expose the same state.
    assert legacy["version"] == original_version
    assert legacy["tickers"] == wl["tickers"]

    named_url = (
        f"/api/watchlists/{watchlist_id}/tickers"
    )

    legacy_url = "/api/watchlist"

    named_tickers = ["AAPL", "MSFT"]
    legacy_tickers = ["TGT", "WMT"]

    barrier = Barrier(2)

    def update_watchlist(api, url, tickers):
        barrier.wait(timeout=10)

        response = client.put(
            url,
            headers=h,
            json={
                "tickers": tickers,
                "version": original_version
            }
        )

        return {
            "api": api,
            "status": response.status_code,
            "body": response.json(),
            "tickers": tickers
        }

    # Execute both API requests concurrently.
    with ThreadPoolExecutor(max_workers=2) as executor:

        future_named = executor.submit(
            update_watchlist,
            "NAMED",
            named_url,
            named_tickers
        )

        future_legacy = executor.submit(
            update_watchlist,
            "LEGACY",
            legacy_url,
            legacy_tickers
        )

        result_named = future_named.result()
        result_legacy = future_legacy.result()

    results = [result_named, result_legacy]

    # Exactly one request must succeed.
    assert sorted(
        r["status"] for r in results
    ) == [200, 409], results

    winner = next(
        r for r in results if r["status"] == 200
    )

    loser = next(
        r for r in results if r["status"] == 409
    )

    # Retrieve final state through both APIs.
    final_named = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    final_legacy = client.get(
        "/api/watchlist",
        headers=h
    ).json()

    # Both APIs must expose the winning update.
    assert final_named["tickers"] == winner["tickers"]
    assert final_legacy["tickers"] == winner["tickers"]

    # Version must increment exactly once.
    assert final_named["version"] == original_version + 1
    assert final_legacy["version"] == original_version + 1

    # Validate the successful response.
    assert winner["body"]["version"] == original_version + 1
    assert winner["body"]["tickers"] == winner["tickers"]

    print("\nNamed API response:", result_named)
    print("Legacy API response:", result_legacy)
    print("Winning API:", winner["api"])
    print("Rejected API:", loser["api"])
    print("Final named watchlist:", final_named)
    print("Final legacy watchlist:", final_legacy)


def test_concurrent_update_after_transaction_rollback(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from sqlalchemy.orm import Session
    from sqlalchemy import event
    from db import engine
    from fastapi.testclient import TestClient

    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    url = f"/api/watchlists/{wl['id']}/tickers"

    # Establish the original watchlist.
    response = client.put(
        url,
        headers=h,
        json={
            "tickers": ["TGT", "WMT"],
            "version": wl["version"]
        }
    )

    # Create alerts for the original tickers.
    wid = wl["id"]

    alert1 = add(h, wid, "TGT", "price_above", 105)
    alert2 = add(h, wid, "WMT", "price_below", 95)

    assert alert1.status_code == 201
    assert alert2.status_code == 201

    # Capture original alert configurations.
    alerts_before = client.get(
        f"/api/watchlists/{wid}/alerts",
        headers=h
    ).json()["alerts"]

    assert len(alerts_before) == 2

    print("\nOriginal alerts:", alerts_before)

    assert response.status_code == 200
    original_version = response.json()["version"]

    # Synchronization events.
    a_flushed = Event()
    b_attempting_update = Event()
    failure_injected = Event()

    original_commit = Session.commit

    def controlled_commit(self):
        # Identify Transaction A by its pending AAPL ticker.
        is_transaction_a = any(
            obj.__class__.__name__ == "WatchlistTicker"
            and obj.ticker == "AAPL"
            for obj in self.new
        )

        if is_transaction_a:
            # Send pending changes to the database.
            self.flush()

            print("\nTransaction A: Changes flushed")

            a_flushed.set()

            # Wait until Transaction B reaches its update.
            assert b_attempting_update.wait(timeout=10), (
                "Transaction B did not reach its update"
            )

            failure_injected.set()

            print("Transaction A: Injecting failure")

            raise RuntimeError(
                "Simulated transaction failure"
            )

        return original_commit(self)

    def before_cursor_execute(
        conn, cursor, statement,
        parameters, context, executemany
    ):
        normalized = statement.strip().upper()

        if (
            a_flushed.is_set()
            and normalized.startswith("UPDATE WATCHLISTS SET")
        ):
            print("Transaction B: Attempting update")
            b_attempting_update.set()

    # Inject the controlled failure.
    monkeypatch.setattr(
        Session,
        "commit",
        controlled_commit
    )

    # Observe database update attempts.
    event.listen(
        engine,
        "before_cursor_execute",
        before_cursor_execute
    )

    def transaction_a():
        # Convert unhandled application exceptions
        # into HTTP 500 responses for this request.
        with TestClient(
            client.app,
            raise_server_exceptions=False
        ) as failing_client:

            response = failing_client.put(
                url,
                headers=h,
                json={
                    "tickers": ["AAPL"],
                    "version": original_version
                }
            )

            return response.status_code

    def transaction_b():
        assert a_flushed.wait(timeout=10), (
            "Transaction A did not flush"
        )

        response = client.put(
            url,
            headers=h,
            json={
                "tickers": ["TGT", "WMT", "NVDA"],
                "version": original_version
            }
        )

        return {
            "status": response.status_code,
            "body": response.json()
        }

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            future_a = executor.submit(transaction_a)
            future_b = executor.submit(transaction_b)

            result_a = future_a.result()
            result_b = future_b.result()

    finally:
        event.remove(
            engine,
            "before_cursor_execute",
            before_cursor_execute
        )

    # Confirm the intended failure actually occurred.
    assert a_flushed.is_set()
    assert b_attempting_update.is_set()
    assert failure_injected.is_set()

    # Transaction A fails; Transaction B succeeds.
    assert result_a == 500, result_a
    assert result_b["status"] == 200, result_b

    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    # Only Transaction B's changes should persist.
    assert final["tickers"] == [
        "TGT", "WMT", "NVDA"
    ]

    assert final["version"] == original_version + 1

    assert result_b["body"]["version"] == final["version"]
    assert result_b["body"]["tickers"] == final["tickers"]

    assert "AAPL" not in final["tickers"]
        # Verify alerts survived the failed transaction.
    alerts_after = client.get(
        f"/api/watchlists/{wid}/alerts",
        headers=h
    ).json()["alerts"]

    assert len(alerts_after) == 2

    assert sorted(
        alerts_after, key=lambda a: a["id"]
    ) == sorted(
        alerts_before, key=lambda a: a["id"]
    )

    print("\nFinal alerts:", alerts_after)
    print("Alert recovery: PASSED")

    print("\nTransaction A status:", result_a)
    print("Transaction B response:", result_b)
    print("Final watchlist:", final)

def test_stale_update_preserves_alerts():

    h = new_user()
    wid = setup_list(h)

    url = f"/api/watchlists/{wid}/tickers"
    alerts_url = f"/api/watchlists/{wid}/alerts"

    # Create alerts for the original tickers.
    alert1 = add(h, wid, "TGT", "price_above", 105)
    alert2 = add(h, wid, "WMT", "price_below", 95)

    assert alert1.status_code == 201
    assert alert2.status_code == 201

    # Capture the original watchlist.
    before = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    original_version = before["version"]

    assert before["tickers"] == ["TGT", "WMT"]

    # Capture original alert configurations.
    alerts_before = client.get(
        alerts_url,
        headers=h
    ).json()["alerts"]

    assert len(alerts_before) == 2

    print("\nOriginal watchlist:", before)
    print("Original alerts:", alerts_before)

    # Request A successfully adds NVDA.
    response_a = client.put(
        url,
        headers=h,
        json={
            "tickers": ["TGT", "WMT", "NVDA"],
            "version": original_version
        }
    )

    assert response_a.status_code == 200

    assert response_a.json()["version"] == (
        original_version + 1
    )

    # Request B attempts to remove TGT
    # using the stale version.
    response_b = client.put(
        url,
        headers=h,
        json={
            "tickers": ["WMT"],
            "version": original_version
        }
    )

    assert response_b.status_code == 409

    # Verify the successful update remains intact.
    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    assert final["tickers"] == [
        "TGT", "WMT", "NVDA"
    ]

    assert final["version"] == original_version + 1

    # Verify neither alert was deleted.
    alerts_after = client.get(
        alerts_url,
        headers=h
    ).json()["alerts"]

    assert len(alerts_after) == 2

    assert sorted(
        alerts_after, key=lambda a: a["id"]
    ) == sorted(
        alerts_before, key=lambda a: a["id"]
    )

    print("\nRequest A status:", response_a.status_code)
    print("Request A response:", response_a.json())

    print("\nRequest B status:", response_b.status_code)
    print("Request B response:", response_b.json())

    print("\nFinal watchlist:", final)
    print("Final alerts:", alerts_after)

    print("Alert preservation: PASSED")

def test_conflict_resolution_refresh_merge_retry():

    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    url = f"/api/watchlists/{wl['id']}/tickers"

    # Establish the original watchlist.
    response = client.put(
        url,
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT", "GOOGL"],
            "version": wl["version"]
        }
    )

    assert response.status_code == 200

    original = response.json()["tickers"]
    original_version = response.json()["version"]

    # Browser A removes MSFT.
    draft_a = ["AAPL", "GOOGL"]

    # Browser B independently adds NVDA.
    draft_b = ["AAPL", "MSFT", "GOOGL", "NVDA"]

    # Browser A saves successfully.
    response_a = client.put(
        url,
        headers=h,
        json={
            "tickers": draft_a,
            "version": original_version
        }
    )

    assert response_a.status_code == 200

    # Browser B attempts to save its stale draft.
    response_b = client.put(
        url,
        headers=h,
        json={
            "tickers": draft_b,
            "version": original_version
        }
    )

    assert response_b.status_code == 409

    # Browser B refreshes the server state.
    latest = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    assert latest["tickers"] == ["AAPL", "GOOGL"]
    assert latest["version"] == original_version + 1

    # Identify Browser B's actual intended changes.
    added = set(draft_b) - set(original)
    removed = set(original) - set(draft_b)

    assert added == {"NVDA"}
    assert removed == set()

    # Apply intended changes to the latest server state.
    merged = [
        ticker
        for ticker in latest["tickers"]
        if ticker not in removed
    ]

    # Preserve existing order and append new tickers.
    for ticker in draft_b:
        if ticker in added and ticker not in merged:
            merged.append(ticker)

    assert merged == ["AAPL", "GOOGL", "NVDA"]

    # Retry using the refreshed version.
    retry = client.put(
        url,
        headers=h,
        json={
            "tickers": merged,
            "version": latest["version"]
        }
    )

    assert retry.status_code == 200

    # Verify the final database state.
    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    assert final["tickers"] == [
        "AAPL", "GOOGL", "NVDA"
    ]

    assert final["version"] == original_version + 2

    assert retry.json()["version"] == final["version"]
    assert retry.json()["tickers"] == final["tickers"]

    assert "MSFT" not in final["tickers"]

    print("\nOriginal tickers:", original)
    print("Original version:", original_version)
    print("Browser A status:", response_a.status_code)
    print("Browser B status:", response_b.status_code)
    print("Latest server state:", latest)
    print("Intended additions:", added)
    print("Intended removals:", removed)
    print("Merged tickers:", merged)
    print("Retry status:", retry.status_code)
    print("Final watchlist:", final)
    print("Conflict resolution: PASSED")

def test_conflict_during_conflict_resolution():

    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    url = f"/api/watchlists/{wl['id']}/tickers"

    # Establish the original watchlist.
    response = client.put(
        url,
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT", "GOOGL"],
            "version": wl["version"]
        }
    )

    assert response.status_code == 200

    original = response.json()["tickers"]
    original_version = response.json()["version"]

    # Browser A removes MSFT.
    response_a = client.put(
        url,
        headers=h,
        json={
            "tickers": ["AAPL", "GOOGL"],
            "version": original_version
        }
    )

    assert response_a.status_code == 200

    # Browser B independently adds NVDA.
    draft_b = ["AAPL", "MSFT", "GOOGL", "NVDA"]

    response_b = client.put(
        url,
        headers=h,
        json={
            "tickers": draft_b,
            "version": original_version
        }
    )

    assert response_b.status_code == 409

    # Preserve Browser B's original intent.
    added = set(draft_b) - set(original)
    removed = set(original) - set(draft_b)

    assert added == {"NVDA"}
    assert removed == set()

    def merge_intent(latest_tickers):
        merged = [
            ticker
            for ticker in latest_tickers
            if ticker not in removed
        ]

        for ticker in draft_b:
            if ticker in added and ticker not in merged:
                merged.append(ticker)

        return merged

    # Browser B refreshes after its first conflict.
    latest = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    assert latest["version"] == original_version + 1

    merged = merge_intent(latest["tickers"])

    assert merged == ["AAPL", "GOOGL", "NVDA"]

    # Browser C updates the watchlist before B retries.
    response_c = client.put(
        url,
        headers=h,
        json={
            "tickers": ["AAPL", "GOOGL", "TSLA"],
            "version": latest["version"]
        }
    )

    assert response_c.status_code == 200
    assert response_c.json()["version"] == (
        original_version + 2
    )

    # Browser B retries using a version
    # that has become stale again.
    first_retry = client.put(
        url,
        headers=h,
        json={
            "tickers": merged,
            "version": latest["version"]
        }
    )

    assert first_retry.status_code == 409

    # Refresh again after the second conflict.
    latest_again = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    assert latest_again["tickers"] == [
        "AAPL", "GOOGL", "TSLA"
    ]

    assert latest_again["version"] == (
        original_version + 2
    )

    # Reapply Browser B's original intent.
    merged_again = merge_intent(
        latest_again["tickers"]
    )

    assert merged_again == [
        "AAPL", "GOOGL", "TSLA", "NVDA"
    ]

    # Retry using the latest version.
    second_retry = client.put(
        url,
        headers=h,
        json={
            "tickers": merged_again,
            "version": latest_again["version"]
        }
    )

    assert second_retry.status_code == 200

    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    assert final["tickers"] == [
        "AAPL", "GOOGL", "TSLA", "NVDA"
    ]

    assert final["version"] == original_version + 3

    assert second_retry.json()["version"] == final["version"]
    assert second_retry.json()["tickers"] == final["tickers"]

    assert "MSFT" not in final["tickers"]

    print("\nOriginal tickers:", original)
    print("Original version:", original_version)
    print("Browser A status:", response_a.status_code)
    print("Browser B status:", response_b.status_code)
    print("First merged draft:", merged)
    print("Browser C status:", response_c.status_code)
    print("First retry status:", first_retry.status_code)
    print("Latest server state:", latest_again)
    print("Second merged draft:", merged_again)
    print("Second retry status:", second_retry.status_code)
    print("Final watchlist:", final)
    print("Repeated conflict resolution: PASSED")

def test_retry_after_lost_successful_response():

    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    url = f"/api/watchlists/{wl['id']}/tickers"

    # Establish the original watchlist.
    response = client.put(
        url,
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT"],
            "version": wl["version"]
        }
    )

    assert response.status_code == 200

    original_version = response.json()["version"]

    # Customer intends to add NVDA.
    payload = {
        "tickers": ["AAPL", "MSFT", "NVDA"],
        "version": original_version
    }

    # First request succeeds on the server.
    first_response = client.put(
        url,
        headers=h,
        json=payload
    )

    assert first_response.status_code == 200

    assert first_response.json()["version"] == (
        original_version + 1
    )

    print("\nOriginal version:", original_version)
    print("First request status:", first_response.status_code)

    # Simulate the browser not receiving the response.
    # The browser still holds the original payload
    # and original version.
    print("Simulating lost successful response")

    # Customer retries the identical request.
    retry = client.put(
        url,
        headers=h,
        json=payload
    )

    assert retry.status_code == 409

    # Retrieve the actual server state.
    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    # The original successful update remains intact.
    assert final["tickers"] == [
        "AAPL", "MSFT", "NVDA"
    ]

    # The retry must not increment the version.
    assert final["version"] == original_version + 1

    # Verify no duplicate tickers.
    assert final["tickers"].count("NVDA") == 1

    # Check whether the desired state already exists.
    desired_state_exists = (
        final["tickers"] == payload["tickers"]
    )

    assert desired_state_exists

    print("Retry status:", retry.status_code)
    print("Retry response:", retry.json())
    print("Final watchlist:", final)
    print("Desired state exists:", desired_state_exists)
    print("Lost response recovery: PASSED")


def test_parallel_versioned_and_unversioned_updates():

    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    url = f"/api/watchlists/{wl['id']}/tickers"

    # Establish the original watchlist.
    response = client.put(
        url,
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT"],
            "version": wl["version"]
        }
    )

    assert response.status_code == 200

    original_version = response.json()["version"]

    barrier = Barrier(2)

    # New client sends the expected version.
    def versioned_update():

        barrier.wait(timeout=10)

        response = client.put(
            url,
            headers=h,
            json={
                "tickers": ["AAPL", "MSFT", "NVDA"],
                "version": original_version
            }
        )

        return {
            "status": response.status_code,
            "body": response.json()
        }

    # Old client does not send a version.
    def unversioned_update():

        barrier.wait(timeout=10)

        response = client.put(
            url,
            headers=h,
            json={
                "tickers": ["AAPL", "MSFT", "TSLA"]
            }
        )

        return {
            "status": response.status_code,
            "body": response.json()
        }

    # Execute both requests concurrently.
    with ThreadPoolExecutor(max_workers=2) as executor:

        future_new = executor.submit(versioned_update)
        future_old = executor.submit(unversioned_update)

        result_new = future_new.result()
        result_old = future_old.result()

    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    # The old client bypasses the version check.
        # The unversioned client must be rejected.
    assert result_old["status"] == 422

    # The versioned client must succeed.
    assert result_new["status"] == 200

    # Verify only the versioned client's changes persist.
    assert final["tickers"] == [
        "AAPL", "MSFT", "NVDA"
    ]

    assert "TSLA" not in final["tickers"]

    # Exactly one successful update occurred.
    assert final["version"] == original_version + 1

    assert result_new["body"]["version"] == final["version"]
    assert result_new["body"]["tickers"] == final["tickers"]

    print("Original version:", original_version)
    print("Versioned client:", result_new)
    print("Unversioned client:", result_old)
    print("Final watchlist:", final)
    print("Mixed client concurrency protection: PASSED")

def test_unversioned_client_cannot_overwrite_versioned_update():

    h = new_user()

    wl = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    url = f"/api/watchlists/{wl['id']}/tickers"

    # Establish the original watchlist.
    response = client.put(
        url,
        headers=h,
        json={
            "tickers": ["AAPL", "MSFT"],
            "version": wl["version"]
        }
    )

    assert response.status_code == 200

    original_version = response.json()["version"]

    # Both clients prepare drafts from the same snapshot.
    new_client_draft = ["AAPL", "MSFT", "NVDA"]
    old_client_draft = ["AAPL", "MSFT", "TSLA"]

    # Version-aware client saves first.
    versioned_response = client.put(
        url,
        headers=h,
        json={
            "tickers": new_client_draft,
            "version": original_version
        }
    )

    assert versioned_response.status_code == 200

    assert versioned_response.json()["version"] == (
        original_version + 1
    )

    # Old client saves its stale draft without a version.
    unversioned_response = client.put(
        url,
        headers=h,
        json={
            "tickers": old_client_draft
        }
    )

    assert unversioned_response.status_code == 422

    # Verify the final database state.
    final = client.get(
        "/api/watchlists",
        headers=h
    ).json()["watchlists"][0]

    # Only the versioned update should have succeeded.
    assert final["version"] == original_version + 1
    assert final["tickers"] == new_client_draft

    # Verify that the stale draft did not overwrite the update.
    assert "NVDA" in final["tickers"]
    assert "TSLA" not in final["tickers"]

    print("\nOriginal version:", original_version)
    print("Versioned response:", versioned_response.json())
    print("Unversioned response:", unversioned_response.json())
    print("Final watchlist:", final)
    print("Silent lost update prevented: PASSED")


# ---- alerts
def setup_list(h, tickers=("TGT", "WMT")):
    response = client.get("/api/watchlists", headers=h)
    assert response.status_code == 200

    watchlist = response.json()["watchlists"][0]

    wid = watchlist["id"]
    version = watchlist["version"]

    response = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=h,
        json={
            "tickers": list(tickers),
            "version": version
        }
    )

    assert response.status_code == 200, response.text
    assert response.json()["version"] == version + 1

    return wid


def add(h, wid, ticker, typ, value):
    return client.post(f"/api/watchlists/{wid}/alerts", headers=h, json={"ticker": ticker, "type": typ, "value": value})


def test_alert_validation():
    h = new_user(); wid = setup_list(h)
    assert add(h, wid, "tgt", "price_above", 105).json()["label"] == "Price above 105"
    assert add(h, wid, "TGT", "price_above", 0).status_code == 400
    assert add(h, wid, "TGT", "sma_cross_above", 30).status_code == 400  # not a supported average
    assert add(h, wid, "TGT", "sma_cross_above", 50).status_code == 201
    assert add(h, wid, "TGT", "nonsense", 1).status_code == 400
    assert add(h, wid, "AAPL", "price_above", 1).status_code == 400  # not on this watchlist


def test_removing_a_ticker_removes_its_alerts_and_alerts_are_private():
    a, b = new_user(), new_user()
    wid = setup_list(a)

    alert_response = add(a, wid, "TGT", "price_above", 105)
    assert alert_response.status_code == 201

    aid = alert_response.json()["id"]

    assert client.delete(
        f"/api/alerts/{aid}", headers=b
    ).status_code == 404

    before = client.get(
        "/api/watchlists", headers=a
    ).json()["watchlists"][0]

    version = before["version"]

    response = client.put(
        f"/api/watchlists/{wid}/tickers",
        headers=a,
        json={
            "tickers": ["WMT"],
            "version": version
        }
    )

    assert response.status_code == 200
    assert response.json()["tickers"] == ["WMT"]
    assert response.json()["version"] == version + 1

    alerts_response = client.get(
        f"/api/watchlists/{wid}/alerts", headers=a
    )

    assert alerts_response.status_code == 200
    assert alerts_response.json()["alerts"] == []


def test_alerts_are_restored_on_watchlist_update_failure(monkeypatch):
    from sqlalchemy.orm import Session

    h = new_user()
    wid = setup_list(h)

    # Create two alerts.
    alert1 = add(h, wid, "TGT", "price_above", 105)
    alert2 = add(h, wid, "WMT", "price_below", 95)

    assert alert1.status_code == 201
    assert alert2.status_code == 201

    # Capture the original watchlist state.
    before = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"][0]

    # Capture the original alerts.
    alerts_before = client.get(
        f"/api/watchlists/{wid}/alerts",
        headers=h
    ).json()["alerts"]

    assert len(alerts_before) == 2

    # Simulate a failure before commit.
    def failing_commit(self):
        self.flush()
        raise RuntimeError("Simulated database failure")

    with monkeypatch.context() as m:
        m.setattr(Session, "commit", failing_commit)

        with pytest.raises(
            RuntimeError,
            match="Simulated database failure"
        ):
            client.put(
                f"/api/watchlists/{wid}/tickers",
                headers=h,
                json={
                    "tickers": ["AAPL"],
                    "version": before["version"]
                }
            )

    # Verify the watchlist was restored.
    after = client.get(
        "/api/watchlists", headers=h
    ).json()["watchlists"][0]

    assert after["version"] == before["version"]
    assert after["tickers"] == before["tickers"]

    # Verify both original alerts were restored.
    alerts_after = client.get(
        f"/api/watchlists/{wid}/alerts",
        headers=h
    ).json()["alerts"]

    assert len(alerts_after) == 2

    assert sorted(alerts_after, key=lambda a: a["id"]) == sorted(
        alerts_before, key=lambda a: a["id"]
    )

def test_check_fires_price_alerts_and_logs_once_per_day():
    h = new_user(); wid = setup_list(h)
    add(h, wid, "TGT", "price_above", 105)   # TGT closes 110 -> fires
    add(h, wid, "TGT", "price_below", 105)   # does not fire
    add(h, wid, "WMT", "price_below", 95)    # WMT closes 90 -> fires
    out = client.post("/api/alerts/check", headers=h).json()
    assert sorted(f["ticker"] for f in out["firing"]) == ["TGT", "WMT"]
    assert out["checked"] == 3
    client.post("/api/alerts/check", headers=h)  # same day again
    events = client.get("/api/alerts/history", headers=h).json()["events"]
    assert len(events) == 2
    assert client.delete("/api/alerts/history", headers=h).status_code == 200
    assert client.get("/api/alerts/history", headers=h).json()["events"] == []


def test_sma_cross_fires_only_on_the_crossing_day(monkeypatch):
    # flat at 100 for ages, then 99 (below the average) and 101 (back above it): crossed above today
    monkeypatch.setitem(PRICES, "TGT", [99, 101])
    h = new_user(); wid = setup_list(h)
    add(h, wid, "TGT", "sma_cross_above", 20)
    add(h, wid, "TGT", "sma_cross_below", 20)
    out = client.post("/api/alerts/check", headers=h).json()
    assert [f["type"] for f in out["firing"]] == ["sma_cross_above"]
    monkeypatch.setitem(PRICES, "TGT", [101, 102])  # above yesterday and today: no new cross
    assert client.post("/api/alerts/check", headers=h).json()["firing"] == []


def test_check_reports_tickers_it_could_not_load(monkeypatch):
    h = new_user(); wid = setup_list(h, ("TGT", "ZZZ"))
    add(h, wid, "ZZZ", "price_above", 1)
    out = client.post("/api/alerts/check", headers=h).json()
    assert out["unavailable"] == ["ZZZ"] and out["firing"] == []


def test_alerts_require_login():
    assert client.post("/api/alerts/check").status_code == 401
    assert client.get("/api/watchlists").status_code == 401


# ---- CSV
def test_export_csv_newest_first_and_validation():
    r = client.get("/api/stocks/tgt/export.csv", params={"start": "2025-09-01", "end": "2025-09-05"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'filename="TGT_2025-09-01_to_2025-09-05.csv"' in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert lines[0] == "Date,Open,High,Low,Close"
    assert lines[1].startswith("2025-09-05") and lines[-1].startswith("2025-09-01")
    assert client.get("/api/stocks/tgt/export.csv", params={"start": "2025-09-05", "end": "2025-09-01"}).status_code == 400
    assert client.get("/api/stocks/tgt/export.csv", params={"start": "nope", "end": "2025-09-01"}).status_code == 400
    assert client.get("/api/stocks/tgt/export.csv", params={"start": "2020-01-01", "end": "2020-01-03"}).status_code == 404


# ---- first-load race
def test_two_requests_creating_the_first_watchlist_at_once_both_succeed(monkeypatch):
    """A request that loses the race to create 'My Watchlist' must use the winner's, not crash."""
    from sqlalchemy.orm import Session
    from db import SessionLocal, Watchlist
    h = new_user()
    uid = client.get("/api/me", headers=h).json()["id"]
    real_flush = Session.flush
    fired = []

    def flush_after_a_rival_wins(self, *a, **k):
        if not fired:
            fired.append(1)
            with SessionLocal() as rival:  # the other request gets there first
                rival.add(Watchlist(user_id=uid, name="My Watchlist", position=0))
                rival.commit()
        return real_flush(self, *a, **k)

    monkeypatch.setattr(Session, "flush", flush_after_a_rival_wins)
    r = client.get("/api/watchlists", headers=h)
    assert r.status_code == 200
    assert [w["name"] for w in r.json()["watchlists"]] == ["My Watchlist"]
    monkeypatch.setattr(Session, "flush", real_flush)
    assert len(client.get("/api/watchlists", headers=h).json()["watchlists"]) == 1  # no duplicate was created


def test_parallel_first_requests_all_succeed():
    from concurrent.futures import ThreadPoolExecutor
    h = new_user()
    calls = [lambda: client.get("/api/watchlists", headers=h), lambda: client.post("/api/alerts/check", headers=h)] * 3
    with ThreadPoolExecutor(6) as pool:
        codes = [f.result().status_code for f in [pool.submit(c) for c in calls]]
    assert codes == [200] * 6


def test_history_and_check_carry_timestamps():
    from datetime import datetime, timezone
    h = new_user(); wid = setup_list(h)
    add(h, wid, "TGT", "price_above", 105)
    out = client.post("/api/alerts/check", headers=h).json()
    since = out["firing"][0]["since"]
    ev = client.get("/api/alerts/history", headers=h).json()["events"][0]
    assert since.endswith("Z") and ev["at"].endswith("Z")
    assert abs((datetime.fromisoformat(since[:-1]).replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).total_seconds()) < 120
    again = client.post("/api/alerts/check", headers=h).json()["firing"][0]["since"]
    assert again == since  # the second check doesn't move "first seen"



def test_list_names_are_unique_ignoring_capitals_but_a_list_can_change_its_own_case():
    h = new_user()
    first = client.get("/api/watchlists", headers=h).json()["watchlists"][0]
    banks = client.post("/api/watchlists", headers=h, json={"name": "Banks"})
    assert banks.status_code == 201
    assert client.post("/api/watchlists", headers=h, json={"name": "banks"}).status_code == 409
    assert client.post("/api/watchlists", headers=h, json={"name": "  BANKS "}).status_code == 409
    # renaming onto another list's name, in any case, is refused
    assert client.patch(f"/api/watchlists/{first['id']}", headers=h, json={"name": "bAnKs"}).status_code == 409
    # a list may change its own capitalization
    r = client.patch(f"/api/watchlists/{banks.json()['id']}", headers=h, json={"name": "BANKS"})
    assert r.status_code == 200 and r.json()["name"] == "BANKS"

@pytest.mark.parametrize("endpoint", ["named", "legacy"])
@pytest.mark.parametrize(
    "version_payload",
    [
        {},
        {"version": None},
        {"version": 0},
        {"version": -1},
        {"version": "1"},
        {"version": True},
        {"version": 1.0},
        {"version": 1.5},
    ],
    ids=[
        "missing",
        "null",
        "zero",
        "negative",
        "string",
        "boolean",
        "whole-float",
        "fractional-float",
    ],
)
def test_invalid_watchlist_version_is_rejected(
    endpoint, version_payload
):
    h = new_user()
    wid = setup_list(h)

    before_response = client.get(
        "/api/watchlists", headers=h
    )
    assert before_response.status_code == 200

    before = before_response.json()["watchlists"][0]

    if endpoint == "named":
        url = f"/api/watchlists/{wid}/tickers"
    else:
        url = "/api/watchlist"

    response = client.put(
        url,
        headers=h,
        json={
            "tickers": ["NVDA"],
            **version_payload
        }
    )

    assert response.status_code == 422, response.text

    # Verify the validation error relates to version.
    assert any(
        error["loc"] == ["body", "version"]
        for error in response.json()["detail"]
    )

    # Verify the rejected request changed nothing.
    after_response = client.get(
        "/api/watchlists", headers=h
    )
    assert after_response.status_code == 200

    after = after_response.json()["watchlists"][0]

    assert after["id"] == before["id"]
    assert after["tickers"] == before["tickers"]
    assert after["version"] == before["version"]
