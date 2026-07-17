import type { ReactElement } from "react";

import { runHarness } from "../api/harnessApi";
import { HarnessPanel } from "./HarnessPanel";
import type { HarnessReport } from "../types";

const report: HarnessReport = {
  run_id: "harness_001",
  suite_name: "all",
  score: 0.8,
  report: {
    scores: { memory: 0.8 },
    failed_cases: ["memory:memory_001"]
  },
  failed_cases: ["memory:memory_001"]
};

const renderedPanel: ReactElement = <HarnessPanel onRun={() => runHarness("all")} report={report} />;

void renderedPanel;

