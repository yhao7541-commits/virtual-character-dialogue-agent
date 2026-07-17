import type { HarnessReport } from "../types";

export async function runHarness(suite: string): Promise<HarnessReport> {
  const response = await fetch("/api/harness/run", {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({ suite })
  });

  if (!response.ok) {
    throw new Error(await readErrorMessage(response));
  }

  return response.json() as Promise<HarnessReport>;
}

async function readErrorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string" && data.detail.trim()) {
      return data.detail;
    }
  } catch {
    // Fall through to generic message.
  }

  return `Harness request failed with HTTP ${response.status}`;
}

