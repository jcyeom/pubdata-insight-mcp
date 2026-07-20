// API response types — the single source of truth mirroring the FastAPI backend.
// When the backend changes shape, update here first. Each type notes its source.

// GET /api/health  ← web/app.py:health
export interface Health {
  status: string;
  model: string;
  ollama: string;
}

// GET /api/datasets  ← catalog.py:list_datasets
export interface DatasetInfo {
  name: string;
  title: string;
  description: string;
  loaded: boolean;
}

// GET /api/datasets/{table}/schema  ← catalog.py:describe_schema
export interface SchemaColumn {
  name: string;
  type: string;
  description: string;
}
export interface SchemaOk {
  table: string;
  columns: SchemaColumn[];
}
export interface ApiError {
  error: string;
}
export type SchemaResponse = SchemaOk | ApiError;

export function isSchemaOk(res: SchemaResponse): res is SchemaOk {
  return "columns" in res;
}

// GET /api/catalog  ← web/app.py:catalog_text
export interface CatalogText {
  text: string;
}

// POST /api/ask  ← host/agent.py:run (trace entry = agent.py entry dict)
export interface TraceEntry {
  step: number;
  tool: string;
  args: Record<string, unknown>;
  error: boolean;
  result_preview: string;
  elapsed_ms: number;
}
export interface AskResult {
  answer: string;
  model: string;
  tools: string[];
  steps: number;
  elapsed_ms: number;
  trace: TraceEntry[];
}

// GET /api/eval  ← web/app.py:eval_report (eval/run.py report schema)
export interface EvalCase {
  id: string;
  passed: boolean;
  missing_values: string[];
  missing_tools: string[];
  had_error: boolean;
  tools_called: string[];
  elapsed_ms: number | null;
  answer: string;
}
export interface EvalReport {
  available: true;
  model: string;
  passed: number;
  total: number;
  cases: EvalCase[];
}
export interface EvalUnavailable {
  available: false;
}
export type EvalResponse = EvalReport | EvalUnavailable;
