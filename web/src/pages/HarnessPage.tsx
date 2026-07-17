import { useState } from "react";

import { runHarness } from "../api/harnessApi";
import { HarnessPanel } from "../components/HarnessPanel";
import type { HarnessReport } from "../types";

export default function HarnessPage() {
  const [report, setReport] = useState<HarnessReport | null>(null);

  async function handleRun() {
    const nextReport = await runHarness("all");
    setReport(nextReport);
    return nextReport;
  }

  return (
    <main className="harness-page">
      <HarnessPanel onRun={handleRun} report={report} />
    </main>
  );
}

