import { afterEach, describe, expect, it, vi } from "vitest";
import type { Mock } from "vitest";
import { render, screen } from "@testing-library/react";
import EvalView from "./EvalView.tsx";
import { getJSON } from "../api.ts";
import type { EvalCase } from "../types.ts";

vi.mock("../api.ts", () => ({ getJSON: vi.fn() }));
const mockGet = getJSON as unknown as Mock;

function evalCase(over: Partial<EvalCase> = {}): EvalCase {
  return {
    id: "avg_gangnam",
    passed: true,
    missing_values: [],
    missing_tools: [],
    had_error: false,
    tools_called: ["price_stats"],
    elapsed_ms: 1200,
    answer: "…",
    ...over,
  };
}

afterEach(() => vi.clearAllMocks());

describe("EvalView", () => {
  // E1
  it("shows a loading state initially", () => {
    mockGet.mockReturnValue(new Promise(() => {}));
    render(<EvalView />);
    expect(screen.getByText("불러오는 중…")).toBeInTheDocument();
  });

  // E2
  it("prompts to run the eval when unavailable", async () => {
    mockGet.mockResolvedValue({ available: false });
    render(<EvalView />);
    expect(await screen.findByText(/아직 eval 리포트가 없습니다/)).toBeInTheDocument();
    expect(screen.getByText("uv run pubdata-eval")).toBeInTheDocument();
  });

  // E3
  it("renders a summary and one row per case", async () => {
    mockGet.mockResolvedValue({
      available: true,
      model: "qwen2.5:7b",
      passed: 1,
      total: 2,
      cases: [evalCase(), evalCase({ id: "wind_pm10", passed: false })],
    });
    render(<EvalView />);
    expect(await screen.findByText("avg_gangnam")).toBeInTheDocument();
    expect(screen.getByText("wind_pm10")).toBeInTheDocument();
    expect(screen.getByText("1/2")).toBeInTheDocument();
  });

  // E4
  it("uses PASS/FAIL pills reflecting case status", async () => {
    mockGet.mockResolvedValue({
      available: true,
      model: "m",
      passed: 1,
      total: 2,
      cases: [evalCase({ id: "ok" }), evalCase({ id: "bad", passed: false })],
    });
    render(<EvalView />);
    const pass = await screen.findByText("PASS");
    const fail = screen.getByText("FAIL");
    expect(pass.className).toContain("on");
    expect(fail.className).toContain("off");
  });

  // E5
  it("composes notes from missing values/tools and errors", async () => {
    mockGet.mockResolvedValue({
      available: true,
      model: "m",
      passed: 0,
      total: 1,
      cases: [
        evalCase({
          passed: false,
          missing_values: ["166556"],
          missing_tools: ["price_stats"],
          had_error: true,
        }),
      ],
    });
    render(<EvalView />);
    expect(
      await screen.findByText(
        "missing values: 166556; missing tools: price_stats; tool error"
      )
    ).toBeInTheDocument();
  });

  // E6
  it("shows an error banner when the request rejects", async () => {
    mockGet.mockRejectedValue(new Error("HTTP 500: down"));
    render(<EvalView />);
    expect(await screen.findByText(/오류:.*HTTP 500/)).toBeInTheDocument();
  });

  // E7 — defensive: an available report that omits `cases` must not crash the tab.
  // The backend now guards this, but the view stays resilient to a bad payload.
  it("renders without crashing when cases is missing", async () => {
    mockGet.mockResolvedValue({
      available: true,
      model: "qwen2.5:7b",
      passed: 0,
      total: 0,
    });
    render(<EvalView />);
    // Summary still renders; no row and no thrown error.
    expect(await screen.findByText("0/0")).toBeInTheDocument();
    expect(screen.getByText("case")).toBeInTheDocument();
  });
});
