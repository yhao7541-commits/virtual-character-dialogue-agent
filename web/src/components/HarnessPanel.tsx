import { useState } from "react";

import type { HarnessReport } from "../types";

type HarnessPanelProps = {
  report: HarnessReport | null;
  onRun: () => Promise<HarnessReport>;
};

export function HarnessPanel({ report, onRun }: HarnessPanelProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleRun() {
    setLoading(true);
    setError(null);
    try {
      await onRun();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "评测运行失败");
    } finally {
      setLoading(false);
    }
  }

  const scores = report?.report.scores ?? {};

  return (
    <section className="harness-panel">
      <div className="harness-panel-header">
        <h2>评测</h2>
        <button disabled={loading} onClick={() => void handleRun()} type="button">
          {loading ? "运行中" : "运行"}
        </button>
      </div>

      {error ? <div className="harness-error">{error}</div> : null}
      {report ? (
        <div className="harness-report">
          <div className="harness-score">{Math.round(report.score * 100)}%</div>
          <dl>
            {Object.entries(scores).map(([name, score]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{Math.round(score * 100)}%</dd>
              </div>
            ))}
          </dl>
          {report.failed_cases.length > 0 ? (
            <ul>
              {report.failed_cases.map((caseId) => (
                <li key={caseId}>{caseId}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : (
        <div className="harness-empty">暂无报告</div>
      )}
    </section>
  );
}
