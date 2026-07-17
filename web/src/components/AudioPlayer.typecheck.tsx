import type { ReactElement } from "react";

import { AudioPlayer } from "./AudioPlayer";

const emptyPlayer: ReactElement = <AudioPlayer audioUrl={null} />;
const loadedPlayer: ReactElement = <AudioPlayer audioUrl="/api/voice-audio/reply.wav" />;

void emptyPlayer;
void loadedPlayer;
