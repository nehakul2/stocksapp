"use client";

import { useWatchlist } from "@/lib/watchlist";

export default function WatchlistConflict() {
  const {
  conflict,
  refreshConflict,
  applyConflict,
  isApplyingConflict,
} = useWatchlist();

  if (!conflict) return null;

  return (
    <section role="alert">
      <h3>Watchlist conflict detected</h3>

      <p>
        The watchlist "{conflict.watchlistName}" was
        modified in another session.
      </p>

      <p>Your unsaved changes have been preserved.</p>

      <p>
        Original tickers: {conflict.originalTickers.join(", ")}
      </p>

      <p>
        Your intended tickers: {conflict.intendedTickers.join(", ")}
      </p>
      <button
  type="button"
  onClick={() => void refreshConflict()}
  disabled={isApplyingConflict}
>
  Retrieve latest watchlist
</button>
{conflict.latestVersion !== undefined && (
  <div>
    <h4>Latest server watchlist</h4>

    <p>Server version: {conflict.latestVersion}</p>

    <p>
      Latest tickers: {conflict.latestTickers?.join(", ")}
    </p>

    <h4>Proposed merged watchlist</h4>

<p>
  {conflict.mergedTickers?.join(", ")}
</p>

<button
  type="button"
  onClick={() => void applyConflict()}
  disabled={
    isApplyingConflict ||
    conflict.mergedTickers === undefined
  }
>
  {isApplyingConflict
    ? "Saving merged watchlist..."
    : "Apply merged watchlist"}
</button>
  </div>
)}
    </section>

  );
}
