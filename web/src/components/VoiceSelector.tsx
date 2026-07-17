import type { VoiceProfile } from "../types";

type VoiceSelectorProps = {
  disabled?: boolean;
  onDelete?: (voiceId: string) => Promise<void>;
  onSelect: (voiceId: string) => void;
  selectedVoiceId: string;
  voices: VoiceProfile[];
};

export function VoiceSelector({
  disabled = false,
  onDelete,
  onSelect,
  selectedVoiceId,
  voices
}: VoiceSelectorProps) {
  const selectedVoice = voices.find((voice) => voice.id === selectedVoiceId);

  return (
    <div className="voice-selector">
      <label>
        <span>音色</span>
        <select
          disabled={disabled}
          onChange={(event) => onSelect(event.currentTarget.value)}
          value={selectedVoiceId}
        >
          <option value="">默认音色</option>
          {voices.map((voice) => (
            <option key={voice.id} value={voice.id}>
              {formatVoiceName(voice.display_name)}
            </option>
          ))}
        </select>
      </label>
      <div className="voice-synthesis-label">
        {selectedVoice ? "已选择授权音色，可用于本地语音合成。" : "本地合成语音"}
      </div>
      {selectedVoice && onDelete ? (
        <button disabled={disabled} onClick={() => void onDelete(selectedVoice.id)} type="button">
          删除音色
        </button>
      ) : null}
    </div>
  );
}

function formatVoiceName(displayName: string): string {
  return displayName.replace(/^Local voice/i, "本地音色");
}
