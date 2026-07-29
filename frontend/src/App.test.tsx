import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import App from "./App.tsx";

// CatalogView/EvalView는 마운트 시 fetch하므로, 탭 전환이 부작용 없이 일어나도록 api를 스텁 처리한다.
vi.mock("./api.ts", () => ({
  getJSON: vi.fn(() => new Promise(() => {})), // 절대 resolve되지 않음 -> 로딩 상태 유지
  postJSON: vi.fn(() => new Promise(() => {})),
}));

describe("App", () => {
  // AP1
  it("renders the QA tab as active by default", () => {
    render(<App />);
    const qaTab = screen.getByRole("button", { name: "질의응답" });
    expect(qaTab.className).toContain("active");
    // QaView의 입력창이 존재한다.
    expect(screen.getByPlaceholderText(/평균 거래가/)).toBeInTheDocument();
  });

  // AP2
  it("switches to the catalog tab on click", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "데이터셋 카탈로그" }));
    const catalogTab = screen.getByRole("button", { name: "데이터셋 카탈로그" });
    expect(catalogTab.className).toContain("active");
    // CatalogView가 마운트됨 -> 로딩 상태를 보여준다.
    expect(screen.getByText("불러오는 중…")).toBeInTheDocument();
  });
});
