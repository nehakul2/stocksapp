"""The activity log: every watchlist change is recorded, with whether it came from the page or
from a chat proposal the person confirmed."""
from fastapi.testclient import TestClient

import api
from db import init_db

init_db()
client = TestClient(api.app)
_n = [0]
CHAT = {"X-Change-Source": "chat"}


def new_user():
    _n[0] += 1
    r = client.post("/api/auth/signup", json={"email": f"activity{_n[0]}@example.com", "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def events(h):
    return client.get("/api/activity", headers=h).json()["events"]


def summary(h):
    return [(e["action"], e["watchlist"], e["detail"], e["source"]) for e in events(h)]


def test_activity_needs_sign_in():
    assert client.get("/api/activity").status_code == 401


def test_new_user_has_no_activity():
    assert events(new_user()) == []


def test_page_changes_are_logged_newest_first():
    h = new_user()
    wl = client.post("/api/watchlists", headers=h, json={"name": "Autos"}).json()
    saved = client.put(f"/api/watchlists/{wl['id']}/tickers", headers=h, json={"tickers": ["TSLA", "F"], "version": wl["version"]}).json()
    client.put(f"/api/watchlists/{wl['id']}/tickers", headers=h, json={"tickers": ["TSLA", "GM"], "version": saved["version"]})
    client.patch(f"/api/watchlists/{wl['id']}", headers=h, json={"name": "Automobile"})
    client.delete(f"/api/watchlists/{wl['id']}", headers=h)

    assert summary(h) == [
        ("deleted", "Automobile", "", "page"),
        ("renamed", "Automobile", 'from "Autos"', "page"),
        ("removed", "Autos", "F", "page"),
        ("added", "Autos", "GM", "page"),
        ("added", "Autos", "TSLA, F", "page"),
        ("created", "Autos", "", "page"),
    ]


def test_confirmed_chat_changes_are_marked_as_chat():
    h = new_user()
    wl = client.post("/api/watchlists", headers={**h, **CHAT}, json={"name": "Automobile"}).json()
    client.put(f"/api/watchlists/{wl['id']}/tickers", headers={**h, **CHAT}, json={"tickers": ["RIVN"], "version": wl["version"]})

    assert summary(h) == [
        ("added", "Automobile", "RIVN", "chat"),
        ("created", "Automobile", "", "chat"),
    ]


def test_unknown_source_header_counts_as_page():
    h = new_user()
    client.post("/api/watchlists", headers={**h, "X-Change-Source": "robot"}, json={"name": "Banks"})
    assert events(h)[0]["source"] == "page"


def test_nothing_is_logged_when_a_change_fails_or_changes_nothing():
    h = new_user()
    wl = client.get("/api/watchlists", headers=h).json()["watchlists"][0]
    # Stale version: refused with 409, so nothing changed.
    assert client.put(f"/api/watchlists/{wl['id']}/tickers", headers=h, json={"tickers": ["TGT"], "version": wl["version"] + 5}).status_code == 409
    # Same name: not a rename.
    client.patch(f"/api/watchlists/{wl['id']}", headers=h, json={"name": wl["name"]})
    # Same tickers: nothing added or removed.
    client.put(f"/api/watchlists/{wl['id']}/tickers", headers=h, json={"tickers": [], "version": wl["version"]})
    assert events(h) == []


def test_users_only_see_their_own_activity():
    a, b = new_user(), new_user()
    client.post("/api/watchlists", headers=a, json={"name": "Mine"})
    assert events(b) == []


def test_original_single_list_endpoint_is_logged_too():
    h = new_user()
    v = client.get("/api/watchlist", headers=h).json()["version"]
    client.put("/api/watchlist", headers=h, json={"tickers": ["WMT"], "version": v})
    assert summary(h) == [("added", "My Watchlist", "WMT", "page")]


def test_limit_and_timestamps():
    h = new_user()
    for name in ("A1", "A2", "A3"):
        client.post("/api/watchlists", headers=h, json={"name": name})
    rows = client.get("/api/activity?limit=2", headers=h).json()["events"]
    assert [r["watchlist"] for r in rows] == ["A3", "A2"]
    assert all(r["at"].endswith("Z") or "+" in r["at"] for r in rows)
