import { useEffect, useState } from "react";
import { getJSON } from "../api.ts";
import type { EvalCase, EvalResponse } from "../types.ts";

function notes(c: EvalCase): string {
  // Defensive: /api/eval spreads the on-disk report verbatim, so a hand-written or
  // legacy file may omit array fields. Live reports from eval/run.py are complete.
  const parts: string[] = [];
  if (c.missing_values?.length) parts.push(`missing values: ${c.missing_values.join(", ")}`);
  if (c.missing_tools?.length) parts.push(`missing tools: ${c.missing_tools.join(", ")}`);
  if (c.had_error) parts.push("tool error");
  return parts.join("; ");
}

export default function EvalView() {
  const [report, setReport] = useState<EvalResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getJSON<EvalResponse>("/api/eval")
      .then(setReport)
      .catch((e) => setError(String(e)));
  }, []);

  if (error) return <div className="answer error">오류: {error}</div>;
  if (!report) return <p className="meta">불러오는 중…</p>;

  if (!report.available) {
    return (
      <div className="answer">
        아직 eval 리포트가 없습니다. 먼저 <code>uv run pubdata-eval</code> 을 실행하세요.
      </div>
    );
  }

  return (
    <section>
      <div className="meta">
        model: {report.model} ·{" "}
        <strong>
          {report.passed}/{report.total}
        </strong>{" "}
        passed
      </div>
      <div className="trace">
        <table className="eval-table">
          <thead>
            <tr>
              <th>case</th>
              <th>result</th>
              <th>tools</th>
              <th className="num">ms</th>
              <th>notes</th>
            </tr>
          </thead>
          <tbody>
            {(report.cases ?? []).map((c) => (
              <tr key={c.id}>
                <td className="mono">{c.id}</td>
                <td>
                  <span className={c.passed ? "pill on" : "pill off"}>
                    {c.passed ? "PASS" : "FAIL"}
                  </span>
                </td>
                <td className="mono">{(c.tools_called ?? []).join(", ")}</td>
                <td className="num">{c.elapsed_ms}</td>
                <td className="err-text">{notes(c)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
