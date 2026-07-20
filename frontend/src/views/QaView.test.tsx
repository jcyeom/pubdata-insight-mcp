import { afterEach, describe, expect, it, vi } from "vitest";
import type { Mock } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import QaView from "./QaView.tsx";
import { postJSON } from "../api.ts";
import type { AskResult } from "../types.ts";

vi.mock("../api.ts", () => ({ postJSON: vi.fn() }));
const mockPost = postJSON as unknown as Mock;

function result(over: Partial<AskResult> = {}): AskResult {
  return {
    answer: "강남 평균 166556만원",
    model: "qwen2.5:7b",
    tools: ["price_stats"],
    steps: 1,
    elapsed_ms: 1200,
    trace: [
      { step: 0, tool: "price_stats", args: { table: "apt_trade" }, error: false, result_preview: "rows…", elapsed_ms: 12 },
    ],
    ...over,
  };
}

afterEach(() => vi.clearAllMocks());

describe("QaView", () => {
  // Q1
  it("does not call the API on empty submit", () => {
    render(<QaView />);
    fireEvent.submit(screen.getByPlaceholderText(/평균 거래가/).closest("form")!);
    expect(mockPost).not.toHaveBeenCalled();
  });

  // Q2
  it("asks with the example question and fills the input", async () => {
    mockPost.mockResolvedValue(result());
    render(<QaView />);
    const example = "강남구와 마포구 아파트 평균 거래가를 비교해줘";
    fireEvent.click(screen.getByRole("button", { name: example }));
    expect(mockPost).toHaveBeenCalledWith("/api/ask", { question: example });
    expect((screen.getByPlaceholderText(/평균 거래가/) as HTMLInputElement).value).toBe(example);
    // Let the resolved request settle so the state update is wrapped in act().
    await screen.findByText(/강남 평균/);
  });

  // Q3
  it("renders answer, meta and one trace card per trace entry", async () => {
    mockPost.mockResolvedValue(
      result({
        trace: [
          { step: 0, tool: "list_datasets", args: {}, error: false, result_preview: "a", elapsed_ms: 5 },
          { step: 1, tool: "price_stats", args: {}, error: false, result_preview: "b", elapsed_ms: 8 },
        ],
      })
    );
    render(<QaView />);
    fireEvent.click(screen.getByRole("button", { name: /강남구와 마포구/ }));
    await screen.findByText(/강남 평균/);
    expect(screen.getByText(/1 tool calls|2 tool calls/)).toBeInTheDocument();
    expect(screen.getByText("list_datasets")).toBeInTheDocument();
    expect(screen.getByText("price_stats")).toBeInTheDocument();
  });

  // Q4
  it("marks errored trace entries with the err class", async () => {
    mockPost.mockResolvedValue(
      result({
        trace: [
          { step: 0, tool: "query_sql", args: {}, error: true, result_preview: "boom", elapsed_ms: 3 },
        ],
      })
    );
    render(<QaView />);
    fireEvent.click(screen.getByRole("button", { name: /강남구와 마포구/ }));
    const name = await screen.findByText("query_sql");
    expect(name.closest(".call")!.className).toContain("err");
  });

  // Q5
  it("shows 'no tool calls' when the trace is empty", async () => {
    mockPost.mockResolvedValue(result({ trace: [] }));
    render(<QaView />);
    fireEvent.click(screen.getByRole("button", { name: /강남구와 마포구/ }));
    expect(await screen.findByText("no tool calls")).toBeInTheDocument();
  });

  // Q6
  it("shows an error banner when the request rejects", async () => {
    mockPost.mockRejectedValue(new Error("HTTP 500: down"));
    render(<QaView />);
    fireEvent.click(screen.getByRole("button", { name: /강남구와 마포구/ }));
    expect(await screen.findByText(/오류:.*HTTP 500/)).toBeInTheDocument();
  });

  // Q7
  it("disables the button and shows loading while pending", async () => {
    let resolve!: (v: AskResult) => void;
    mockPost.mockReturnValue(new Promise<AskResult>((r) => (resolve = r)));
    render(<QaView />);
    fireEvent.click(screen.getByRole("button", { name: /강남구와 마포구/ }));
    expect(screen.getByRole("button", { name: "실행 중…" })).toBeDisabled();
    resolve(result());
    await waitFor(() => expect(screen.queryByText("실행 중…")).not.toBeInTheDocument());
  });
});
