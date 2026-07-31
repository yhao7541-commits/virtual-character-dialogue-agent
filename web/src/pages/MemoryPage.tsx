import { useEffect, useState } from "react";

import { listCharacters } from "../api/characterApi";
import { CharacterSelector } from "../components/CharacterSelector";
import { MemoryPanel } from "../components/MemoryPanel";
import {
  getCharacterId,
  selectDefaultCharacter,
  setCharacterId,
  useCharacterId,
} from "../stores/characterStore";
import type { CharacterSummary } from "../types";

export default function MemoryPage() {
  const [characters, setCharacters] = useState<CharacterSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const selectedCharacterId = useCharacterId();

  useEffect(() => {
    let active = true;
    listCharacters()
      .then((loadedCharacters) => {
        if (!active) {
          return;
        }
        setCharacters(loadedCharacters);
        setCharacterId(selectDefaultCharacter(loadedCharacters, getCharacterId()));
      })
      .catch((caught) => {
        if (active) {
          setError(caught instanceof Error ? caught.message : "角色加载失败");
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
  }, []);

  const hasSelectedCharacter = characters.some(
    (character) => character.id === selectedCharacterId,
  );

  return (
    <main className="memory-page">
      <header className="memory-page-heading">
        <div>
          <span>长期记忆</span>
          <h1>记忆管理</h1>
          <p>按角色查看、修改或删除已经形成的记忆。</p>
        </div>
        <div className="privacy-status">
          <span aria-hidden="true" />
          仅当前账号可见
        </div>
      </header>

      <div className="memory-page-workspace">
        <CharacterSelector
          characters={characters}
          loading={loading}
          onSelect={setCharacterId}
          selectedId={selectedCharacterId}
        />
        {error ? <div className="error-banner" role="alert">{error}</div> : null}
        {!loading && hasSelectedCharacter ? (
          <MemoryPanel characterId={selectedCharacterId} refreshToken={0} />
        ) : null}
        {!loading && !error && !hasSelectedCharacter ? (
          <section className="memory-panel">
            <div className="memory-empty">暂无可管理的角色记忆</div>
          </section>
        ) : null}
      </div>
    </main>
  );
}
