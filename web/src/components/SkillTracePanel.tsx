import type { SkillTraceItem } from "../types";

type SkillTracePanelProps = {
  trace: SkillTraceItem[];
};

export function SkillTracePanel({ trace }: SkillTracePanelProps) {
  return (
    <aside className="trace-panel debug-panel" aria-label="执行链路">
      <div className="trace-panel-header">
        <div>
          <h2>链路</h2>
          <p>智能体技能和工具执行过程</p>
        </div>
        <span>{trace.length}</span>
      </div>

      {trace.length === 0 ? (
        <div className="trace-empty debug-empty">
          <span aria-hidden="true" />
          <strong>暂无执行链路</strong>
          <p>智能体的执行步骤会显示在这里</p>
        </div>
      ) : (
        <ol className="trace-list">
          {trace.map((item, index) => (
            <li className="trace-item" key={`${item.skill}-${index}`}>
              <div className="trace-item-main">
                <span className="trace-skill">{item.skill}</span>
                <span className={`trace-status trace-status-${item.status}`}>
                  {formatStatus(item.status)}
                </span>
              </div>
              <div className="trace-meta">{item.latency_ms} 毫秒</div>
              <pre className="trace-summary">{formatSummary(item.summary)}</pre>
              {item.error ? <div className="trace-error">{item.error}</div> : null}
            </li>
          ))}
        </ol>
      )}
    </aside>
  );
}

function formatStatus(status: SkillTraceItem["status"]) {
  if (status === "ok") {
    return "完成";
  }
  if (status === "error") {
    return "错误";
  }
  return "跳过";
}

function formatSummary(summary: SkillTraceItem["summary"]) {
  if (!summary || Object.keys(summary).length === 0) {
    return "{}";
  }

  return JSON.stringify(summary, null, 2);
}
