type VoiceConsentProps = {
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
};

export function VoiceConsent({ checked, disabled = false, onChange }: VoiceConsentProps) {
  return (
    <label className="voice-consent">
      <input
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.currentTarget.checked)}
        type="checkbox"
      />
      <span>我确认已获得授权，可将这些样本用于本地语音合成。</span>
    </label>
  );
}
