import { useState } from "react";
import type { FC } from "react";
import QaView from "./views/QaView.tsx";
import CatalogView from "./views/CatalogView.tsx";
import EvalView from "./views/EvalView.tsx";

type TabId = "qa" | "catalog" | "eval";

interface TabDef {
  id: TabId;
  label: string;
  Component: FC;
}

const TABS: TabDef[] = [
  { id: "qa", label: "질의응답", Component: QaView },
  { id: "catalog", label: "데이터셋 카탈로그", Component: CatalogView },
  { id: "eval", label: "Eval", Component: EvalView },
];

export default function App() {
  const [tab, setTab] = useState<TabId>("qa");
  const Active = TABS.find((t) => t.id === tab)!.Component;

  return (
    <div className="app">
      <header>
        <h1>pubdata-mcp</h1>
        <p className="sub">공공데이터 인사이트 에이전트 — DuckDB 데이터마트를 MCP 툴로 질의합니다.</p>
        <nav className="tabs">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={t.id === tab ? "tab active" : "tab"}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
      </header>
      <main>
        <Active />
      </main>
    </div>
  );
}
