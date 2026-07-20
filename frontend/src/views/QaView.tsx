import { useState } from "react";
import { postJSON } from "../api.ts";
import type { AskResult } from "../types.ts";

const EXAMPLES = [
  "강남구와 마포구 아파트 평균 거래가를 비교해줘",
  "풍속과 미세먼지(PM10) 사이에 상관관계가 있어?",
];

export default function QaView() {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<AskResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function ask(q?: string) {
    const query = (q ?? question).trim();
    if (!query || loading) return;
    setQuestion(query);
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      setResult(await postJSON<{ question: string }, AskResult>("/api/ask", { question: query }));
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  return (
    <section>
      <form
        className="ask-form"
        onSubmit={(e) => {
          e.preventDefault();
          void ask();
        }}
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="예: 강남구와 마포구 아파트 평균 거래가를 비교해줘"
          autoComplete="off"
        />
        <button type="submit" disabled={loading}>
          {loading ? "실행 중…" : "질문"}
        </button>
      </form>

      <div className="examples">
        {EXAMPLES.map((ex) => (
          <button key={ex} className="chip" onClick={() => void ask(ex)} disabled={loading}>
            {ex}
          </button>
        ))}
      </div>

      {loading && (
        <p className="meta">에이전트 실행 중… (로컬 LLM이라 몇 초 걸릴 수 있어요)</p>
      )}
      {error && <div className="answer error">오류: {error}</div>}

      {result && (
        <>
          <div className="answer">{result.answer || "(빈 응답)"}</div>
          <div className="meta">
            model: {result.model} · {result.steps} tool calls · {result.elapsed_ms}ms
          </div>
          <div className="trace">
            {result.trace.length === 0 && <div className="call">no tool calls</div>}
            {result.trace.map((t, i) => (
              <div key={i} className={t.error ? "call err" : "call"}>
                <span className="name">{t.tool}</span>
                <span className="badge">{t.elapsed_ms}ms</span>
                <pre>
                  args: {JSON.stringify(t.args)}
                  {"\n"}
                  {t.result_preview}
                </pre>
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
