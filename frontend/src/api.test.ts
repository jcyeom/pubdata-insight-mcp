import { afterEach, describe, expect, it, vi } from "vitest";
import { getJSON, postJSON } from "./api.ts";

function mockFetch(impl: () => Partial<Response>) {
  const fn = vi.fn(() => Promise.resolve(impl() as Response));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("api", () => {
  // A1
  it("getJSON parses the JSON body on ok", async () => {
    mockFetch(() => ({ ok: true, json: () => Promise.resolve({ x: 1 }) }));
    await expect(getJSON<{ x: number }>("/api/x")).resolves.toEqual({ x: 1 });
  });

  // A2
  it("getJSON throws HTTP <status> with the JSON detail on error", async () => {
    mockFetch(() => ({
      ok: false,
      status: 500,
      json: () => Promise.resolve({ error: "boom" }),
    }));
    await expect(getJSON("/api/x")).rejects.toThrow(/HTTP 500:.*boom/);
  });

  // A3
  it("getJSON falls back to statusText when the body is not JSON", async () => {
    mockFetch(() => ({
      ok: false,
      status: 503,
      statusText: "Service Unavailable",
      json: () => Promise.reject(new Error("not json")),
    }));
    await expect(getJSON("/api/x")).rejects.toThrow(/HTTP 503: Service Unavailable/);
  });

  // A4
  it("postJSON sends POST with JSON content-type and serialized body", async () => {
    const fn = mockFetch(() => ({ ok: true, json: () => Promise.resolve({ ok: true }) }));
    await postJSON("/api/ask", { question: "hi" });
    expect(fn).toHaveBeenCalledWith("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: "hi" }),
    });
  });
});
