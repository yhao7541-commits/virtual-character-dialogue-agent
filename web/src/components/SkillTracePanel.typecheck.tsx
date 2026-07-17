import type { ReactElement } from "react";

import { useTrace, getTrace, setTrace } from "../stores/traceStore";
import type { SkillTraceItem } from "../types";
import { SkillTracePanel } from "./SkillTracePanel";

const sampleTrace: SkillTraceItem[] = [
  {
    skill: "character.get_profile",
    status: "ok",
    latency_ms: 3,
    summary: { output_keys: ["name", "profile"] }
  }
];

setTrace(sampleTrace);

const storedTrace: SkillTraceItem[] = getTrace();
const useTraceHook: () => SkillTraceItem[] = useTrace;
const renderedPanel: ReactElement = <SkillTracePanel trace={storedTrace} />;

void useTraceHook;
void renderedPanel;
