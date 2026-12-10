import { test, expect, type Page } from "@playwright/test";
import { setupMockApi } from "./helpers/mock-api";
import { mockWatchlist } from "./helpers/mock-market-data";

test.use({ serviceWorkers: "block" });

async function askChat(
  page: Page,
  answer: string,
  actions: object[] = [],
  question = "Review my watchlist."
) {
  await setupMockApi(page);

  await page.route("**/api/chat", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        answer,
        actions,
        usage: {
          used: 1,
          limit: 20,
        },
      }),
    });
  });

  await page.goto("/");

  await page.getByRole("button", {
    name: "Open chat",
    exact: true,
  }).click();

  await page.getByRole("textbox", {
    name: "Ask about your watchlists",
    exact: true,
  }).fill(question);

  await page.getByRole("button", {
    name: "Ask",
    exact: true,
  }).click();

  const message = page.locator(".msg-assistant").last();

  await expect(message).toBeVisible();

  return message;
}

// PW-CHAT-01: Plain-text response
test("PW-CHAT-01: Render plain-text response", async ({ page }) => {
  const message = await askChat(
    page,
    "Your watchlist contains several companies."
  );

  await expect(message.locator("p")).toHaveText(
    "Your watchlist contains several companies."
  );

  await expect(message.locator("ul")).toHaveCount(0);
});

// PW-CHAT-02: Semantic bullet list
test("PW-CHAT-02: Render semantic bullet points", async ({ page }) => {
  const message = await askChat(
    page,
    "- Digital payments\n* Logistics\n• E-commerce infrastructure"
  );

  await expect(message.getByRole("list")).toHaveCount(1);

  await expect(message.getByRole("listitem")).toHaveText([
    "Digital payments",
    "Logistics",
    "E-commerce infrastructure",
  ]);
});

// PW-CHAT-03: Paragraph and bullet separation
test("PW-CHAT-03: Separate paragraphs and bullets", async ({ page }) => {
  const message = await askChat(
    page,
    "Your watchlist covers major retailers.\n\n" +
      "Potential research areas:\n" +
      "- Digital payments\n" +
      "- Logistics\n\n" +
      "Research candidates only."
  );

  await expect(message.locator("p")).toHaveText([
    "Your watchlist covers major retailers.",
    "Potential research areas:",
    "Research candidates only.",
  ]);

  await expect(message.getByRole("listitem")).toHaveCount(2);

  await expect(
    message.locator(".assistant-content > *")
  ).toHaveCount(4);
});

// PW-CHAT-04: Safe HTML-like text rendering
test("PW-CHAT-04: Render HTML-like content safely", async ({ page }) => {
  const unsafeText = '<img src=x onerror="alert(1)">';

  const message = await askChat(
    page,
    unsafeText
  );

  await expect(message.locator("p")).toHaveText(unsafeText);

  await expect(message.locator("img")).toHaveCount(0);
  await expect(message.locator("script")).toHaveCount(0);
});

// PW-CHAT-05: Preserve action controls
test("PW-CHAT-05: Preserve watchlist action controls", async ({ page }) => {
  const message = await askChat(
    page,
    "Proposed watchlist change:\n- Add CRM",
    [
      {
        type: "add_to_list",
        list_id: mockWatchlist.id,
        tickers: ["CRM"],
        label: "Add CRM to watchlist",
      },
    ],
    "Add CRM to my watchlist."
  );

  await expect(message.getByRole("listitem")).toHaveText(
    "Add CRM"
  );

  await expect(
    message.getByRole("button", { name: "Confirm", exact: true })
  ).toBeVisible();

  await expect(
    message.getByRole("button", { name: "Dismiss", exact: true })
  ).toBeVisible();
});

// PW-CHAT-06: Preserve user message rendering
test("PW-CHAT-06: User messages remain plain text", async ({ page }) => {
  const question = "- Review my watchlist.";

  await askChat(page, "Here is your review.", [], question);

  const userMessage = page.locator(".msg-user").last();

  await expect(userMessage.locator("p")).toHaveText(question);

  await expect(userMessage.locator("ul")).toHaveCount(0);
});

test("PW-CHAT-07 renders bold text inside bullets", async ({ page }) => {
  const message = await askChat(
    page,
    "- **Digital payments** – transaction infrastructure."
  );

  await expect(message.locator("li strong"))
    .toHaveText("Digital payments");

  await expect(message).not.toContainText("**");
});

test("PW-CHAT-08 renders bold text inside paragraphs", async ({ page }) => {
  const message = await askChat(
    page,
    "Your **Ecomm watchlist** covers major retailers."
  );

  await expect(message.locator("p strong"))
    .toHaveText("Ecomm watchlist");

  await expect(message).not.toContainText("**");
});