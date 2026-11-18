/**
 * Format-agnostic attach / check types.
 * Concrete formats (VCF today, BAM/FASTQ later) plug in via InputFormatAdapter.
 */

export type InputSource = "upload" | "reuse";

/** Stages for the attach pipeline. Parent may add "queuing" around job start. */
export type InputStage = "idle" | "uploading" | "validating" | "ready" | "failed";

/** Server-accepted input artifact, with format-specific facts for the Ready panel. */
export type AcceptedInput = {
  id: string;
  original_name: string;
  size_bytes: number;
  /** e.g. { sample_name, genome_build, panel } for VCF; other formats add their own keys. */
  facts: Record<string, string>;
};

export type ReusableInput = {
  id: string;
  case_id: string;
  case_label: string;
  original_name: string;
  size_bytes: number;
  created_at: string;
  facts: Record<string, string>;
};

/** Declared metadata field collected before/with upload (genome, panel, …). */
export type InputMetadataField = {
  code: string;
  label: string;
  required: boolean;
  options: { value: string; label: string }[];
  help?: string;
};

export type InputAttachmentStatus = {
  stage: InputStage;
  /** 0–100 while uploading when the browser reports progress; null = indeterminate. */
  progress: number | null;
  source: InputSource;
  selectedFile: File | null;
  reuseFileId: string | null;
  /** User-declared metadata for a new upload (reuse copies facts from the source file). */
  metadata: Record<string, string>;
  /** Case created for this attach attempt; kept so a failed check can retry. */
  caseId: string | null;
  accepted: AcceptedInput | null;
  error: string | null;
};

export type UploadMode = string;

export type AttachProgress = {
  phase: "uploading" | "validating";
  /** Fraction 0–1 when known. */
  ratio: number | null;
};

export type ReadyFact = {
  label: string;
  value: string;
  emphasize?: boolean;
};

/** Caps from /api/auth/me used to build adapters. */
export type InputAttachCaps = {
  vcf?: {
    genome_builds: string[];
    panels: string[];
  };
};
