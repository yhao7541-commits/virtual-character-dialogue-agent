import { useEffect, useState, type FormEvent } from "react";

import { updateCompanionProfile } from "../api/companionApi";
import { setAuthUser } from "../stores/authStore";
import type { AuthUser } from "../types";
import {
  normalizeCompanionName,
  validateCompanionName
} from "../utils/companionName";

type CompanionNameEditorProps = {
  user: AuthUser;
  onSaved: (user: AuthUser) => void;
};

export function CompanionNameEditor({ user, onSaved }: CompanionNameEditorProps) {
  const currentName = user.companion_name ?? "";
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(currentName);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!editing) setName(currentName);
  }, [currentName, editing]);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const validationError = validateCompanionName(name);
    if (validationError) {
      setError(validationError);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const updated = await updateCompanionProfile({
        companion_name: normalizeCompanionName(name)
      });
      setAuthUser(updated);
      onSaved(updated);
      setEditing(false);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "名字暂时无法保存，请重试。");
    } finally {
      setSaving(false);
    }
  }

  if (!editing) {
    return (
      <div className="companion-name-heading">
        <h1>{currentName}</h1>
        <button
          aria-label="修改角色名字"
          className="companion-name-heading__edit"
          onClick={() => {
            setName(currentName);
            setError(null);
            setEditing(true);
          }}
          type="button"
        >
          修改
        </button>
      </div>
    );
  }

  return (
    <form className="companion-name-editor" onSubmit={save}>
      <label>
        <span className="visually-hidden">角色名字</span>
        <input
          aria-invalid={error ? "true" : undefined}
          autoFocus
          maxLength={40}
          onChange={(event) => setName(event.target.value)}
          value={name}
        />
      </label>
      <button disabled={saving} type="submit">
        {saving ? "保存中…" : "保存名字"}
      </button>
      <button
        disabled={saving}
        onClick={() => {
          setName(currentName);
          setError(null);
          setEditing(false);
        }}
        type="button"
      >
        取消
      </button>
      {error ? <p className="field-error" role="alert">{error}</p> : null}
    </form>
  );
}
