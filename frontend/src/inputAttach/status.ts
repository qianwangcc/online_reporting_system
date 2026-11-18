/** Pure helpers for labels and gating — easy to tweak without React. */

import type { InputAttachmentStatus, InputStage } from "./types";

export function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

export function stageLabel(stage: InputStage, shortLabel: string): string {
  switch (stage) {
    case "idle":
      return `Waiting for ${shortLabel}`;
    case "uploading":
      return `Uploading ${shortLabel}…`;
    case "validating":
      return `Checking ${shortLabel}…`;
    case "ready":
      return `${shortLabel} accepted`;
    case "failed":
      return `${shortLabel} check failed`;
    default:
      return stage;
  }
}

export function isBusy(status: InputAttachmentStatus): boolean {
  return status.stage === "uploading" || status.stage === "validating";
}

/** Parent should only queue a job when this is true. */
export function canStartRun(status: InputAttachmentStatus): boolean {
  return status.stage === "ready" && Boolean(status.caseId && status.accepted);
}

export function initialStatus(source: InputAttachmentStatus["source"] = "upload"): InputAttachmentStatus {
  return {
    stage: "idle",
    progress: null,
    source,
    selectedFile: null,
    reuseFileId: null,
    metadata: {},
    caseId: null,
    accepted: null,
    error: null,
  };
}
