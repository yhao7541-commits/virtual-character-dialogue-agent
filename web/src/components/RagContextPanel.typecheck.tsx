import type { ReactElement } from "react";

import type { RagChunk } from "../types";
import { RagContextPanel } from "./RagContextPanel";

const sampleChunks: RagChunk[] = [
  {
    content: "角色资料片段",
    source: "profile.md",
    score: 0.88,
    metadata: { section: "background" }
  }
];

const emptyPanel: ReactElement = <RagContextPanel chunks={[]} />;
const filledPanel: ReactElement = <RagContextPanel chunks={sampleChunks} />;

void emptyPanel;
void filledPanel;

