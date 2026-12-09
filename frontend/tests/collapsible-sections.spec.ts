import { test, expect } from "@playwright/test";
import { setupMockApi } from "./helpers/mock-api";
import { mockIdeas } from "./helpers/mock-market-data";

test.use({ serviceWorkers: "block" });

test.beforeEach(async ({ page }) => {
  await setupMockApi(page);
  await page.goto("/");
});

test("PW-UX-01: Both sections collapsed by default", async ({ page }) => {
  const brief = page.locator(
    'section[aria-labelledby="brief-h"]'
  );

  const ideas = page.locator(
    'section[aria-labelledby="ideas-h"]'
  );

  await expect(brief).toBeVisible();
  await expect(ideas).toBeVisible();

  await expect(
    brief.getByRole("button", { name: "Show details" })
  ).toHaveAttribute("aria-expanded", "false");

  await expect(
    ideas.getByRole("button", { name: "Show details" })
  ).toHaveAttribute("aria-expanded", "false");

  await expect(
    page.locator("#brief-content")
  ).toBeHidden();

  await expect(
    page.locator("#ideas-content")
  ).toBeHidden();

  await expect(
    brief.getByText("1 of 2 on your watchlist.")
  ).toBeVisible();

  await expect(
    brief.getByRole("button", { name: "Refresh" })
  ).toBeVisible();

  await expect(
    page.getByRole("heading", {
      name: "Watchlist",
      exact: true,
    })
  ).toBeVisible();

  await expect(
    page.locator("table.ledger")
  ).toBeVisible();
});

test("PW-UX-02: Independent expand/collapse behavior", async ({ page }) => {
  const briefToggle = page.locator(
    'button[aria-controls="brief-content"]'
  );

  const ideasToggle = page.locator(
    'button[aria-controls="ideas-content"]'
  );

  const briefContent = page.locator("#brief-content");
  const ideasContent = page.locator("#ideas-content");

  // Both sections start collapsed.
  await expect(briefContent).toBeHidden();
  await expect(ideasContent).toBeHidden();

  // Expand attention only.
  await briefToggle.click();

  await expect(briefContent).toBeVisible();
  await expect(ideasContent).toBeHidden();
  await expect(briefToggle).toHaveAttribute("aria-expanded", "true");

  // Expand Ideas independently.
  await ideasToggle.click();

  await expect(briefContent).toBeVisible();
  await expect(ideasContent).toBeVisible();
  await expect(ideasToggle).toHaveAttribute("aria-expanded", "true");

  // Collapse attention while Ideas remains expanded.
  await briefToggle.click();

  await expect(briefContent).toBeHidden();
  await expect(ideasContent).toBeVisible();

  // Collapse Ideas.
  await ideasToggle.click();

  await expect(briefContent).toBeHidden();
  await expect(ideasContent).toBeHidden();

  await expect(briefToggle).toHaveAttribute("aria-expanded", "false");
  await expect(ideasToggle).toHaveAttribute("aria-expanded", "false");
});

test("PW-UX-03: Independent preferences persist after reload", async ({ page }) => {
  const briefToggle = page.locator(
    'button[aria-controls="brief-content"]'
  );

  const ideasToggle = page.locator(
    'button[aria-controls="ideas-content"]'
  );

  const briefContent = page.locator("#brief-content");
  const ideasContent = page.locator("#ideas-content");

  // Expand attention only.
  await briefToggle.click();

  await expect(briefContent).toBeVisible();
  await expect(ideasContent).toBeHidden();

  // Reload and verify both preferences.
  await page.reload();

  await expect(briefContent).toBeVisible();
  await expect(ideasContent).toBeHidden();

  await expect(briefToggle).toHaveAttribute("aria-expanded", "true");
  await expect(ideasToggle).toHaveAttribute("aria-expanded", "false");

  // Reverse the preferences.
  await briefToggle.click();
  await ideasToggle.click();

  await expect(briefContent).toBeHidden();
  await expect(ideasContent).toBeVisible();

  // Reload and verify the updated preferences.
  await page.reload();

  await expect(briefContent).toBeHidden();
  await expect(ideasContent).toBeVisible();

  await expect(briefToggle).toHaveAttribute("aria-expanded", "false");
  await expect(ideasToggle).toHaveAttribute("aria-expanded", "true");
});

test("PW-UX-04: Refresh works while attention is collapsed", async ({ page }) => {
  const brief = page.locator(
    'section[aria-labelledby="brief-h"]'
  );

  const briefContent = page.locator("#brief-content");

  const briefToggle = page.locator(
    'button[aria-controls="brief-content"]'
  );

  const refreshButton = brief.getByRole("button", {
    name: "Refresh",
    exact: true,
  });

  await expect(briefContent).toBeHidden();
  await expect(refreshButton).toBeVisible();

  // Listen for both API responses before clicking Refresh.
  const overviewResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/overview" &&
      response.request().method() === "GET"
  );

  const attentionResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/attention" &&
      response.request().method() === "GET"
  );

  await refreshButton.click();

  const [overview, attention] = await Promise.all([
    overviewResponse,
    attentionResponse,
  ]);

  expect(overview.status()).toBe(200);
  expect(attention.status()).toBe(200);

  // Refresh must not expand the collapsed section.
  await expect(briefContent).toBeHidden();

  await expect(briefToggle).toHaveAttribute(
    "aria-expanded",
    "false"
  );

  await expect(
    brief.getByText("1 of 2 on your watchlist.")
  ).toBeVisible();
});

test("PW-UX-05: Keyboard accessibility for both sections", async ({ page }) => {
  const briefToggle = page.locator(
    'button[aria-controls="brief-content"]'
  );

  const ideasToggle = page.locator(
    'button[aria-controls="ideas-content"]'
  );

  const briefContent = page.locator("#brief-content");
  const ideasContent = page.locator("#ideas-content");

  // Verify initial collapsed state.
  await expect(briefContent).toBeHidden();
  await expect(ideasContent).toBeHidden();

  // Expand Attention using Enter.
  await briefToggle.focus();
  await expect(briefToggle).toBeFocused();

  await page.keyboard.press("Enter");

  await expect(briefContent).toBeVisible();
  await expect(briefToggle).toHaveAttribute("aria-expanded", "true");

  // Collapse Attention using Space.
  await page.keyboard.press("Space");

  await expect(briefContent).toBeHidden();
  await expect(briefToggle).toHaveAttribute("aria-expanded", "false");

  // Expand Ideas using Enter.
  await ideasToggle.focus();
  await expect(ideasToggle).toBeFocused();

  await page.keyboard.press("Enter");

  await expect(ideasContent).toBeVisible();
  await expect(ideasToggle).toHaveAttribute("aria-expanded", "true");

  // Collapse Ideas using Space.
  await page.keyboard.press("Space");

  await expect(ideasContent).toBeHidden();
  await expect(ideasToggle).toHaveAttribute("aria-expanded", "false");
});

test("PW-UX-06: AI summary retained after collapse and expand", async ({ page }) => {
  const ideasToggle = page.locator(
    'button[aria-controls="ideas-content"]'
  );

  const ideasContent = page.locator("#ideas-content");

  let summaryRequests = 0;

  page.on("request", (request) => {
    if (
      new URL(request.url()).pathname.endsWith(
        "/suggestions/summary"
      ) &&
      request.method() === "POST"
    ) {
      summaryRequests++;
    }
  });
const summaryButton = ideasContent.getByRole("button", {
  name: "Summarise this watchlist",
  exact: true,
});

await expect(summaryButton).toBeHidden();
  // Expand Ideas.
  await ideasToggle.click();
  await expect(ideasContent).toBeVisible();
  await expect(summaryButton).toBeVisible();

  // Generate the AI summary.
  await ideasContent.getByRole("button", {
    name: "Summarise this watchlist",
    exact: true,
  }).click();

  const summary = ideasContent.getByText(
    "This is a deterministic AI summary for testing.",
    { exact: true }
  );

  await expect(summary).toBeVisible();
  expect(summaryRequests).toBe(1);

  // Collapse Ideas.
  await ideasToggle.click();

  await expect(ideasContent).toBeHidden();
  await expect(summary).toBeHidden();

  // Reopen Ideas.
  await ideasToggle.click();

  await expect(ideasContent).toBeVisible();
  await expect(summary).toBeVisible();

  // Verify no additional AI request was triggered.
  expect(summaryRequests).toBe(1);
});

test("PW-UX-07: AI summary disabled when no valid ideas exist", async ({ page }) => {
  await setupMockApi(page, {
    ideas: {
      ...mockIdeas,
      items: [],
      unavailable: ["AAPL", "MSFT"],
    },
  });

  let summaryRequests = 0;

  page.on("request", (request) => {
    if (
      new URL(request.url()).pathname.endsWith(
        "/suggestions/summary"
      ) &&
      request.method() === "POST"
    ) {
      summaryRequests++;
    }
  });

  await page.reload();

  const ideasToggle = page.locator(
    'button[aria-controls="ideas-content"]'
  );

  const ideasContent = page.locator("#ideas-content");

  await ideasToggle.click();
  await expect(ideasContent).toBeVisible();

  await expect(
    ideasContent.getByText(
      "No idea for AAPL, MSFT: price data is insufficient, invalid, stale, or unavailable.",
      { exact: true }
    )
  ).toBeVisible();

  const summaryButton = ideasContent.getByRole("button", {
    name: "Summarise this watchlist",
    exact: true,
  });

  await expect(summaryButton).toBeVisible();
  await expect(summaryButton).toBeDisabled();

  expect(summaryRequests).toBe(0);
});