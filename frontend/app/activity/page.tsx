"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ActivityEvent, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtWhen } from "@/lib/format";

function describe(e: ActivityEvent): string {
  switch (e.action) {
    case "created": return "Created the watchlist";
    case "renamed": return `Renamed ${e.detail}`;
    case "deleted": return "Deleted the watchlist";
    case "added": return `Added ${e.detail}`;
    case "removed": return `Removed ${e.detail}`;
    default: return e.detail;
  }
}

export default function ActivityPage() {
  const { token, ready } = useAuth();
  const [events, setEvents] = useState<ActivityEvent[] | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (!token) return;
    api.activity(token)
      .then((r) => setEvents(r.events))
      .catch((e) => { setErr(e instanceof Error ? e.message : "Couldn't load your activity."); setEvents([]); });
  }, [token]);

  if (!ready) return null;
  if (!token) {
    return (
      <>
        <h1 className="hero" style={{ maxWidth: "none" }}>Activity</h1>
        <p className="empty"><Link href="/login">Sign in</Link> to see the changes made to your watchlists.</p>
      </>
    );
  }

  return (
    <>
      <Link href="/" className="crumb">&larr; Watchlist</Link>
      <h1 className="hero" style={{ maxWidth: "none" }}>Activity</h1>
      <p className="sub">Every change to your watchlists, newest first. Changes you confirmed from the chat are marked Chat.</p>

      <section className="section" aria-label="Watchlist changes">
        {err && <p className="msg err" role="alert">{err}</p>}
        {events === null ? <p className="skel">Loading your activity&hellip;</p>
          : events.length === 0 ? <p className="empty">No changes yet. Creating, renaming or deleting a watchlist, and adding or removing stocks, will be listed here.</p>
          : (
            <div className="scroll">
              <table className="ledger" style={{ minWidth: 520 }}>
                <thead><tr><th className="l">When</th><th className="l">Change</th><th className="l">Watchlist</th><th className="l">From</th></tr></thead>
                <tbody>
                  {events.map((e) => (
                    <tr key={e.id}>
                      <td className="l">{fmtWhen(e.at)}</td>
                      <td className="l" style={{ whiteSpace: "normal" }}>{describe(e)}</td>
                      <td className="l">{e.watchlist}</td>
                      <td className="l muted">{e.source === "chat" ? "Chat" : "Page"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </section>
    </>
  );
}
