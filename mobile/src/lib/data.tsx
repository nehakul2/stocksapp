import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { AlertCheck, api, ChatAction, WatchlistDto } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const EVERY_MS = 5 * 60 * 1000;
export type WatchlistConflict = {
  watchlistId: number;
  watchlistName: string;
  baseVersion: number;
  originalTickers: string[];
  intendedTickers: string[];
  latestVersion?: number;
  latestTickers?: string[];
  mergedTickers?: string[];
};

type DataState = {
  lists: WatchlistDto[];
  activeId: number | null;
  tickers: string[];
  conflict: WatchlistConflict | null;
  isApplyingConflict: boolean;
refreshConflict: () => Promise<void>;
applyConflict: () => Promise<void>;
discardConflict: () => Promise<void>;
  setActive: (id: number) => void;
  add: (ticker: string) => Promise<void>;
  remove: (ticker: string) => Promise<void>;
  reloadLists: () => Promise<void>;
  check: AlertCheck | null;
  refreshAlerts: () => Promise<void>;
  // These return an error message to show, or null on success.
  createList: (name: string) => Promise<string | null>;
  renameList: (id: number, name: string) => Promise<string | null>;
  deleteList: (id: number) => Promise<string | null>;
  // Carries out one change the chat proposed and the person confirmed.
  runAction: (a: ChatAction) => Promise<string | null>;
};

const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");
function mergeWatchlistTickers(
  original: string[],
  intended: string[],
  latest: string[]
): string[] {
  const additions = intended.filter(
    (ticker) => !original.includes(ticker)
  );

  const removals = original.filter(
    (ticker) => !intended.includes(ticker)
  );

  return [
    ...new Set([
      ...latest.filter(
        (ticker) => !removals.includes(ticker)
      ),
      ...additions
    ])
  ];
}

const Ctx = createContext<DataState | null>(null);

// Your watchlists and the alert check, shared by every screen. Alerts are re-checked when the
// app opens and every few minutes while it is open.
export function DataProvider({ children }: { children: React.ReactNode }) {
  const { token } = useAuth();
  const tokenRef = useRef(token);
  const [lists, setLists] = useState<WatchlistDto[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [check, setCheck] = useState<AlertCheck | null>(null);
  const [conflict, setConflict] =
  useState<WatchlistConflict | null>(null);
  const conflictRef = useRef<WatchlistConflict | null>(null);

  const captureConflict = useCallback(
  (next: WatchlistConflict) => {
    conflictRef.current = next;
    setConflict(next);
  },
  []
);

  const applyingConflictRef = useRef(false);
  const watchlistMutationRef = useRef(false);

const [isApplyingConflict, setIsApplyingConflict] =
  useState(false);
useEffect(() => {
  tokenRef.current = token;
  conflictRef.current = null;
  setConflict(null);
  setLists([]);
  setActiveId(null);
  setCheck(null);
}, [token]);

  const reloadLists = useCallback(async () => {
    if (!token) { setLists([]); setActiveId(null); return; }
    try {
      const r = await api.watchlists(token);

if (tokenRef.current !== token) return;

setLists(r.watchlists);
      setActiveId((cur) => (cur != null && r.watchlists.some((l) => l.id === cur) ? cur : r.watchlists[0]?.id ?? null));
    } catch { /* keep what we have */ }
  }, [token]);

  const refreshAlerts = useCallback(async () => {
  if (!token) {
    setCheck(null);
    return;
  }

  try {
    const result = await api.checkAlerts(token);

    if (tokenRef.current !== token) return;

    setCheck(result);
  } catch {
    /* keep the last result */
  }
}, [token]);

  useEffect(() => { reloadLists(); }, [reloadLists]);
  useEffect(() => {
    refreshAlerts();
    if (!token) return;
    const id = setInterval(refreshAlerts, EVERY_MS);
    return () => clearInterval(id);
  }, [token, refreshAlerts]);

  const tickers = useMemo(() => lists.find((l) => l.id === activeId)?.tickers ?? [], [lists, activeId]);

 const save = useCallback(async (next: string[]) => {
  if (!token || activeId == null) return;
 if (conflictRef.current) {
  throw new Error(
    "Resolve the pending watchlist conflict before making additional changes."
  );
}

  const target = lists.find((l) => l.id === activeId);

  if (!target) return;
if (watchlistMutationRef.current) {
  throw new Error(
    "Another watchlist update is in progress. Please wait."
  );
}

watchlistMutationRef.current = true;
  let saved: { tickers: string[]; version: number };

try {
  saved = await api.saveTickers(
    token,
    target.id,
    next,
   target.version
);

  if (tokenRef.current !== token) {
    throw new Error("Your session has changed.");
  }
} catch (e) {
  if (tokenRef.current !== token) {
    throw new Error("Your session has changed.");
  }

  if ((e as { status?: number })?.status === 409) {
    captureConflict({
      watchlistId: target.id,
      watchlistName: target.name,
      baseVersion: target.version,
      originalTickers: [...target.tickers],
      intendedTickers: [...next]
    });

    return "Watchlist changed in another session. Your requested changes have been preserved.";
  }

   throw e;
} finally {
  watchlistMutationRef.current = false;
}

  setLists((ls) =>
    ls.map((l) =>
      l.id === target.id && l.version <= saved.version
        ? {
            ...l,
            tickers: saved.tickers,
            version: saved.version
          }
        : l
    )
  );
}, [token, activeId, lists, conflict, captureConflict]);

const refreshConflict = useCallback(async () => {
  if (!token || !conflict) return;
 if (
  applyingConflictRef.current ||
  watchlistMutationRef.current
) {
  throw new Error(
    "Another watchlist operation is in progress. Please wait."
  );
}

if (conflictRef.current !== conflict) {
  throw new Error(
    "The conflict has changed. Please try again."
  );
}

const response = await api.watchlists(token);

if (
  applyingConflictRef.current ||
  watchlistMutationRef.current
) {
  return;
}
if (tokenRef.current !== token) {
  throw new Error("Your session has changed.");
}

const latest = response.watchlists.find(
    (l) => l.id === conflict.watchlistId
  );

  if (!latest) {
    throw new Error("The watchlist no longer exists.");
  }

  if (
    !Number.isSafeInteger(latest.version) ||
    latest.version < 1
  ) {
    throw new Error("Invalid server watchlist version.");
  }

  const mergedTickers = mergeWatchlistTickers(
    conflict.originalTickers,
    conflict.intendedTickers,
    latest.tickers
  );

 if (conflictRef.current === conflict) {
  captureConflict({
    ...conflict,
    latestVersion: latest.version,
    latestTickers: [...latest.tickers],
    mergedTickers
  });
}
}, [token, conflict, captureConflict]);

const applyConflict = useCallback(async () => {
  if (
    !token ||
    !conflict ||
    conflict.latestVersion === undefined ||
    !conflict.mergedTickers
  ) {
    return;
  }

  if (applyingConflictRef.current) return;

if (conflictRef.current !== conflict) {
  throw new Error(
    "The conflict has changed. Retrieve the latest version before retrying."
  );
}

if (watchlistMutationRef.current) {
  throw new Error(
    "Another watchlist update is in progress. Please wait."
  );
}

applyingConflictRef.current = true;
setIsApplyingConflict(true);

try {
  const saved = await api.saveTickers(
      token,
      conflict.watchlistId,
      conflict.mergedTickers,
      conflict.latestVersion
    );

    if (tokenRef.current !== token) {
  throw new Error("Your session has changed.");
}
    setLists((ls) =>
      ls.map((l) =>
        l.id === conflict.watchlistId &&
        l.version <= saved.version
          ? {
              ...l,
              tickers: saved.tickers,
              version: saved.version
            }
          : l
      )
    );

   if (conflictRef.current === conflict) {
  conflictRef.current = null;
  setConflict(null);
}
  } catch (e) {
    if ((e as { status?: number })?.status === 409) {

       if (conflictRef.current === conflict) {
  captureConflict({
    ...conflict,
    latestVersion: undefined,
    latestTickers: undefined,
    mergedTickers: undefined
  });
}

      throw new Error(
        "Watchlist changed again. Retrieve the latest version before retrying."
      );
    }

   if (conflictRef.current === conflict) {
    captureConflict({
      ...conflict,
      latestVersion: undefined,
      latestTickers: undefined,
      mergedTickers: undefined
    });
  }

  throw new Error(
    `Unable to confirm the update. Retrieve the latest version before retrying. ${msg(e)}`
  );
} finally {
  applyingConflictRef.current = false;
  setIsApplyingConflict(false);
}
}, [token, conflict, captureConflict]);
const discardConflict = useCallback(async () => {
  if (!token || !conflict) return;

  if (
    applyingConflictRef.current ||
    watchlistMutationRef.current
  ) {
    throw new Error(
      "Another watchlist update is in progress. Please wait."
    );
  }

  if (conflictRef.current !== conflict) {
    throw new Error("The conflict has changed. Please try again.");
  }

  watchlistMutationRef.current = true;

  try {
    const response = await api.watchlists(token);

    if (tokenRef.current !== token) {
      throw new Error("Your session has changed.");
    }

    if (conflictRef.current !== conflict) {
      throw new Error("The conflict has changed. Please try again.");
    }

    setLists(response.watchlists);

    setActiveId((cur) =>
      response.watchlists.some((l) => l.id === cur)
        ? cur
        : response.watchlists[0]?.id ?? null
    );

    conflictRef.current = null;
    setConflict(null);
  } finally {
    watchlistMutationRef.current = false;
  }
}, [token, conflict]);
  const value = useMemo<DataState>(() => ({
  lists, activeId, tickers, check, conflict,
  isApplyingConflict, refreshConflict, applyConflict,
discardConflict,
  reloadLists, refreshAlerts,
    setActive: setActiveId,captureConflict,
  createList: async (name) => {
  if (!token) return "Sign in first.";

  if (conflictRef.current) {
    return "Resolve the pending watchlist conflict first.";
  }

  if (watchlistMutationRef.current || applyingConflictRef.current) {
    return "Another watchlist update is in progress. Please wait.";
  }

  watchlistMutationRef.current = true;

  try {
    const wl = await api.createWatchlist(token, name);

    if (tokenRef.current !== token) {
      return "Your session has changed.";
    }

    setLists((ls) =>
      ls.some((l) => l.id === wl.id) ? ls : [...ls, wl]
    );

    setActiveId(wl.id);

    return null;
  } catch (e) {
    return msg(e);
  } finally {
    watchlistMutationRef.current = false;
  }
},
  renameList: async (id, name) => {
  if (!token) return "Sign in first.";

  if (conflictRef.current) {
    return "Resolve the pending watchlist conflict first.";
  }

  if (watchlistMutationRef.current || applyingConflictRef.current) {
    return "Another watchlist update is in progress. Please wait.";
  }

  watchlistMutationRef.current = true;

  try {
    const wl = await api.renameWatchlist(token, id, name);

    if (tokenRef.current !== token) {
      return "Your session has changed.";
    }

    setLists((ls) =>
      ls.map((l) =>
        l.id === id ? { ...l, name: wl.name } : l
      )
    );

    return null;
  } catch (e) {
    return msg(e);
  } finally {
    watchlistMutationRef.current = false;
  }
},
    runAction: async (a) => {
      if (!token) return "Sign in first.";
  if (watchlistMutationRef.current) {
  return "Another watchlist update is in progress. Please wait.";
}

watchlistMutationRef.current = true;
      try {
 if (a.type === "create_list") {
  const wl = await api.createWatchlist(token, a.name ?? "");

  if (tokenRef.current !== token) {
    return "Your session has changed.";
  }

  setLists((ls) =>
    ls.some((l) => l.id === wl.id) ? ls : [...ls, wl]
  );

  if (a.tickers?.length) {
    try {
      const saved = await api.saveTickers(
        token,
        wl.id,
        a.tickers,
        wl.version
      );

      if (tokenRef.current !== token) {
        return "Your session has changed.";
      }

      setLists((ls) =>
        ls.map((l) =>
          l.id === wl.id && l.version <= saved.version
            ? {
                ...l,
                tickers: saved.tickers,
                version: saved.version
              }
            : l
        )
      );
    } catch (e) {
  if (tokenRef.current !== token) {
    return "Your session has changed.";
  }

  if ((e as { status?: number })?.status === 409) {
    captureConflict({
      watchlistId: wl.id,
      watchlistName: wl.name,
      baseVersion: wl.version,
      originalTickers: [...wl.tickers],
      intendedTickers: [...a.tickers]
    });

    return `Watchlist "${wl.name}" was created but modified in another session. Your requested tickers have been preserved for conflict resolution.`;
  }

  return `Watchlist "${wl.name}" was created, but ticker population could not be confirmed. Refresh before adding the tickers again. ${msg(e)}`;
}
  }

  return null;
}
        const target = lists.find((l) => l.id === a.list_id);
        if (!target) return "That watchlist no longer exists.";
        if (a.type === "rename_list") {
          const wl = await api.renameWatchlist(token, target.id, a.new_name ?? "");
          if (tokenRef.current !== token) {
  return "Your session has changed.";
}
          setLists((ls) => ls.map((l) => (l.id === target.id ? { ...l, name: wl.name } : l)));
          return null;
        }
        const wanted = a.tickers ?? [];
        const next = a.type === "add_to_list"
          ? [...target.tickers, ...wanted.filter((x) => !target.tickers.includes(x))]
          : target.tickers.filter((x) => !wanted.includes(x));
    let saved: { tickers: string[]; version: number };

try {
  saved = await api.saveTickers(
    token,
    target.id,
    next,
    target.version
  );
} catch (e) {
  if (tokenRef.current !== token) {
    throw new Error("Your session has changed.");
  }

  if ((e as { status?: number })?.status === 409) {
    captureConflict({
      watchlistId: target.id,
      watchlistName: target.name,
      baseVersion: target.version,
      originalTickers: [...target.tickers],
      intendedTickers: [...next]
    });
  }

  throw e;
}

setLists((ls) =>
  ls.map((l) =>
    l.id === target.id && l.version <= saved.version
      ? {
          ...l,
          tickers: saved.tickers,
          version: saved.version
        }
      : l
  )
);
        if (a.type === "remove_from_list") refreshAlerts();
        return null;
        } catch (e) {
    return msg(e);
  } finally {
    watchlistMutationRef.current = false;
  }
},
deleteList: async (id) => {
  if (!token) return "Sign in first.";

  if (conflictRef.current) {
    return "Resolve the pending watchlist conflict before deleting a watchlist.";
  }

  if (watchlistMutationRef.current || applyingConflictRef.current) {
    return "Another watchlist update is in progress. Please wait.";
  }

  watchlistMutationRef.current = true;

  try {
    const r = await api.deleteWatchlist(token, id);

    if (tokenRef.current !== token) {
      return "Your session has changed.";
    }

    setLists(r.watchlists);

    setActiveId((cur) =>
      cur === id ? r.watchlists[0]?.id ?? null : cur
    );

    refreshAlerts();

    return null;
  } catch (e) {
    return msg(e);
  } finally {
    watchlistMutationRef.current = false;
  }
},
    add: async (t) => { const s = t.trim().toUpperCase(); if (s && !tickers.includes(s)) await save([...tickers, s]); },
    remove: async (t) => { await save(tickers.filter((x) => x !== t)); await refreshAlerts(); },
   }), [
  lists, activeId, tickers, check, conflict,
  isApplyingConflict, refreshConflict, applyConflict,
  reloadLists, refreshAlerts, save, token
]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useData(): DataState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useData must be used inside DataProvider");
  return v;
}
