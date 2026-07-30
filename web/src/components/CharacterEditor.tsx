import { FormEvent, useEffect, useState } from "react";

import type { CharacterInput, CharacterSummary } from "../types";

type CharacterEditorProps = {
  character?: CharacterSummary;
  disabled: boolean;
  onCreate: (payload: CharacterInput) => Promise<void>;
  onDelete: (characterId: string) => Promise<void>;
  onUpdate: (
    characterId: string,
    payload: Partial<CharacterInput>,
  ) => Promise<void>;
};

const EMPTY_CHARACTER: CharacterInput = {
  name: "",
  profile: "",
  personality: "",
  speaking_style: "",
  boundaries: "不冒充真人，不提供危险建议，不诱导用户形成依赖。",
  welcome_description: "",
};

export function CharacterEditor({
  character,
  disabled,
  onCreate,
  onDelete,
  onUpdate,
}: CharacterEditorProps) {
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"create" | "edit">("create");
  const [draft, setDraft] = useState<CharacterInput>(EMPTY_CHARACTER);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (mode === "edit" && character?.is_editable) {
      setDraft(characterToInput(character));
    }
  }, [character, mode]);

  function openCreate() {
    setMode("create");
    setDraft(EMPTY_CHARACTER);
    setError(null);
    setOpen(true);
  }

  function openEdit() {
    if (!character?.is_editable) {
      return;
    }
    setMode("edit");
    setDraft(characterToInput(character));
    setError(null);
    setOpen(true);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const payload = {
        ...draft,
        welcome_description: draft.welcome_description?.trim() || null,
      };
      if (mode === "create") {
        await onCreate(payload);
      } else if (character) {
        await onUpdate(character.id, payload);
      }
      setOpen(false);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "角色保存失败");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete() {
    if (!character?.is_editable) {
      return;
    }
    if (
      !window.confirm(
        `确定删除“${character.name}”吗？该角色的全部会话和长期记忆也会被永久删除。`,
      )
    ) {
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onDelete(character.id);
      setOpen(false);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "角色删除失败");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className={`character-editor ${open ? "open" : ""}`}>
      <div className="character-editor-actions">
        <button disabled={disabled} onClick={openCreate} type="button">
          创建私人角色
        </button>
        <button
          disabled={disabled || !character?.is_editable}
          onClick={openEdit}
          type="button"
        >
          编辑当前角色
        </button>
      </div>

      {open ? (
        <form className="character-form" onSubmit={handleSubmit}>
          <div className="section-heading-row">
            <div>
              <h2>{mode === "create" ? "新角色" : "编辑角色"}</h2>
              <p>角色仅自己可见；边界会写入每次对话提示。</p>
            </div>
            <button
              className="text-button"
              disabled={saving}
              onClick={() => setOpen(false)}
              type="button"
            >
              收起
            </button>
          </div>
          <label>
            <span>角色名称</span>
            <input
              disabled={saving}
              maxLength={80}
              onChange={(event) => setDraft({ ...draft, name: event.target.value })}
              required
              value={draft.name}
            />
          </label>
          <label>
            <span>角色背景</span>
            <textarea
              disabled={saving}
              onChange={(event) => setDraft({ ...draft, profile: event.target.value })}
              required
              rows={3}
              value={draft.profile}
            />
          </label>
          <label>
            <span>性格</span>
            <textarea
              disabled={saving}
              onChange={(event) => setDraft({ ...draft, personality: event.target.value })}
              required
              rows={2}
              value={draft.personality}
            />
          </label>
          <label>
            <span>说话方式</span>
            <textarea
              disabled={saving}
              onChange={(event) =>
                setDraft({ ...draft, speaking_style: event.target.value })
              }
              required
              rows={2}
              value={draft.speaking_style}
            />
          </label>
          <label>
            <span>行为边界</span>
            <textarea
              disabled={saving}
              onChange={(event) => setDraft({ ...draft, boundaries: event.target.value })}
              required
              rows={2}
              value={draft.boundaries}
            />
          </label>
          <label>
            <span>欢迎语</span>
            <textarea
              disabled={saving}
              onChange={(event) =>
                setDraft({ ...draft, welcome_description: event.target.value })
              }
              rows={2}
              value={draft.welcome_description ?? ""}
            />
          </label>
          {error ? <div className="form-error" role="alert">{error}</div> : null}
          <div className="character-form-footer">
            {mode === "edit" ? (
              <button
                className="danger-button"
                disabled={saving}
                onClick={() => void handleDelete()}
                type="button"
              >
                删除角色
              </button>
            ) : <span />}
            <button className="primary-button" disabled={saving} type="submit">
              {saving ? "正在保存…" : "保存角色"}
            </button>
          </div>
        </form>
      ) : null}
    </section>
  );
}

function characterToInput(character: CharacterSummary): CharacterInput {
  return {
    name: character.name,
    profile: character.profile,
    personality: character.personality,
    speaking_style: character.speaking_style,
    boundaries: character.boundaries,
    welcome_description: character.welcome_description ?? "",
  };
}
