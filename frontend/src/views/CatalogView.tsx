import { useEffect, useState } from "react";
import { getJSON } from "../api.ts";
import type { CatalogText, DatasetInfo, SchemaResponse } from "../types.ts";
import { isSchemaOk } from "../types.ts";

export default function CatalogView() {
  const [datasets, setDatasets] = useState<DatasetInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [schema, setSchema] = useState<SchemaResponse | null>(null);
  const [schemaLoading, setSchemaLoading] = useState(false);
  const [catalogText, setCatalogText] = useState("");
  const [showCatalog, setShowCatalog] = useState(false);

  useEffect(() => {
    getJSON<DatasetInfo[]>("/api/datasets")
      .then(setDatasets)
      .catch((e) => setError(String(e)));
    getJSON<CatalogText>("/api/catalog")
      .then((d) => setCatalogText(d.text))
      .catch(() => {});
  }, []);

  async function openSchema(name: string) {
    if (selected === name) {
      setSelected(null);
      setSchema(null);
      return;
    }
    setSelected(name);
    setSchema(null);
    setSchemaLoading(true);
    try {
      setSchema(await getJSON<SchemaResponse>(`/api/datasets/${name}/schema`));
    } catch (e) {
      setSchema({ error: String(e) });
    } finally {
      setSchemaLoading(false);
    }
  }

  if (error) return <div className="answer error">오류: {error}</div>;
  if (!datasets) return <p className="meta">불러오는 중…</p>;

  return (
    <section>
      {catalogText && (
        <div className="catalog-toggle">
          <button className="chip" onClick={() => setShowCatalog((v) => !v)}>
            {showCatalog ? "카탈로그 텍스트 접기" : "카탈로그 텍스트 보기"}
          </button>
          {showCatalog && <pre className="catalog-text">{catalogText}</pre>}
        </div>
      )}

      <div className="cards">
        {datasets.map((d) => (
          <div key={d.name} className="card">
            <div className="card-head" onClick={() => void openSchema(d.name)}>
              <div>
                <span className="card-title">{d.title}</span>
                <span className="card-name">{d.name}</span>
              </div>
              <span className={d.loaded ? "pill on" : "pill off"}>
                {d.loaded ? "loaded" : "empty"}
              </span>
            </div>
            <p className="card-desc">{d.description}</p>

            {selected === d.name && (
              <div className="schema">
                {schemaLoading && <p className="meta">스키마 로딩…</p>}
                {schema && !isSchemaOk(schema) && (
                  <p className="meta err-text">{schema.error}</p>
                )}
                {schema && isSchemaOk(schema) && (
                  <table>
                    <thead>
                      <tr>
                        <th>컬럼</th>
                        <th>타입</th>
                        <th>설명</th>
                      </tr>
                    </thead>
                    <tbody>
                      {schema.columns.map((c) => (
                        <tr key={c.name}>
                          <td className="mono">{c.name}</td>
                          <td className="mono">{c.type}</td>
                          <td>{c.description}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
