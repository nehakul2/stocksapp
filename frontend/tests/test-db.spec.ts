import { test, expect } from "@playwright/test";
import {
  connectTestDb,
  cleanupTestAccount,
} from "./helpers/test-db";

test("PW-DB-01: Connect to isolated test database", async () => {
  const client = await connectTestDb();

  try {
    const result = await client.query(
      "SELECT current_database() AS database"
    );

    expect(result.rows[0].database).toBe(
      "stocksapp_browser_test"
    );
  } finally {
    await client.end();
  }
});

test("PW-DB-02: Reject unsafe cleanup email", async () => {
  await expect(
    cleanupTestAccount("regular-user@example.com")
  ).rejects.toThrow("Unsafe email: cleanup aborted");
});

test("PW-DB-03: Delete a synthetic test account", async ({
  request,
}) => {
  const email = `playwright-${crypto.randomUUID()}@example.com`;
  const password = `Test-${crypto.randomUUID()}!`;

  const response = await request.post(
    "http://127.0.0.1:8001/api/auth/signup",
    {
      data: { email, password },
    }
  );

  expect(response.status()).toBe(201);

  const client = await connectTestDb();

  try {
    const before = await client.query(
      "SELECT id FROM users WHERE email = $1",
      [email]
    );

   expect(before.rowCount).toBe(1);

const userId = before.rows[0].id;
// Create a synthetic watchlist.
const watchlist = await client.query(
  `INSERT INTO watchlists
   (user_id, name, version, position, created_at)
   VALUES ($1, $2, $3, $4, CURRENT_TIMESTAMP)
   RETURNING id`,
  [userId, "Cleanup Test Watchlist", 1, 0]
);

const watchlistId = watchlist.rows[0].id;

// Create a dependent ticker record.
await client.query(
  `INSERT INTO watchlist_tickers
   (watchlist_id, ticker, position)
   VALUES ($1, $2, $3)`,
  [watchlistId, "AAPL", 0]
);

// Create a synthetic AI usage record.
await client.query(
  `INSERT INTO ai_usage (user_id, day, count)
   VALUES ($1, $2, $3)`,
  [userId, "2026-12-04", 3]
);

// Verify the AI usage record exists.
const usageBefore = await client.query(
  "SELECT id FROM ai_usage WHERE user_id = $1",
  [userId]
);

expect(usageBefore.rowCount).toBe(1);

// Inject a failure during the cleanup transaction.
await expect(
  cleanupTestAccount(email, async () => {
    throw new Error("Simulated cleanup failure");
  })
).rejects.toThrow("Simulated cleanup failure");

// Verify that the user still exists.
const userAfterRollback = await client.query(
  "SELECT id FROM users WHERE id = $1",
  [userId]
);

expect(userAfterRollback.rowCount).toBe(1);

// Verify that the deleted AI usage record was restored.
const usageAfterRollback = await client.query(
  "SELECT id FROM ai_usage WHERE user_id = $1",
  [userId]
);

expect(usageAfterRollback.rowCount).toBe(1);

// Perform normal cleanup after verifying rollback.
await cleanupTestAccount(email);

// Verify that no orphaned AI usage records remain.
const usageAfter = await client.query(
  "SELECT id FROM ai_usage WHERE user_id = $1",
  [userId]
);

expect(usageAfter.rowCount).toBe(0);
// Verify that the watchlist was deleted.
const watchlistAfter = await client.query(
  "SELECT id FROM watchlists WHERE id = $1",
  [watchlistId]
);

expect(watchlistAfter.rowCount).toBe(0);

// Verify that dependent ticker records were deleted.
const tickersAfter = await client.query(
  "SELECT id FROM watchlist_tickers WHERE watchlist_id = $1",
  [watchlistId]
);

expect(tickersAfter.rowCount).toBe(0);

    const after = await client.query(
      "SELECT id FROM users WHERE email = $1",
      [email]
    );

    expect(after.rowCount).toBe(0);
    // Repeat cleanup to verify idempotency.
await cleanupTestAccount(email);

const afterRetry = await client.query(
  "SELECT id FROM users WHERE email = $1",
  [email]
);

expect(afterRetry.rowCount).toBe(0);
  } finally {
  try {
    await cleanupTestAccount(email);
  } finally {
    await client.end();
  }
}
});