// 얇은 fetch 래퍼. 모든 경로는 상대경로이므로 Vite dev 프록시(:5173 -> :8000) 뒤에서나
// 프로덕션에서 FastAPI가 직접 서빙할 때나 동일한 코드가 그대로 동작한다.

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
