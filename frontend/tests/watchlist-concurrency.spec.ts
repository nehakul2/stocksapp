import {
  test,
  expect,
  type APIRequestContext,
  type Page,
  type BrowserContext,
} from "@playwright/test";
import { randomUUID } from "node:crypto";
import { cleanupTestAccount } from "./helpers/test-db";

const API = "http://127.0.0.1:8001";
const testAccounts = new Set<string>();
test.afterEach(async () => {
  for (const email of testAccounts) {
    await cleanupTestAccount(email);
    testAccounts.delete(email);
  }
});


async function createTestAccount(request: APIRequestContext) {
  const email = `playwright-${randomUUID()}@example.com`;
  testAccounts.add(email);
  const password = `Test-${randomUUID()}!`;

  const response = await request.post(`${API}/api/auth/signup`, {
    data: { email, password },
  });

  expect(response.ok()).toBeTruthy();

  const data = await response.json();

  expect(data.token).toBeTruthy();
  expect(data.user.email).toBe(email);

  return {
    email,
    token: data.token as string,
    headers: {
      Authorization: `Bearer ${data.token}`,
    },
  };
}

async function authenticateBrowser(
  browser: Page | BrowserContext,
  token: string
) {
  await browser.addInitScript((token) => {
    localStorage.setItem("auth.token", token);
  }, token);
}

async function getWatchlists(
  request: APIRequestContext,
  headers: Record<string, string>
) {
  const response = await request.get(
    `${API}/api/watchlists`,
    { headers }
  );

  expect(response.status()).toBe(200);

  const data = await response.json();

  return data.watchlists as {
    id: number;
    name: string;
    tickers: string[];
    version: number;
  }[];
}

async function mockChatAction(
  page: Page,
  watchlistId: number,
  actionType: "add_to_list" | "remove_from_list",
  ticker: string,
  answer: string,
  label: string
) {
  await page.route("**/api/chat", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        answer,
        actions: [
          {
            type: actionType,
            label,
            list_id: watchlistId,
            tickers: [ticker],
          },
        ],
        usage: {
          used: 1,
          limit: 20,
        },
      }),
    });
  });
}

function waitForWatchlistSave(
  page: Page,
  watchlistId: number
) {
  return page.waitForResponse(
    (res) =>
      res.url().includes(
        `/api/watchlists/${watchlistId}/tickers`
      ) &&
      res.request().method() === "PUT"
  );
}

test("PW-RC-01: Create isolated test account", async ({ request }) => {
  const { email, headers } = await createTestAccount(request);

  const me = await request.get(`${API}/api/me`, {
    headers,
  });

  expect(me.status()).toBe(200);
  expect((await me.json()).email).toBe(email);
});

test("PW-RC-02: Two authenticated browser sessions", async ({
  browser,
  request,
}) => {
  const { token } = await createTestAccount(request);

  const contextA = await browser.newContext();
  const contextB = await browser.newContext();

  try {
    for (const context of [contextA, contextB]) {
  await authenticateBrowser(context, token);
}

    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    await pageA.goto("http://localhost:3002");
    await pageB.goto("http://localhost:3002");

    for (const page of [pageA, pageB]) {
      await page.getByRole("button", {
        name: "Open chat",
        exact: true,
      }).click();

      await expect(
        page.getByRole("textbox", {
          name: "Ask about your watchlists",
          exact: true,
        })
      ).toBeVisible();
    }

  } finally {
    await contextA.close();
    await contextB.close();
  }
});

test("PW-RC-03: Mock AI watchlist action", async ({
  page,
  request,
}) => {
const { token } = await createTestAccount(request);

  await authenticateBrowser(page, token);

  const watchlists = await getWatchlists(request, {
  Authorization: `Bearer ${token}`,
});

  expect(watchlists.length).toBeGreaterThan(0);

  const target = watchlists[0];

  await mockChatAction(
  page,
  target.id,
  "add_to_list",
  "CRM",
  `I can add CRM to ${target.name}.`,
  `Add CRM to ${target.name}`
);

  await page.goto("http://localhost:3002");

  await page.getByRole("button", {
    name: "Open chat",
    exact: true,
  }).click();

  await page.getByRole("textbox", {
    name: "Ask about your watchlists",
    exact: true,
  }).fill(`Add CRM to ${target.name}.`);

  await page.getByRole("button", {
    name: "Ask",
    exact: true,
  }).click();

  await expect(
    page.getByText(`I can add CRM to ${target.name}.`, {
      exact: true,
    })
  ).toBeVisible();


  await expect(
    page.getByRole("button", {
      name: "Confirm",
      exact: true,
    })
  ).toBeVisible();
  const saveResponsePromise = waitForWatchlistSave(
  page,
  target.id
);

  await page.getByRole("button", {
    name: "Confirm",
    exact: true,
  }).click();

  const saveResponse = await saveResponsePromise;

  expect(saveResponse.status()).toBe(200);

  const saved = await saveResponse.json();

  expect(saved.tickers).toContain("CRM");

  await expect(
    page.getByText("Done", { exact: true })
  ).toBeVisible();

  // Independently verify persisted watchlist state.
 const verified = await getWatchlists(request, {
  Authorization: `Bearer ${token}`,
});

const updated = verified.find(
  (w) => w.id === target.id
)!;

  expect(updated.tickers).toContain("CRM");
  expect(updated.version).toBe(saved.version);
});

test("PW-RC-04: AI action with stale watchlist version", async ({
  page,
  request,
}) => {
 const { token, headers } = await createTestAccount(request);

  const watchlists = await getWatchlists(request, headers);
  const target = watchlists[0];

  // Establish a known starting watchlist.
  const seedResponse = await request.put(
    `${API}/api/watchlists/${target.id}/tickers`,
    {
      headers,
      data: {
        tickers: ["AAPL", "MSFT"],
        version: target.version,
      },
    }
  );

  expect(seedResponse.status()).toBe(200);

  const baseline = await seedResponse.json();

 await authenticateBrowser(page, token);

await mockChatAction(
  page,
  target.id,
  "add_to_list",
  "CRM",
  "I can add CRM to your watchlist.",
  "Add CRM"
);

  const loaded = page.waitForResponse(
    (res) =>
      res.url().endsWith("/api/watchlists") &&
      res.request().method() === "GET" &&
      res.status() === 200
  );

  await page.goto("http://localhost:3002");
  await loaded;

  await page.getByRole("button", {
    name: "Open chat",
    exact: true,
  }).click();

  await page.getByRole("textbox", {
    name: "Ask about your watchlists",
    exact: true,
  }).fill("Add CRM to my watchlist.");

  await page.getByRole("button", {
    name: "Ask",
    exact: true,
  }).click();

  const confirm = page.getByRole("button", {
    name: "Confirm",
    exact: true,
  });

  await expect(confirm).toBeVisible();

  // Simulate another session adding IBM.
  const competingUpdate = await request.put(
    `${API}/api/watchlists/${target.id}/tickers`,
    {
      headers,
      data: {
        tickers: ["AAPL", "MSFT", "IBM"],
        version: baseline.version,
      },
    }
  );

  expect(competingUpdate.status()).toBe(200);

  const competingSaved = await competingUpdate.json();

  // Confirm the AI action using the stale browser state.
  const savePromise = waitForWatchlistSave(
  page,
  target.id
);

  await confirm.click();

  const saveResponse = await savePromise;

  expect(saveResponse.request().postDataJSON().version)
    .toBe(baseline.version);

  expect(saveResponse.status()).toBe(409);
  await expect(
  page.getByText(
    "Watchlist changed in another session. Your requested changes are preserved. Use the conflict resolution panel.",
    { exact: true }
  )
).toBeVisible();

await page.getByRole("button", {
  name: "Close chat",
  exact: true,
}).click();

await expect(
  page.getByRole("button", {
    name: /retrieve latest/i,
  })
).toBeVisible();

  // Verify that the competing update was preserved.
const verified = await getWatchlists(request, headers);

const updated = verified.find(
  (w) => w.id === target.id
)!;

  expect(updated.tickers).toEqual(["AAPL", "MSFT", "IBM"]);
  expect(updated.tickers).not.toContain("CRM");
  expect(updated.version).toBe(competingSaved.version);
    await page.getByRole("button", {
    name: /retrieve latest/i,
  }).click();

  const applyButton = page.getByRole("button", {
    name: "Apply merged watchlist",
    exact: true,
  });

  await expect(applyButton).toBeEnabled();

  const mergePromise = waitForWatchlistSave(
  page,
  target.id
);

  await applyButton.click();

  const mergeResponse = await mergePromise;

  expect(mergeResponse.status()).toBe(200);

  expect(mergeResponse.request().postDataJSON().version)
    .toBe(competingSaved.version);

  const merged = await mergeResponse.json();

  expect(merged.tickers).toEqual([
    "AAPL", "MSFT", "IBM", "CRM"
  ]);

  expect(merged.version).toBe(competingSaved.version + 1);

  // Independently verify persisted state after resolution.
const finalData = await getWatchlists(request, headers);

const finalWatchlist = finalData.find(
  (w) => w.id === target.id
)!;

  expect(finalWatchlist.tickers).toEqual([
    "AAPL", "MSFT", "IBM", "CRM"
  ]);

  expect(finalWatchlist.version).toBe(merged.version);

  await expect(applyButton).toHaveCount(0);
});

test("PW-RC-05: AI removal with concurrent addition", async ({
  page,
  request,
}) => {
  const { token, headers } = await createTestAccount(request);

  const watchlists = await getWatchlists(request, headers);
  const target = watchlists[0];

  // Establish a known starting watchlist.
  const seedResponse = await request.put(
    `${API}/api/watchlists/${target.id}/tickers`,
    {
      headers,
      data: {
        tickers: ["AAPL", "MSFT", "CRM"],
        version: target.version,
      },
    }
  );

  expect(seedResponse.status()).toBe(200);
  const baseline = await seedResponse.json();

  expect(baseline.tickers).toEqual(["AAPL", "MSFT", "CRM"]);

  await authenticateBrowser(page, token);

  await mockChatAction(
    page,
    target.id,
    "remove_from_list",
    "CRM",
    "I can remove CRM from your watchlist.",
    "Remove CRM"
  );
  const loaded = page.waitForResponse(
  (res) =>
    res.url().endsWith("/api/watchlists") &&
    res.request().method() === "GET" &&
    res.status() === 200
);

await page.goto("http://localhost:3002");
await loaded;

await page.getByRole("button", {
  name: "Open chat",
  exact: true,
}).click();

await page.getByRole("textbox", {
  name: "Ask about your watchlists",
  exact: true,
}).fill("Remove CRM from my watchlist.");

await page.getByRole("button", {
  name: "Ask",
  exact: true,
}).click();

const confirm = page.getByRole("button", {
  name: "Confirm",
  exact: true,
});

await expect(confirm).toBeVisible();
// Simulate another session adding IBM.
const competingUpdate = await request.put(
  `${API}/api/watchlists/${target.id}/tickers`,
  {
    headers,
    data: {
      tickers: ["AAPL", "MSFT", "CRM", "IBM"],
      version: baseline.version,
    },
  }
);

expect(competingUpdate.status()).toBe(200);

const competingSaved = await competingUpdate.json();

expect(competingSaved.version).toBe(baseline.version + 1);

// Confirm the AI removal using the stale version.
const savePromise = waitForWatchlistSave(page, target.id);

await confirm.click();

const saveResponse = await savePromise;

expect(saveResponse.request().postDataJSON().version)
  .toBe(baseline.version);

expect(saveResponse.status()).toBe(409);
// Verify that the user receives the conflict notification.
await expect(
  page.getByText(
    "Watchlist changed in another session. Your requested changes are preserved. Use the conflict resolution panel.",
    { exact: true }
  )
).toBeVisible();

await page.getByRole("button", {
  name: "Close chat",
  exact: true,
}).click();

await expect(
  page.getByRole("button", {
    name: /retrieve latest/i,
  })
).toBeVisible();

// Independently verify persisted watchlist state.
const verified = await getWatchlists(request, headers);

const updated = verified.find(
  (w) => w.id === target.id
)!;

expect(updated.tickers).toEqual([
  "AAPL", "MSFT", "CRM", "IBM"
]);

expect(updated.version).toBe(competingSaved.version);
await page.getByRole("button", {
  name: /retrieve latest/i,
}).click();

const applyButton = page.getByRole("button", {
  name: "Apply merged watchlist",
  exact: true,
});

await expect(applyButton).toBeEnabled();

const mergePromise = waitForWatchlistSave(page, target.id);

await applyButton.click();

const mergeResponse = await mergePromise;

expect(mergeResponse.status()).toBe(200);

expect(mergeResponse.request().postDataJSON().version)
  .toBe(competingSaved.version);

const merged = await mergeResponse.json();

expect(merged.tickers).toEqual(["AAPL", "MSFT", "IBM"]);

expect(merged.version).toBe(competingSaved.version + 1);
// Independently verify persisted state after resolution.
const finalData = await getWatchlists(request, headers);

const finalWatchlist = finalData.find(
  (w) => w.id === target.id
)!;

expect(finalWatchlist.tickers).toEqual([
  "AAPL", "MSFT", "IBM"
]);

expect(finalWatchlist.tickers).not.toContain("CRM");

expect(finalWatchlist.version).toBe(merged.version);

// Verify that the conflict resolution panel is cleared.
await expect(applyButton).toHaveCount(0);

});
