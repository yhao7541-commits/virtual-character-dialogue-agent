import { useEffect, useState } from "react";

import { deleteMemoryTopic, listMemories } from "../api/memoryApi";
import type { MemoryTopic } from "../types";

type MemoryPanelProps = {
  userId: string;
  characterId: string;
  refreshToken: number;
};

export function MemoryPanel({ userId, characterId, refreshToken }: MemoryPanelProps) {
  const [topics, setTopics] = useState<MemoryTopic[]>([]);
  const [loading, setLoading] = useState(true);
  const [deletingPath, setDeletingPath] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    listMemories(userId, characterId)
      .then((loadedTopics) => {
        if (active) {
          setTopics(loadedTopics);
        }
      })
      .catch((caught) => {
        if (active) {
          setError(caught instanceof Error ? caught.message : "记忆加载失败");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [userId, characterId, refreshToken]);

  async function handleDelete(topicPath: string) {
    setDeletingPath(topicPath);
    setError(null);
    try {
      await deleteMemoryTopic(userId, characterId, topicPath);
      setTopics((current) => current.filter((topic) => topic.path !== topicPath));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "记忆删除失败");
    } finally {
      setDeletingPath(null);
    }
  }

  return (
    <aside className="memory-panel" aria-label="记忆主题">
      <div className="memory-panel-header">
        <h2>记忆</h2>
        <span>{topics.length}</span>
      </div>

      {loading ? <div className="memory-empty">正在加载记忆</div> : null}
      {!loading && topics.length === 0 ? <div className="memory-empty">暂无记忆</div> : null}
      {error ? <div className="memory-error">{error}</div> : null}

      {topics.length > 0 ? (
        <ol className="memory-list">
          {topics.map((topic) => (
            <li className="memory-item" key={topic.path}>
              <div className="memory-item-main">
                <span className="memory-name">{topic.name}</span>
                <span className="memory-priority">P{topic.priority}</span>
              </div>
              <p>{topic.description}</p>
              <div className="memory-keywords">{topic.keywords.join(" / ")}</div>
              <button
                aria-label={`删除记忆：${topic.name}`}
                disabled={deletingPath === topic.path}
                onClick={() => void handleDelete(topic.path)}
                type="button"
              >
                删除
              </button>
            </li>
          ))}
        </ol>
      ) : null}
    </aside>
  );
}
