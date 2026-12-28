"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, ChatAction, WatchlistDto } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const KEY = "watchlist.v1";
const ACTIVE_KEY = "watchlist.active";
const DEFAULT = ["^GSPC", "^DJI", "^IXIC"];

const readLocal = (): string[] | null => {
  try { const raw = localStorage.getItem(KEY); return raw ? JSON.parse(raw) : null; } catch { return null; }
};
const writeLocal = (t: string[]) => { try { localStorage.setItem(KEY, JSON.stringify(t)); } catch { /* ignore */ } };
const readActive = (): number | null => {
  try { const v = localStorage.getItem(ACTIVE_KEY); return v ? Number(v) : null; } catch { return null; }
};
const writeActive = (id: number) => { try { localStorage.setItem(ACTIVE_KEY, String(id)); } catch { /* ignore */ } };

type WatchlistConflict = {
  watchlistId: number;
  watchlistName: string;
  baseVersion: number;
  originalTickers: string[];
  intendedTickers: string[];

  latestVersion?: number;
  latestTickers?: string[];
  mergedTickers?: string[];
};

function mergeWatchlistTickers(
  original: string[],
  intended: string[],
  latest: string[]
): string[] {
  const added = intended.filter(
    t => !original.includes(t)
  );

  const removed = original.filter(
    t => !intended.includes(t)
  );

  const merged = latest.filter(
    t => !removed.includes(t)
  );

  return [...new Set([...merged, ...added])];
}

type WatchlistState = {
  tickers: string[];            // tickers of the active watchlist
  lists: WatchlistDto[];        // all watchlists (one, unnamed, when signed out)
  activeId: number | null;
  signedIn: boolean;
  ready: boolean;
  conflict: WatchlistConflict | null;
  refreshConflict: () => Promise<void>;
  applyConflict: () => Promise<void>;
  isApplyingConflict: boolean;
  add: (t: string) => void;
  remove: (t: string) => void;
  setActive: (id: number) => void;
  // These return an error message to show, or null on success.
  createList: (name: string) => Promise<string | null>;
  renameList: (id: number, name: string) => Promise<string | null>;
  deleteList: (id: number) => Promise<string | null>;
  // Carries out one change that the chat proposed and the person confirmed.
  runAction: (a: ChatAction) => Promise<string | null>;
};

const Ctx = createContext<WatchlistState | null>(null);

// Signed in: watchlists live in your account (any device), and you can keep several.
// Signed out: one list stays in this browser. A new account starts with the default
// list; nothing is copied over from the browser, so shared computers don't leak lists.
export function WatchlistProvider({ children }: { children: React.ReactNode }) {
  const { token, ready: authReady } = useAuth();
  const [lists, setLists] = useState<WatchlistDto[]>([
  { id: 0, name: "Watchlist", tickers: DEFAULT, version: 0 }
]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [ready, setReady] = useState(false);
  const [conflict, setConflict] =
  useState<WatchlistConflict | null>(null);
  const applyingConflictRef = useRef(false);
  const [isApplyingConflict, setIsApplyingConflict] =
  useState(false);
  const tokenRef = useRef<string | null>(null);
  tokenRef.current = token;

  useEffect(() => {
    if (!authReady) return;
    let cancelled = false;
    (async () => {
      if (!token) {
        if (!cancelled) { setLists([{ id: 0, name: "Watchlist", tickers: readLocal() ?? DEFAULT, version: 0 }]); setActiveId(0); setReady(true); }
        return;
      }
      try {
        let { watchlists } = await api.watchlists(token);
        if (cancelled) return;
        if (watchlists.length === 1 && watchlists[0].tickers.length === 0) {
          // brand-new account: start with the default list
          const saved = await api.saveTickers(
        token,
        watchlists[0].id,
        DEFAULT,
        watchlists[0].version
);

watchlists = [{
  ...watchlists[0],
  tickers: saved.tickers,
  version: saved.version
}];
        }
        const saved = readActive();
        setLists(watchlists);
        setActiveId(watchlists.some((w) => w.id === saved) ? saved : watchlists[0].id);
      } catch {
        if (!cancelled) { setLists([{ id: 0, name: "Watchlist", tickers: readLocal() ?? DEFAULT, version: 0 }]); setActiveId(0); }
      }
      if (!cancelled) setReady(true);
    })();
    return () => { cancelled = true; };
  }, [token, authReady]);

  const active = lists.find((w) => w.id === activeId) ?? lists[0];
  const tickers = active.tickers;

 const saveTickers = useCallback(async (next: string[]) => {
  const id = active.id;
  const t = tokenRef.current;

  if (t && id !== 0) {
    try {
      const saved = await api.saveTickers(
        t,
        id,
        next,
        active.version
      );

      if (tokenRef.current !== t) return;

      setLists((ls) => ls.map((w) =>
        w.id === id && w.version <= saved.version
          ? {
              ...w,
              tickers: saved.tickers,
              version: saved.version
            }
          : w
      ));
    }  catch (e) {
  if (tokenRef.current !== t) return;

  if ((e as { status?: number })?.status === 409) {
    setConflict({
      watchlistId: id,
      watchlistName: active.name,
      baseVersion: active.version,
      originalTickers: [...active.tickers],
      intendedTickers: [...next]
    });
  } else {
    console.error("Watchlist save failed:", e);
  }
}
  } else {
    setLists((ls) => ls.map((w) =>
      w.id === id ? { ...w, tickers: next } : w
    ));

    writeLocal(next);
  }
},  [active.id, active.version, active.name, active.tickers]);

  const add = useCallback((t: string) => saveTickers(tickers.includes(t) ? tickers : [...tickers, t]), [tickers, saveTickers]);
  const remove = useCallback((t: string) => saveTickers(tickers.filter((x) => x !== t)), [tickers, saveTickers]);

  const setActive = useCallback((id: number) => { setActiveId(id); writeActive(id); }, []);

  const createList = useCallback(async (name: string) => {
    const t = tokenRef.current;
    if (!t) return "Sign in to keep more than one watchlist.";
    try {
      const wl = await api.createWatchlist(t, name);
      setLists((ls) => [...ls, wl]);
      setActive(wl.id);
      return null;
    } catch (e) { return e instanceof Error ? e.message : "Something went wrong."; }
  }, [setActive]);

  const renameList = useCallback(async (id: number, name: string) => {
    const t = tokenRef.current;
    if (!t) return "Sign in to rename watchlists.";
    try {
      const wl = await api.renameWatchlist(t, id, name);
      setLists((ls) => ls.map((w) => (w.id === id ? { ...w, name: wl.name } : w)));
      return null;
    } catch (e) { return e instanceof Error ? e.message : "Something went wrong."; }
  }, []);

  const deleteList = useCallback(async (id: number) => {
    const t = tokenRef.current;
    if (!t) return "Sign in to manage watchlists.";
    try {
      const r = await api.deleteWatchlist(t, id);
      setLists(r.watchlists);
      if (activeId === id) setActive(r.watchlists[0].id);
      return null;
    } catch (e) { return e instanceof Error ? e.message : "Something went wrong."; }
  }, [activeId, setActive]);

  const listsRef = useRef(lists);
  listsRef.current = lists;

  const runAction = useCallback(async (a: ChatAction) => {
    const t = tokenRef.current;
    if (!t) return "Sign in first.";
    try {
      if (a.type === "create_list") {
        const wl = await api.createWatchlist(t, a.name ?? "", "chat");

let updatedWatchlist = wl;

if (a.tickers?.length) {
  const saved = await api.saveTickers(
    t,
    wl.id,
    a.tickers,
    wl.version,
    "chat"
  );

  updatedWatchlist = {
    ...wl,
    tickers: saved.tickers,
    version: saved.version
  };
}

setLists((ls) => [...ls, updatedWatchlist]);
return null;
      }
      const target = listsRef.current.find((l) => l.id === a.list_id);
      if (!target) return "That watchlist no longer exists.";
      if (a.type === "rename_list") {
        const wl = await api.renameWatchlist(t, target.id, a.new_name ?? "", "chat");
        setLists((ls) => ls.map((w) => (w.id === target.id ? { ...w, name: wl.name } : w)));
        return null;
      }
      const wanted = a.tickers ?? [];
      const next = a.type === "add_to_list"
        ? [...target.tickers, ...wanted.filter((x) => !target.tickers.includes(x))]
        : target.tickers.filter((x) => !wanted.includes(x));
     try {
  const saved = await api.saveTickers(
    t,
    target.id,
    next,
    target.version,
    "chat"
  );

  if (tokenRef.current !== t) {
    return "Your session has changed.";
  }

  setLists((ls) =>
    ls.map((w) =>
      w.id === target.id && w.version <= saved.version
        ? {
            ...w,
            tickers: saved.tickers,
            version: saved.version,
          }
        : w
    )
  );

  return null;
} catch (e) {
  if (tokenRef.current !== t) {
    return "Your session has changed.";
  }

  if ((e as { status?: number })?.status === 409) {
    setConflict({
      watchlistId: target.id,
      watchlistName: target.name,
      baseVersion: target.version,
      originalTickers: [...target.tickers],
      intendedTickers: [...next],
    });

    return "Watchlist changed in another session. Your requested changes are preserved. Use the conflict resolution panel.";
  }

  throw e;
}
    } catch (e) { return e instanceof Error ? e.message : "Something went wrong."; }
  }, []);
const refreshConflict = useCallback(async () => {
  const t = tokenRef.current;
  if (!t || !conflict) return;

  try {
    const { watchlists } = await api.watchlists(t);

    if (tokenRef.current !== t) return;

    const latest = watchlists.find(
      w => w.id === conflict.watchlistId
    );

    if (!latest) {
      throw new Error("Watchlist no longer exists.");
    }

    const merged = mergeWatchlistTickers(
      conflict.originalTickers,
      conflict.intendedTickers,
      latest.tickers
    );

    setConflict(current =>
      current === conflict
        ? {
            ...current,
            latestVersion: latest.version,
            latestTickers: [...latest.tickers],
            mergedTickers: merged,
          }
        : current
    );
  } catch (e) {
    console.error("Conflict refresh failed:", e);
  }
}, [conflict]);

const applyConflict = useCallback(async () => {
  const t = tokenRef.current;

  if (
    !t ||
    !conflict ||
    conflict.latestVersion === undefined ||
    conflict.mergedTickers === undefined
  ) {
    return;
  }

  if (applyingConflictRef.current) return;

  applyingConflictRef.current = true;
  setIsApplyingConflict(true);

  try {
    const saved = await api.saveTickers(
      t,
      conflict.watchlistId,
      conflict.mergedTickers,
      conflict.latestVersion
    );

    if (tokenRef.current !== t) return;

    setLists(ls =>
      ls.map(w =>
        w.id === conflict.watchlistId &&
        w.version <= saved.version
          ? {
              ...w,
              tickers: saved.tickers,
              version: saved.version,
            }
          : w
      )
    );

    setConflict(current =>
      current === conflict ? null : current
    );

  } catch (e) {
  if (tokenRef.current !== t) return;

  if ((e as { status?: number })?.status === 409) {
    setConflict(current =>
      current === conflict
        ? {
            ...current,
            latestVersion: undefined,
            latestTickers: undefined,
            mergedTickers: undefined,
          }
        : current
    );

    return;
  }

  console.error("Conflict resolution failed:", e);


 } finally {
  applyingConflictRef.current = false;
  setIsApplyingConflict(false);
}
}, [conflict]);

const value = useMemo<WatchlistState>(() => ({
  tickers,
  lists,
  activeId: active.id,
  signedIn: !!token && active.id !== 0,
  ready,
  conflict,
  refreshConflict,
  applyConflict,
  isApplyingConflict,
  add,
  remove,
  setActive,
  createList,
  renameList,
  deleteList,
  runAction,
}), [
  tickers,
  lists,
  active.id,
  token,
  ready,
  conflict,
  refreshConflict,
  applyConflict,
  isApplyingConflict,
  add,
  remove,
  setActive,
  createList,
  renameList,
  deleteList,
  runAction,
]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useWatchlist(): WatchlistState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useWatchlist must be used inside WatchlistProvider");
  return v;
}
