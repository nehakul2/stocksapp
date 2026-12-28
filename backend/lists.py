"""Named watchlists, per-watchlist alerts, alert history, and CSV export."""
import csv
import io
from datetime import date, timezone

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import auth
import core
from db import ActivityLog, Alert, AlertEmail, AlertEvent, AlertPause, User, Watchlist, WatchlistItem, WatchlistTicker, get_db

router = APIRouter()

MAX_TICKERS = 30
MAX_WATCHLISTS = 10
MAX_ALERTS_PER_TICKER = 10
DEFAULT_NAME = "My Watchlist"


# ------------------------------------------------------------------ helpers
def ensure_watchlists(db: Session, user: User) -> list:
    """Returns the user's watchlists in order. A user who has none yet (everyone, the
    first time after this feature shipped) gets one named 'My Watchlist', filled from
    the single list they had before, so nothing they saved is lost."""
    rows = list(db.scalars(select(Watchlist).where(Watchlist.user_id == user.id).order_by(Watchlist.position, Watchlist.id)))
    if rows:
        return rows
    wl = Watchlist(user_id=user.id, name=DEFAULT_NAME, position=0)
    try:
        db.add(wl)
        db.flush()
        legacy = db.scalars(select(WatchlistItem).where(WatchlistItem.user_id == user.id).order_by(WatchlistItem.position))
        for i, item in enumerate(legacy):
            db.add(WatchlistTicker(watchlist_id=wl.id, ticker=item.ticker, position=i))
        db.commit()
    except IntegrityError:
        # Two requests (for example the watchlist and the alert check, which the page sends
        # together on first load) raced to create it. Use the one that won.
        db.rollback()
        return list(db.scalars(select(Watchlist).where(Watchlist.user_id == user.id).order_by(Watchlist.position, Watchlist.id)))
    return [wl]


def get_owned(db: Session, user: User, watchlist_id: int) -> Watchlist:
    ensure_watchlists(db, user)
    wl = db.get(Watchlist, watchlist_id)
    if wl is None or wl.user_id != user.id:
        raise HTTPException(404, "Watchlist not found.")
    return wl


def tickers_of(db: Session, watchlist_id: int) -> list:
    rows = db.scalars(select(WatchlistTicker).where(WatchlistTicker.watchlist_id == watchlist_id).order_by(WatchlistTicker.position))
    return [r.ticker for r in rows]


def alert_json(a: Alert, paused: bool = False) -> dict:
    return {"id": a.id, "watchlist_id": a.watchlist_id, "ticker": a.ticker, "type": a.type,
            "value": a.value, "label": core.alert_label(a.type, a.value), "paused": paused}


def drop_alert_extras(db: Session, alert_ids: list) -> None:
    """Removes the pause and 'already emailed' marks of alerts about to be deleted. Postgres
    does this by itself (cascade); SQLite doesn't enforce it and would reuse the ids."""
    if alert_ids:
        db.query(AlertPause).filter(AlertPause.alert_id.in_(alert_ids)).delete(synchronize_session=False)
        db.query(AlertEmail).filter(AlertEmail.alert_id.in_(alert_ids)).delete(synchronize_session=False)


def paused_ids(db: Session, alert_ids: list) -> set:
    if not alert_ids:
        return set()
    return set(db.scalars(select(AlertPause.alert_id).where(AlertPause.alert_id.in_(alert_ids))))


def clean_name(raw: str) -> str:
    name = " ".join((raw or "").split())
    if not name:
        raise HTTPException(400, "Give the watchlist a name.")
    if len(name) > 40:
        raise HTTPException(400, "Watchlist names can be at most 40 characters.")
    return name


def name_taken(lists_: list, name: str, skip_id=None) -> bool:
    """True if another of the person's lists already has this name, ignoring capitals."""
    want = name.casefold()
    return any(w.name.casefold() == want for w in lists_ if w.id != skip_id)


def watchlist_json(db: Session, wl: Watchlist) -> dict:
    return {
        "id": wl.id,
        "name": wl.name,
        "tickers": tickers_of(db, wl.id),
        "version": wl.version
    }

def set_tickers(
    db: Session,
    wl: Watchlist,
    raw: list,
    expected_version: int
) -> dict:
    tickers = list(dict.fromkeys(core.normalize_ticker(t) for t in raw if t.strip()))
    if len(tickers) > MAX_TICKERS:
        raise HTTPException(400, f"A watchlist can hold at most {MAX_TICKERS} tickers.")

    stmt = (
        update(Watchlist)
        .where(
            Watchlist.id == wl.id,
            Watchlist.user_id == wl.user_id,
            Watchlist.version == expected_version
        )
        .values(version=Watchlist.version + 1)
        .returning(Watchlist.version)
    )

    new_version = db.execute(stmt).scalar_one_or_none()

    if new_version is None:
        db.rollback()
        raise HTTPException(
            409,
            "Watchlist has been modified. Please refresh and retry."
        )

    db.query(WatchlistTicker).filter(WatchlistTicker.watchlist_id == wl.id).delete()
    for i, t in enumerate(tickers):
        db.add(WatchlistTicker(watchlist_id=wl.id, ticker=t, position=i))

    # Alerts on tickers that were removed no longer mean anything.
    gone = list(db.scalars(select(Alert.id).where(Alert.watchlist_id == wl.id, Alert.ticker.notin_(tickers or [""]))))
    drop_alert_extras(db, gone)
    db.query(Alert).filter(Alert.watchlist_id == wl.id, Alert.ticker.notin_(tickers or [""])).delete(synchronize_session=False)
    db.commit()

    return {
        "tickers": tickers,
        "version": new_version
    }



# ------------------------------------------------------------------ activity log
def change_source(x_change_source: Optional[str] = Header(default=None)) -> str:
    """Where a watchlist change came from. The website sends X-Change-Source: chat when the
    person confirms a change the chat proposed; everything else counts as the page."""
    return "chat" if (x_change_source or "").strip().lower() == "chat" else "page"


def log_activity(db: Session, user: User, source: str, action: str, watchlist: str, detail: str = "") -> None:
    db.add(ActivityLog(user_id=user.id, source=source, action=action, watchlist=watchlist[:60], detail=detail[:400]))
    db.commit()


def log_ticker_changes(db: Session, user: User, source: str, watchlist: str, before: list, after: list) -> None:
    added = [t for t in after if t not in before]
    removed = [t for t in before if t not in after]
    if added:
        log_activity(db, user, source, "added", watchlist, ", ".join(added))
    if removed:
        log_activity(db, user, source, "removed", watchlist, ", ".join(removed))


@router.get("/api/activity")
def activity(limit: int = Query(50, ge=1, le=200), user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(ActivityLog).where(ActivityLog.user_id == user.id).order_by(ActivityLog.id.desc()).limit(limit)
    ).all()
    return {"events": [
        {"id": r.id, "at": iso_utc(r.at), "source": r.source, "action": r.action, "watchlist": r.watchlist, "detail": r.detail}
        for r in rows
    ]}


# ------------------------------------------------------------------ watchlists
class NameBody(BaseModel):
    name: str


class TickersBody(BaseModel):
    tickers: list[str]
    version: int = Field(..., ge=1, strict=True)


@router.get("/api/watchlists")
def list_watchlists(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    return {"watchlists": [watchlist_json(db, wl) for wl in ensure_watchlists(db, user)]}


@router.post("/api/watchlists", status_code=201)
def create_watchlist(body: NameBody, user: User = Depends(auth.current_user), db: Session = Depends(get_db),
                     source: str = Depends(change_source)):
    existing = ensure_watchlists(db, user)
    if len(existing) >= MAX_WATCHLISTS:
        raise HTTPException(400, f"You can have at most {MAX_WATCHLISTS} watchlists.")
    name = clean_name(body.name)
    if name_taken(existing, name):
        raise HTTPException(409, "You already have a watchlist with that name.")
    wl = Watchlist(user_id=user.id, name=name, position=len(existing))
    db.add(wl)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You already have a watchlist with that name.")
    log_activity(db, user, source, "created", wl.name)
    return watchlist_json(db, wl)


@router.patch("/api/watchlists/{watchlist_id}")
def rename_watchlist(watchlist_id: int, body: NameBody, user: User = Depends(auth.current_user), db: Session = Depends(get_db),
                     source: str = Depends(change_source)):
    wl = get_owned(db, user, watchlist_id)
    old_name = wl.name
    name = clean_name(body.name)
    if name_taken(ensure_watchlists(db, user), name, skip_id=wl.id):
        raise HTTPException(409, "You already have a watchlist with that name.")
    wl.name = name
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You already have a watchlist with that name.")
    if name != old_name:
        log_activity(db, user, source, "renamed", name, f'from "{old_name}"')
    return watchlist_json(db, wl)


@router.delete("/api/watchlists/{watchlist_id}")
def delete_watchlist(watchlist_id: int, user: User = Depends(auth.current_user), db: Session = Depends(get_db),
                     source: str = Depends(change_source)):
    wl = get_owned(db, user, watchlist_id)
    name = wl.name
    if len(ensure_watchlists(db, user)) <= 1:
        raise HTTPException(400, "You need at least one watchlist.")
    db.query(WatchlistTicker).filter(WatchlistTicker.watchlist_id == wl.id).delete()
    drop_alert_extras(db, list(db.scalars(select(Alert.id).where(Alert.watchlist_id == wl.id))))
    db.query(Alert).filter(Alert.watchlist_id == wl.id).delete()
    db.delete(wl)
    db.commit()
    log_activity(db, user, source, "deleted", name)
    return {"watchlists": [watchlist_json(db, w) for w in ensure_watchlists(db, user)]}


@router.put("/api/watchlists/{watchlist_id}/tickers")
def put_tickers(
    watchlist_id: int,
    body: TickersBody,
    user: User = Depends(auth.current_user),
    db: Session = Depends(get_db),
    source: str = Depends(change_source),
):
    wl = get_owned(db, user, watchlist_id)
    before = tickers_of(db, wl.id)
    name = wl.name
    result = set_tickers(
        db,
        wl,
        body.tickers,
        body.version
    )
    log_ticker_changes(db, user, source, name, before, result["tickers"])
    return result


# The original single-list endpoints keep working: they read and write the first watchlist.
@router.get("/api/watchlist")
def legacy_get(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    wl = ensure_watchlists(db, user)[0]

    return {
        "tickers": tickers_of(db, wl.id),
        "version": wl.version
    }

@router.put("/api/watchlist")
def legacy_put(
    body: TickersBody,
    user: User = Depends(auth.current_user),
    db: Session = Depends(get_db),
    source: str = Depends(change_source),
):
    wl = ensure_watchlists(db, user)[0]
    before = tickers_of(db, wl.id)
    name = wl.name
    result = set_tickers(
        db,
        wl,
        body.tickers,
        body.version
    )
    log_ticker_changes(db, user, source, name, before, result["tickers"])
    return result

# ------------------------------------------------------------------ alerts
class AlertBody(BaseModel):
    ticker: str
    type: str
    value: float


@router.get("/api/watchlists/{watchlist_id}/alerts")
def list_alerts(watchlist_id: int, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    wl = get_owned(db, user, watchlist_id)
    rows = list(db.scalars(select(Alert).where(Alert.watchlist_id == wl.id).order_by(Alert.id)))
    off = paused_ids(db, [a.id for a in rows])
    return {"alerts": [alert_json(a, a.id in off) for a in rows]}


@router.post("/api/watchlists/{watchlist_id}/alerts", status_code=201)
def add_alert(watchlist_id: int, body: AlertBody, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    wl = get_owned(db, user, watchlist_id)
    ticker = core.normalize_ticker(body.ticker)
    if body.type not in core.ALERT_TYPES:
        raise HTTPException(400, f"Alert type must be one of {list(core.ALERT_TYPES)}.")
    if ticker not in tickers_of(db, wl.id):
        raise HTTPException(400, f"Add {ticker} to the '{wl.name}' watchlist first.")
    if body.type.startswith("price_"):
        if not body.value > 0:
            raise HTTPException(400, "The price level must be above zero.")
    elif body.value not in core.SMA_WINDOWS:
        raise HTTPException(400, f"The average must be one of {core.SMA_WINDOWS} days.")
    count = db.query(Alert).filter(Alert.watchlist_id == wl.id, Alert.ticker == ticker).count()
    if count >= MAX_ALERTS_PER_TICKER:
        raise HTTPException(400, f"At most {MAX_ALERTS_PER_TICKER} alerts per stock.")
    alert = Alert(watchlist_id=wl.id, ticker=ticker, type=body.type, value=float(body.value))
    db.add(alert)
    db.commit()
    return alert_json(alert)


@router.delete("/api/alerts/history")
def clear_history(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    db.query(AlertEvent).filter(AlertEvent.user_id == user.id).delete()
    db.commit()
    return {"ok": True}


@router.delete("/api/alerts/{alert_id}")
def delete_alert(alert_id: int, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "Alert not found.")
    get_owned(db, user, alert.watchlist_id)  # 404 if it belongs to someone else
    drop_alert_extras(db, [alert.id])
    db.delete(alert)
    db.commit()
    return {"ok": True}


class PauseBody(BaseModel):
    paused: bool


@router.patch("/api/alerts/{alert_id}")
def pause_alert(alert_id: int, body: PauseBody, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    """Switches one alert off (paused) or back on. A paused alert is never checked, never
    shows as firing and never emails."""
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "Alert not found.")
    get_owned(db, user, alert.watchlist_id)  # 404 if it belongs to someone else
    row = db.get(AlertPause, alert_id)
    if body.paused and row is None:
        db.add(AlertPause(alert_id=alert_id))
        # Forget the 'already emailed' mark, so turning it back on while it is still true emails again.
        mark = db.get(AlertEmail, alert_id)
        if mark:
            db.delete(mark)
    elif not body.paused and row is not None:
        db.delete(row)
    db.commit()
    return alert_json(alert, body.paused)


def evaluate_user_alerts(db: Session, user: User) -> dict:
    """Runs every alert the user has switched on against the latest prices. Does not write anything."""
    lists = ensure_watchlists(db, user)
    by_id = {wl.id: wl for wl in lists}
    alerts = list(db.scalars(select(Alert).where(Alert.watchlist_id.in_(list(by_id)))))
    off = paused_ids(db, [a.id for a in alerts])
    alerts = [a for a in alerts if a.id not in off]
    hist_cache: dict = {}
    firing, problems = [], []
    for a in alerts:
        if a.ticker not in hist_cache:
            try:
                hist_cache[a.ticker] = core.add_smas(core.fetch_history(a.ticker, core.ALERT_FETCH_PERIOD))
            except Exception:
                hist_cache[a.ticker] = None
        hist = hist_cache[a.ticker]
        if hist is None:
            problems.append(a.ticker)
            continue
        message = core.evaluate_alert(a.ticker, hist, a.type, a.value)
        if message:
            firing.append({"alert_id": a.id, "watchlist_id": a.watchlist_id, "watchlist": by_id[a.watchlist_id].name,
                           "ticker": a.ticker, "type": a.type, "message": message})
    return {"firing": firing, "unavailable": sorted(set(problems)), "checked": len(alerts),
            "alert_ids": [a.id for a in alerts], "unavailable_alert_ids": [a.id for a in alerts if hist_cache.get(a.ticker) is None]}


def iso_utc(dt) -> str:
    """A timestamp the website can show in the viewer's own time zone. Databases can hand back
    times without a zone; ours are always UTC, so say so."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def log_firings(db: Session, user: User, firing: list) -> dict:
    """Adds today's firings to the history, once per day per message. Returns when each one was
    first noticed today, as {(watchlist name, message): datetime}."""
    today = date.today().isoformat()
    for f in firing:
        db.add(AlertEvent(user_id=user.id, watchlist_name=f["watchlist"], ticker=f["ticker"], day=today, message=f["message"][:200]))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # already logged today
    rows = db.scalars(select(AlertEvent).where(AlertEvent.user_id == user.id, AlertEvent.day == today))
    return {(e.watchlist_name, e.message): e.created_at for e in rows}


@router.post("/api/alerts/check")
def check_alerts(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    """Checks every alert the user has, across all their watchlists, against the latest
    prices. New firings are added to the history once per day. Returns what is firing now."""
    result = evaluate_user_alerts(db, user)
    since = log_firings(db, user, result["firing"])
    for f in result["firing"]:
        t = since.get((f["watchlist"], f["message"][:200]))
        f["since"] = iso_utc(t) if t else None
    return {"firing": result["firing"], "unavailable": result["unavailable"], "checked": result["checked"]}


@router.get("/api/alerts/history")
def alert_history(limit: int = Query(50, ge=1, le=200), user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AlertEvent).where(AlertEvent.user_id == user.id).order_by(AlertEvent.id.desc()).limit(limit))
    return {"events": [{"id": e.id, "day": e.day, "at": iso_utc(e.created_at), "watchlist": e.watchlist_name,
                        "ticker": e.ticker, "message": e.message} for e in rows]}


# ------------------------------------------------------------------ CSV export
@router.get("/api/stocks/{ticker}/export.csv")
def export_history(ticker: str, start: str = Query(...), end: str = Query(...)):
    """Daily open/high/low/close for a date range, newest first, as a CSV download."""
    try:
        d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise HTTPException(400, "Dates must look like 2026-01-31.")
    if d0 > d1:
        raise HTTPException(400, "The start date must be on or before the end date.")
    ticker = core.normalize_ticker(ticker)
    try:
        hist = core.fetch_history(ticker, "6y")
    except Exception as e:
        raise HTTPException(404, str(e))
    part = hist.loc[start:end, ["Open", "High", "Low", "Close"]].round(2)
    if part.empty:
        raise HTTPException(404, "No trading days in that range.")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Date", "Open", "High", "Low", "Close"])
    for ts, r in part.iloc[::-1].iterrows():
        writer.writerow([ts.strftime("%Y-%m-%d"), r["Open"], r["High"], r["Low"], r["Close"]])
    safe = ticker.replace("^", "").replace("=", "")
    return Response(
        out.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{safe}_{start}_to_{end}.csv"',
                 "Access-Control-Expose-Headers": "Content-Disposition"},
    )
