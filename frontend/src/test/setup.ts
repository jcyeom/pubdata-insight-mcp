import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// 테스트마다 React 트리를 언마운트해서 DOM 상태가 케이스 간에 새어나가지 않도록 한다.
afterEach(() => {
  cleanup();
});
