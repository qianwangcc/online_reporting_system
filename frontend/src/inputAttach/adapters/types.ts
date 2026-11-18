/**
 * Contract for a case input format (VCF, and later BAM / FASTQ / etc.).
 * Implement one adapter per `service.input` code from platform.yaml.
 */

import type {
  AcceptedInput,
  AttachProgress,
  InputMetadataField,
  ReadyFact,
  ReusableInput,
  UploadMode,
} from "../types";

export type InputFormatAdapter = {
  /** Matches platform service `input` / `input_kind`, e.g. vcf_single_sample. */
  code: string;
  /** Short product name for UI copy ("VCF", "BAM", …). */
  shortLabel: string;
  /** HTML file input accept attribute. */
  acceptAttr: string;
  /** Whether prior uploads of this format can be reused on a new case. */
  supportsReuse: boolean;
  /** Declared fields required for a new upload (empty if none). */
  metadataFields: InputMetadataField[];

  helpText(maxUploadMb: number): string;
  /** Return an error message to block upload, or null if OK. */
  precheckFile(file: File, maxUploadMb: number): string | null;
  /** Return an error if required metadata is missing/invalid, or null if OK. */
  validateMetadata(metadata: Record<string, string>): string | null;
  /** Lines shown after the server accepts the file. */
  readyFacts(accepted: AcceptedInput): ReadyFact[];
  /** Optional soft warning after accept (does not block start). */
  warnAfterAccept(accepted: AcceptedInput): string | null;
  /** How to render a reusable row in the select list. */
  reuseOptionLabel(item: ReusableInput): string;

  listReusable(): Promise<ReusableInput[]>;
  uploadNew(
    caseId: string,
    file: File,
    mode: UploadMode,
    metadata: Record<string, string>,
    onProgress?: (update: AttachProgress) => void,
  ): Promise<AcceptedInput>;
  reuse(
    caseId: string,
    sourceFileId: string,
    onProgress?: (update: AttachProgress) => void,
  ): Promise<AcceptedInput>;
};
