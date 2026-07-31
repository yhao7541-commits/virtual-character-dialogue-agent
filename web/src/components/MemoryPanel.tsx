import { useEffect, useState } from "react";

import {
  deleteMemoryTopic,
  getMemoryTopic,
  listMemories,
  updateMemoryTopic,
} from "../api/memoryApi";
import type { MemoryTopic } from "../types";

type MemoryPanelProps = {
  characterId: string;
  refreshToken: number;
};

export function MemoryPanel({ characterId, refreshToken }: MemoryPanelProps) {
  const [topics, setTopics] = useState<MemoryTopic[]>([]);
  const [loading, setLoading] = useState(true);
  const [deletingPath, setDeletingPath] = useState<string | null>(null);
  const [editingPath, setEditingPath] = useState<string | null>(null);
  const [editDescription, setEditDescription] = useState("");
  const [editContent, setEditContent] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    listMemories(characterId)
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
  }, [characterId, refreshToken]);

  async function handleDelete(topicPath: string) {
    setDeletingPath(topicPath);
    setError(null);
    try {
      await deleteMemoryTopic(characterId, topicPath);
      setTopics((current) => current.filter((topic) => topic.path !== topicPath));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "记忆删除失败");
    } finally {
      setDeletingPath(null);
    }
  }

  async function handleStartEdit(topicPath: string) {
    setError(null);
    setEditingPath(topicPath);
    try {
      const topic = await getMemoryTopic(characterId, topicPath);
      setEditDescription(topic.description);
      setEditContent(topic.content);
    } catch (caught) {
      setEditingPath(null);
      setError(caught instanceof Error ? caught.message : "记忆详情加载失败");
    }
  }

  async function handleSave(topicPath: string) {
    setSaving(true);
    setError(null);
    try {
      const updated = await updateMemoryTopic(characterId, topicPath, {
        description: editDescription,
        content: editContent,
      });
      setTopics((current) =>
        current.map((topic) =>
          topic.path === topicPath
            ? { ...topic, description: updated.description, updated_at: updated.updated_at }
            : topic,
        ),
      );
      setEditingPath(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "记忆保存失败");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="memory-panel" aria-label="记忆主题">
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
              {editingPath === topic.path ? (
                <div className="memory-editor">
                  <label>
                    <span>记忆摘要</span>
                    <input
                      disabled={saving}
                      onChange={(event) => setEditDescription(event.target.value)}
                      value={editDescription}
                    />
                  </label>
                  <label>
                    <span>记忆内容</span>
                    <textarea
                      disabled={saving}
                      onChange={(event) => setEditContent(event.target.value)}
                      rows={5}
                      value={editContent}
                    />
                  </label>
                  <div>
                    <button
                      disabled={saving}
                      onClick={() => setEditingPath(null)}
                      type="button"
                    >
                      取消
                    </button>
                    <button
                      disabled={saving}
                      onClick={() => void handleSave(topic.path)}
                      type="button"
                    >
                      {saving ? "保存中…" : "保存"}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="memory-actions">
                  <button
                    disabled={Boolean(editingPath)}
                    onClick={() => void handleStartEdit(topic.path)}
                    type="button"
                  >
                    编辑
                  </button>
                  <button
                    aria-label={`删除记忆：${topic.name}`}
                    disabled={deletingPath === topic.path}
                    onClick={() => void handleDelete(topic.path)}
                    type="button"
                  >
                    删除
                  </button>
                </div>
              )}
            </li>
          ))}
        </ol>
      ) : null}
    </section>
  );
}
