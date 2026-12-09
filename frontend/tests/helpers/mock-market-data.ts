import type {
  OverviewRow,
  AttentionItem,
  Ideas,
  WatchlistDto,
} from "../../lib/api";

export const mockUser = {
  id: 999,
  email: "mock-user@example.com",
};

export const mockToken = "playwright-mock-token";

export const mockWatchlist: WatchlistDto = {
  id: 101,
  name: "My Watchlist",
  tickers: ["AAPL", "MSFT"],
  version: 1,
};

export const mockOverview: { rows: OverviewRow[] } = {
  rows: [
    {
      ticker: "AAPL",
      exchange: "NASDAQ",
      date: "2026-12-07",
      close: 200,
      prev_close: 195,
      next_earnings: "",
      spark: [190, 192, 195, 198, 200],
    },
    {
      ticker: "MSFT",
      exchange: "NASDAQ",
      date: "2026-12-07",
      close: 400,
      prev_close: 398,
      next_earnings: "",
      spark: [390, 392, 398, 399, 400],
    },
  ],
};

export const mockAttention: { items: AttentionItem[] } = {
  items: [
    {
      ticker: "AAPL",
      score: 80,
      reasons: ["Significant price movement"],
    },
  ],
};

export const mockIdeas: Ideas = {
  items: [
    {
      ticker: "AAPL",
      action: "buy",
      strength: "moderate",
      score: 75,
      price: 200,
      reasons: ["Price above moving average"],
      against: [],
      cautions: [],
    },
    {
      ticker: "MSFT",
      action: "hold",
      strength: "weak",
      score: 50,
      price: 400,
      reasons: ["Stable price trend"],
      against: [],
      cautions: [],
    },
  ],
  unavailable: [],
  disclaimer: "Synthetic test data. Not investment advice.",
};

export const mockAiSummary = {
  summary: "This is a deterministic AI summary for testing.",
  usage: {
    used: 1,
    limit: 20,
  },
};