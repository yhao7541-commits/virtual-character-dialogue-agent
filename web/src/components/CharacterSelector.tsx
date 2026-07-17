import type { CharacterSummary } from "../types";

type CharacterSelectorProps = {
  characters: CharacterSummary[];
  selectedId: string;
  loading: boolean;
  onSelect: (characterId: string) => void;
};

export function CharacterSelector({
  characters,
  selectedId,
  loading,
  onSelect
}: CharacterSelectorProps) {
  return (
    <aside className="character-panel" aria-label="角色选择">
      <label htmlFor="character-select">角色</label>
      <select
        disabled={loading || characters.length === 0}
        id="character-select"
        onChange={(event) => onSelect(event.target.value)}
        value={selectedId}
      >
      {characters.map((character) => (
          <option key={character.id} value={character.id}>
            {character.name}
          </option>
        ))}
      </select>
    </aside>
  );
}
