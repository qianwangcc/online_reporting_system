/**
 * Case input attach / check module (format-agnostic).
 *
 * Layout:
 *   types.ts, status.ts, transfer.ts, useInputAttachment.ts, InputAttachPanel.tsx
 *   adapters/          — one file per platform `input` kind
 *   adapters/registry  — lookup by service.input; register new formats here
 *
 * To add a format later:
 *   1. Implement InputFormatAdapter (see adapters/vcfSingleSample.ts)
 *   2. Register it in adapters/registry.ts
 *   3. Point the service `input` in platform.yaml at the new code
 */

export type {
  AcceptedInput,
  AttachProgress,
  InputAttachCaps,
  InputAttachmentStatus,
  InputMetadataField,
  InputSource,
  InputStage,
  ReadyFact,
  ReusableInput,
  UploadMode,
} from "./types";
export type { InputFormatAdapter } from "./adapters/types";
export { adapterForInput, registerInputAdapter } from "./adapters/registry";
export { createVcfSingleSampleAdapter, vcfSingleSampleAdapter } from "./adapters/vcfSingleSample";
export { canStartRun, formatBytes, isBusy, stageLabel } from "./status";
export { InputAttachPanel } from "./InputAttachPanel";
export { useInputAttachment } from "./useInputAttachment";
export type { EnsureAttachedResult, UseInputAttachmentOptions } from "./useInputAttachment";
