import { ChangeEvent, useRef, useState } from "react";

type VoiceRecorderProps = {
  disabled: boolean;
  onAudioSubmit: (file: File) => Promise<void>;
};

export function VoiceRecorder({ disabled, onAudioSubmit }: VoiceRecorderProps) {
  const [recording, setRecording] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);

  async function submitFile(file: File) {
    if (disabled || busy) {
      return;
    }

    setBusy(true);
    setError(null);
    try {
      await onAudioSubmit(file);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "语音上传失败");
    } finally {
      setBusy(false);
    }
  }

  async function startRecording() {
    if (
      disabled ||
      busy ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      setError("当前环境无法录音");
      return;
    }

    setError(null);
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const recorder = new MediaRecorder(stream);
    chunksRef.current = [];
    recorderRef.current = recorder;
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) {
        chunksRef.current.push(event.data);
      }
    };
    recorder.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      setRecording(false);
      const blob = new Blob(chunksRef.current, {
        type: recorder.mimeType || "audio/webm"
      });
      const file = new File([blob], `recording-${Date.now()}.webm`, {
        type: blob.type
      });
      void submitFile(file);
    };
    recorder.start();
    setRecording(true);
  }

  function stopRecording() {
    if (recorderRef.current && recording) {
      recorderRef.current.stop();
    }
  }

  function handleUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (file) {
      void submitFile(file);
    }
  }

  return (
    <section className="voice-panel" aria-label="语音输入">
      <div className="voice-toolbar-label">语音工具</div>
      <div className="voice-actions">
        <button disabled={disabled || busy || recording} onClick={() => void startRecording()} type="button">
          开始录音
        </button>
        <button disabled={disabled || busy || !recording} onClick={stopRecording} type="button">
          停止
        </button>
        <label className={`voice-upload ${disabled || busy ? "voice-upload-disabled" : ""}`}>
          上传音频
          <input
            accept="audio/*"
            disabled={disabled || busy}
            onChange={handleUpload}
            type="file"
          />
        </label>
      </div>
      {error ? <div className="voice-error">{error}</div> : null}
    </section>
  );
}
