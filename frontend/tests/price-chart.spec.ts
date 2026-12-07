import { test, expect } from "@playwright/test";

test("PW-CHART-01: chart excludes invalid OHLC records", async ({ page }) => {
  const errors: string[] = [];

  page.on("pageerror", (error) => {
    errors.push(error.message);
  });

  await page.route("**/api/stocks/IBM/history**", async (route) => {
    await route.fulfill({
      status: 200,
      json: {
        ticker: "IBM",
        range: "6mo",
        bars: [
          {
            date: "2026-12-01",
            open: 250,
            high: 255,
            low: 248,
            close: 253,
            volume: 1000000,
          },
          {
            date: "2026-12-02",
            open: null,
            high: 258,
            low: 251,
            close: 256,
            volume: 1200000,
          },
          {
            date: "2026-12-03",
            open: 256,
            high: 262,
            low: 254,
            close: 260,
            volume: 1500000,
          },
        ],
      },
    });
  });

  await page.goto("/stock/IBM");

  await expect(
    page.getByLabel("Price chart, 2 trading days", {
      exact: true,
    })
  ).toBeVisible({ timeout: 60000 });

  expect(errors).toEqual([]);
});

test("PW-CHART-02: chart handles all invalid records", async ({ page }) => {
  const errors: string[] = [];

  page.on("pageerror", (error) => {
    errors.push(error.message);
  });

  await page.route("**/api/stocks/IBM/history**", async (route) => {
    await route.fulfill({
      status: 200,
      json: {
        ticker: "IBM",
        range: "6mo",
        bars: [
          {
            date: "2026-12-01",
            open: null,
            high: null,
            low: null,
            close: null,
            volume: 1000000,
          },
          {
            date: "2026-12-02",
            open: null,
            high: null,
            low: null,
            close: null,
            volume: 1200000,
          },
        ],
      },
    });
  });

  await page.goto("/stock/IBM");

  await expect(
    page.getByText(
      "No valid historical price data is currently available.",
      { exact: true }
    )
  ).toBeVisible({ timeout: 60000 });

  expect(errors).toEqual([]);
});

test("PW-CHART-03: chart handles missing volume and SMA values", async ({ page }) => {
  const errors: string[] = [];

  page.on("pageerror", (error) => {
    errors.push(error.message);
  });

  await page.route("**/api/stocks/IBM/history**", async (route) => {
    await route.fulfill({
      status: 200,
      json: {
        ticker: "IBM",
        range: "6mo",
        bars: [
          {
            date: "2026-12-01",
            open: 250,
            high: 255,
            low: 248,
            close: 253,
            volume: 1000000,
            sma_20: 245,
            sma_50: 240,
          },
          {
            date: "2026-12-02",
            open: 253,
            high: 258,
            low: 251,
            close: 256,
            volume: null,
            sma_20: null,
            sma_50: null,
          },
        ],
      },
    });
  });

  await page.goto("/stock/IBM");

  await expect(
    page.getByLabel("Price chart, 2 trading days", {
      exact: true,
    })
  ).toBeVisible({ timeout: 60000 });

  expect(errors).toEqual([]);
});

test("PW-CHART-04: handles historical data HTTP 422", async ({ page }) => {
  const errors: string[] = [];

  page.on("pageerror", (error) => {
    errors.push(error.message);
  });

  await page.route("**/api/stocks/IBM/history**", async (route) => {
    await route.fulfill({
      status: 422,
      json: {
        detail: "No valid historical price data available for IBM.",
      },
    });
  });

  await page.goto("/stock/IBM");

  await expect(
    page.getByRole("alert").filter({
      hasText: "No valid historical price data available for IBM.",
    })
  ).toBeVisible({ timeout: 60000 });

  await expect(
    page.getByRole("region", {
      name: "Price chart",
      exact: true,
    })
  ).toHaveCount(0);

  expect(errors).toEqual([]);
});