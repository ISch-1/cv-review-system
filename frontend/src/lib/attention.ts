// One definition of "needs attention" and of where a position stands, used by every page.

import type { Candidate, PositionSummary } from "./types";
import { plural } from "./utils";

/** Why a position needs someone to act, in the words shown to users. Empty when nothing. */
export function attentionReasons(p: PositionSummary): string[] {
  const reasons: string[] = [];
  if (p.needs_attention > 0) reasons.push(`${plural(p.needs_attention, "document")} gave no report`);
  if (p.outdated > 0) reasons.push(`${plural(p.outdated, "report")} on an earlier template`);
  else if (p.mixed_versions) reasons.push("Reports use different template versions");
  return reasons;
}

export type Stage = "attention" | "preparing" | "ready" | "empty" | "open";

/** Where a position stands, most urgent first. */
export function stageOf(p: PositionSummary): Stage {
  if (attentionReasons(p).length) return "attention";
  if (p.in_progress > 0) return "preparing";
  if (p.candidates === 0) return "empty";
  if (p.ready === p.candidates) return "ready";
  return "open";
}

export const STAGE_ORDER: Stage[] = ["attention", "preparing", "open", "ready", "empty"];

export const STAGE_LABEL: Record<Stage, string> = {
  attention: "Needs attention",
  preparing: "Being prepared",
  open: "In progress",
  ready: "Ready to send",
  empty: "Waiting for CVs",
};

export const isBusy = (c: Candidate) => c.report?.status === "queued" || c.report?.status === "processing";

/** Candidates in the order a reviewer should look at them: problems first, done last. */
export function candidateRank(c: Candidate) {
  const s = c.report?.status;
  if (s === "failed" || s === "needs_attention") return 0;
  if (c.outdated) return 1;
  if (s === "ready" && c.report?.warnings.length) return 2;
  if (s === "queued" || s === "processing") return 3;
  if (s === "ready" && !c.report?.downloaded_at) return 4;
  if (s === "ready") return 5;
  return 6;
}
