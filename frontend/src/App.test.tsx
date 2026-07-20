import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import App from "./App.tsx";

// CatalogView/EvalView fetch on mount; stub the api so switching tabs is inert.
vi.mock("./api.ts", () => ({
  getJSON: vi.fn(() => new Promise(() => {})), // never resolves -> stays in loading
  postJSON: vi.fn(() => new Promise(() => {})),
}));

describe("App", () => {
  // AP1
  it("renders the QA tab as active by default", () => {
    render(<App />);
    const qaTab = screen.getByRole("button", { name: "질의응답" });
    expect(qaTab.className).toContain("active");
    // QaView's input is present.
    expect(screen.getByPlaceholderText(/평균 거래가/)).toBeInTheDocument();
  });

  // AP2
  it("switches to the catalog tab on click", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "데이터셋 카탈로그" }));
    const catalogTab = screen.getByRole("button", { name: "데이터셋 카탈로그" });
    expect(catalogTab.className).toContain("active");
    // CatalogView mounted -> shows its loading state.
    expect(screen.getByText("불러오는 중…")).toBeInTheDocument();
  });
});
