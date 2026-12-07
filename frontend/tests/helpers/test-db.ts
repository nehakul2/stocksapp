import { Client } from "pg";

export async function connectTestDb(): Promise<Client> {
  const client = new Client({
    host: "127.0.0.1",
    port: 5433,
    database: "stocksapp_browser_test",
    user: "stocksapp_test",
    password: "local_test_password",
    connectionTimeoutMillis: 5000,
  });


  try {
    await client.connect();

    const result = await client.query(
      "SELECT current_database() AS database"
    );

    if (
      result.rows[0]?.database !== "stocksapp_browser_test"
    ) {
      throw new Error("Unsafe database: operation aborted");
    }

    return client;
  } catch (error) {
    await client.end().catch(() => {});
    throw error;
  }
}
export async function cleanupTestAccount(
  email: string,
  beforeUserDelete?: () => Promise<void>
): Promise<void> {
  const testEmailPattern =
    /^playwright-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}@example\.com$/;

  if (!testEmailPattern.test(email)) {
    throw new Error("Unsafe email: cleanup aborted");
  }

  const client = await connectTestDb();

  try {
    await client.query("BEGIN");

    await client.query(
      `DELETE FROM ai_usage
       WHERE user_id IN (
         SELECT id FROM users WHERE email = $1
       )`,
      [email]
    );

    // Allow controlled failure injection during testing.
if (beforeUserDelete) {
  await beforeUserDelete();
}

await client.query(
  "DELETE FROM users WHERE email = $1",
  [email]
);

    await client.query("COMMIT");
  } catch (error) {
    await client.query("ROLLBACK");
    throw error;
  } finally {
    await client.end();
  }
}