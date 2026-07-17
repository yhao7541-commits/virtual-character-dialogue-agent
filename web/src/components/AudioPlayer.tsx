type AudioPlayerProps = {
  audioUrl: string | null;
};

export function AudioPlayer({ audioUrl }: AudioPlayerProps) {
  if (!audioUrl) {
    return null;
  }

  return (
    <section className="audio-player" aria-label="语音回复">
      <div>合成语音</div>
      <audio controls src={audioUrl}>
        当前环境无法播放语音。
      </audio>
    </section>
  );
}
