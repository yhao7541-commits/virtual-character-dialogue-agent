import type { RagChunk } from "../types";

type RagContextPanelProps = {
  chunks: RagChunk[];
};

export function RagContextPanel({ chunks }: RagContextPanelProps) {
  return (
    <aside className="rag-panel debug-panel" aria-label="知识来源">
      <div className="rag-panel-header">
        <div>
          <h2>来源</h2>
          <p>本轮对话引用的知识片段</p>
        </div>
        <span>{chunks.length}</span>
      </div>

      {chunks.length === 0 ? (
        <div className="rag-empty debug-empty">
          <span aria-hidden="true" />
          <strong>暂无引用来源</strong>
          <p>对话中使用的知识或文档会显示在这里</p>
        </div>
      ) : (
        <ol className="rag-list">
          {chunks.map((chunk, index) => (
            <li className="rag-item" key={`${chunk.source ?? "source"}-${index}`}>
              <div className="rag-item-main">
                <span className="rag-source">{chunk.source || "未知来源"}</span>
                {typeof chunk.score === "number" ? (
                  <span className="rag-score">{chunk.score.toFixed(2)}</span>
                ) : null}
              </div>
              <p>{chunk.content}</p>
            </li>
          ))}
        </ol>
      )}
    </aside>
  );
}
