// Tiny fetch wrappers. All paths are relative so the same code works behind the
// Vite dev proxy (:5173 -> :8000) and when served by FastAPI in production.

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail: string;
    try {
      detail = JSON.stringify(await res.json());
    } catch {
      detail = res.statusText;
    }
    throw new Error(`HTTP ${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

export function getJSON<T>(path: string): Promise<T> {
  return fetch(path).then((r) => handle<T>(r));
}

export function postJSON<TReq, TRes>(path: string, body: TReq): Promise<TRes> {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then((r) => handle<TRes>(r));
}
