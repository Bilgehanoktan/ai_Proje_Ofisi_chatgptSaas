import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const triageTsPath = path.resolve(__dirname, "../src/lib/atrium/triage.ts");

/**
 * Lightweight zero-dependency loader so `node --test` runs directly on
 * Node 18/20/22 without needing ts-node, jest, or vitest installed.
 */
async function loadTriageModule() {
  const tsSource = fs.readFileSync(triageTsPath, "utf8");
  const jsSource = tsSource
    .replace(/export\s+type\s+[\s\S]*?;\n/g, "")
    .replace(/export\s+interface\s+\w+\s*\{[\s\S]*?\}\n/g, "")
    .replace(/:\s*Record<[^>]+>/g, "")
    .replace(/<T extends AtriumAgentState>/g, "")
    .replace(/\(\s*agents:\s*readonly\s+T\[\]\s*\):\s*T\[\]/g, "(agents)")
    .replace(/\(\s*agents:\s*readonly\s+AtriumAgentState\[\]\s*\):\s*AtriumTriageCounts/g, "(agents)")
    .replace(/\(\s*agent:\s*AtriumAgentState\s*\):\s*(?:TriageBucket|string)/g, "(agent)")
    .replace(
      /\(\s*baseTitle:\s*string,\s*counts:\s*AtriumTriageCounts,\s*redacted\s*=\s*false\s*\):\s*string/g,
      "(baseTitle, counts, redacted = false)"
    );

  const tmpPath = path.resolve(__dirname, ".triage_test_runtime.mjs");
  fs.writeFileSync(tmpPath, jsSource, "utf8");
  try {
    return await import(`${pathToFileURL(tmpPath).href}?t=${Date.now()}`);
  } finally {
    fs.unlinkSync(tmpPath);
  }
}

test("sortAgentsActionFirst orders Needs you -> Working -> Finished with NO_PROGRESS priority", async () => {
  const { sortAgentsActionFirst } = await loadTriageModule();
  const input = [
    { agent_id: "fin-1", status: "finished", kernel_accepted: true, idle_seconds: 10 },
    { agent_id: "work-fast", status: "running", idle_seconds: 5 },
    { agent_id: "need-approval", status: "waiting_approval", idle_seconds: 30 },
    { agent_id: "stalled-tool", status: "running", no_progress: true, idle_seconds: 320 },
    { agent_id: "work-slow", status: "thinking", idle_seconds: 90 },
  ];

  const sorted = sortAgentsActionFirst(input);
  assert.deepEqual(
    sorted.map((a) => a.agent_id),
    ["stalled-tool", "need-approval", "work-slow", "work-fast", "fin-1"]
  );
});

test("RES-01 visual status label distinguishes visual done from Kernel ACCEPTED", async () => {
  const { getVisualStatusLabel } = await loadTriageModule();
  const visualDone = { agent_id: "a1", status: "finished", kernel_accepted: false };
  const kernelAccepted = { agent_id: "a2", status: "finished", kernel_accepted: true };
  const stalled = { agent_id: "a3", status: "running", no_progress: true };

  assert.match(getVisualStatusLabel(visualDone), /Kernel Onayı Bekliyor/);
  assert.match(getVisualStatusLabel(kernelAccepted), /ACCEPTED/);
  assert.match(getVisualStatusLabel(stalled), /NO_PROGRESS/);
});

test("formatAtriumTabTitle renders Needs you count, stall warning, and redacted tag", async () => {
  const { computeTriageCounts, formatAtriumTabTitle } = await loadTriageModule();
  const countsNeeds = computeTriageCounts([
    { agent_id: "a1", status: "waiting_approval" },
    { agent_id: "a2", status: "blocked" },
    { agent_id: "a3", status: "running" },
  ]);
  assert.equal(
    formatAtriumTabTitle("AI Company OS — Atrium", countsNeeds, false),
    "(2!) AI Company OS — Atrium"
  );
  assert.equal(
    formatAtriumTabTitle("AI Company OS — Atrium", countsNeeds, true),
    "(2!) [GİZLİ] AI Company OS — Atrium"
  );

  const countsClean = computeTriageCounts([
    { agent_id: "a4", status: "running" },
    { agent_id: "a5", status: "finished", kernel_accepted: true },
  ]);
  assert.equal(
    formatAtriumTabTitle("AI Company OS — Atrium", countsClean, false),
    "AI Company OS — Atrium"
  );
});
