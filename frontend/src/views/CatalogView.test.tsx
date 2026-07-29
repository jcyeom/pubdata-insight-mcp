import { afterEach, describe, expect, it, vi } from "vitest";
import type { Mock } from "vitest";
import { act, render, screen, fireEvent } from "@testing-library/react";
import CatalogView from "./CatalogView.tsx";
import { getJSON } from "../api.ts";
import type { DatasetInfo, SchemaResponse } from "../types.ts";

vi.mock("../api.ts", () => ({ getJSON: vi.fn() }));
const mockGet = getJSON as unknown as Mock;

const DATASETS: DatasetInfo[] = [
  { name: "apt_trade", title: "아파트 실거래가", description: "매매 신고", loaded: true },
  { name: "weather", title: "기상", description: "일별 기온", loaded: false },
  { name: "air_quality", title: "대기질", description: "일별 PM", loaded: false },
];
const SCHEMA: SchemaResponse = {
  table: "apt_trade",
  columns: [
    { name: "sigungu", type: "VARCHAR", description: "시군구" },
    { name: "price_manwon", type: "BIGINT", description: "거래금액" },
  ],
};

// Route the mock by request path so mount (datasets + catalog) and clicks (schema) all resolve.
function routeGet(over: { datasets?: unknown; schema?: unknown; reject?: string } = {}) {
  mockGet.mockImplementation((path: string) => {
    if (over.reject && path === "/api/datasets") return Promise.reject(new Error(over.reject));
    if (path === "/api/datasets") return Promise.resolve(over.datasets ?? DATASETS);
    if (path === "/api/catalog") return Promise.resolve({ text: "# pubdata catalog" });
    if (path.endsWith("/schema")) return Promise.resolve(over.schema ?? SCHEMA);
    return Promise.reject(new Error(`unexpected ${path}`));
  });
}

afterEach(() => vi.clearAllMocks());

describe("CatalogView", () => {
  // K1
  it("shows a loading state before datasets arrive", () => {
    mockGet.mockReturnValue(new Promise(() => {}));
    render(<CatalogView />);
    expect(screen.getByText("불러오는 중…")).toBeInTheDocument();
  });

  // K2
  it("renders one card per dataset with the correct loaded pill", async () => {
    routeGet();
    render(<CatalogView />);
    expect(await screen.findByText("아파트 실거래가")).toBeInTheDocument();
    const pills = screen.getAllByText(/loaded|empty/);
    expect(pills).toHaveLength(3);
    expect(screen.getByText("loaded")).toBeInTheDocument();
    expect(screen.getAllByText("empty")).toHaveLength(2);
  });

  // K3
  it("loads schema on card click with a row per column", async () => {
    routeGet();
    render(<CatalogView />);
    fireEvent.click(await screen.findByText("아파트 실거래가"));
    expect(await screen.findByText("sigungu")).toBeInTheDocument();
    expect(screen.getByText("price_manwon")).toBeInTheDocument();
    // The component must request the schema for the clicked dataset by name.
    expect(mockGet).toHaveBeenCalledWith("/api/datasets/apt_trade/schema");
  });

  // K4
  it("closes the schema when the same card is clicked again", async () => {
    routeGet();
    render(<CatalogView />);
    const card = await screen.findByText("아파트 실거래가");
    fireEvent.click(card);
    expect(await screen.findByText("sigungu")).toBeInTheDocument();
    fireEvent.click(card);
    expect(screen.queryByText("sigungu")).not.toBeInTheDocument();
  });

  // K5
  it("shows an error message when schema returns {error}", async () => {
    routeGet({ schema: { error: "table 'x' not found" } });
    render(<CatalogView />);
    fireEvent.click(await screen.findByText("아파트 실거래가"));
    expect(await screen.findByText(/not found/)).toBeInTheDocument();
    expect(screen.queryByText("sigungu")).not.toBeInTheDocument();
  });

  // K6
  it("toggles the catalog text", async () => {
    routeGet();
    render(<CatalogView />);
    fireEvent.click(await screen.findByRole("button", { name: "카탈로그 텍스트 보기" }));
    expect(screen.getByText("# pubdata catalog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "카탈로그 텍스트 접기" }));
    expect(screen.queryByText("# pubdata catalog")).not.toBeInTheDocument();
  });

  // K7
  it("shows an error banner when /api/datasets rejects", async () => {
    routeGet({ reject: "HTTP 500: boom" });
    render(<CatalogView />);
    expect(await screen.findByText(/오류:.*HTTP 500/)).toBeInTheDocument();
  });

  // K8 — schema fetch race: a slow response for a previously-clicked card must
  // not overwrite the schema of the card the user is now looking at.
  it("ignores a stale schema response from a previously-clicked card", async () => {
    const WEATHER_SCHEMA: SchemaResponse = {
      table: "weather",
      columns: [{ name: "avg_wind_ms", type: "DOUBLE", description: "풍속" }],
    };
    // Schema requests return controllable deferred promises, keyed by path, so
    // the test can resolve them out of click order.
    const resolvers: Record<string, (v: unknown) => void> = {};
    mockGet.mockImplementation((path: string) => {
      if (path === "/api/datasets") return Promise.resolve(DATASETS);
      if (path === "/api/catalog") return Promise.resolve({ text: "# pubdata catalog" });
      return new Promise((resolve) => {
        resolvers[path] = resolve;
      });
    });

    render(<CatalogView />);
    // Click apt_trade (this request will resolve LAST — it is the stale one).
    fireEvent.click(await screen.findByText("아파트 실거래가"));
    // Then click weather (the current selection; resolves FIRST).
    fireEvent.click(screen.getByText("기상"));

    await act(async () => {
      resolvers["/api/datasets/weather/schema"](WEATHER_SCHEMA);
    });
    expect(await screen.findByText("avg_wind_ms")).toBeInTheDocument();

    // The stale apt_trade response now lands — it must be discarded.
    await act(async () => {
      resolvers["/api/datasets/apt_trade/schema"](SCHEMA);
    });
    expect(screen.getByText("avg_wind_ms")).toBeInTheDocument();
    expect(screen.queryByText("price_manwon")).not.toBeInTheDocument();
  });
});
