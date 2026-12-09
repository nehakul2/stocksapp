import type { Page } from "@playwright/test";

import {
  mockUser,
  mockToken,
  mockWatchlist,
  mockOverview,
  mockAttention,
  mockIdeas,
  mockAiSummary,
} from "./mock-market-data";

export async function setupMockApi(
  page: Page,
  options: { ideas?: typeof mockIdeas } = {}
) {
  await page.addInitScript((token) => {
    localStorage.setItem("auth.token", token);
  }, mockToken);

  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();

    let body: unknown;

    if (path === "/api/me" && method === "GET") {
      body = mockUser;
    } else if (path === "/api/watchlists" && method === "GET") {
      body = { watchlists: [mockWatchlist] };
    } else if (path === "/api/overview" && method === "GET") {
      body = mockOverview;
    } else if (path === "/api/attention" && method === "GET") {
      body = mockAttention;
    } else if (path === "/api/suggestions" && method === "GET") {
      body = options.ideas ?? mockIdeas;
    } else if (
      path === `/api/watchlists/${mockWatchlist.id}/suggestions/summary` &&
      method === "POST"
    ) {
      body = mockAiSummary;
    } else if (
      path === `/api/watchlists/${mockWatchlist.id}/alerts` &&
      method === "GET"
    ) {
      body = { alerts: [] };
    } else if (path === "/api/alerts/check" && method === "POST") {
      body = {
        firing: [],
        unavailable: [],
        checked: 0,
      };
    } else if (path === "/api/ai/usage" && method === "GET") {
      body = {
        used: 0,
        limit: 20,
        enabled: true,
      };
    } else if (path === "/api/push/key" && method === "GET") {
      body = { public_key: null };
    } else {
  await route.abort();
  throw new Error(`Unexpected API request: ${method} ${path}`);
}

    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
  });
}