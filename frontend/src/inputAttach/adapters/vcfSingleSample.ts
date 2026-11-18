/**
 * Adapter for platform input kind `vcf_single_sample`.
 * Genome build + panel are required declared metadata (phase 1).
 */

import { ApiError, CaseRecord, api } from "../../api";
import { readJsonResponse, xhrSend } from "../transfer";
import type { AcceptedInput, AttachProgress, InputAttachCaps, ReusableInput, UploadMode } from "../types";
import type { InputFormatAdapter } from "./types";

const DEFAULT_BUILDS = ["hg18", "hg19", "hg38"];
const DEFAULT_PANELS = ["WGS", "WES", "CircleDNA"];

function fromCaseVcf(caseRecord: CaseRecord): AcceptedInput {
  const vcf = caseRecord.vcf;
  if (!vcf) {
    throw new ApiError(500, "The server did not confirm the VCF after upload.");
  }
  return {
    id: vcf.id,
    original_name: vcf.original_name,
    size_bytes: vcf.size_bytes,
    facts: {
      sample_name: vcf.sample_name || "",
      genome_build: vcf.genome_build || "",
      panel: vcf.panel || "",
    },
  };
}

async function uploadProxy(
  caseId: string,
  file: File,
  metadata: Record<string, string>,
  onProgress?: (update: AttachProgress) => void,
): Promise<AcceptedInput> {
  onProgress?.({ phase: "uploading", ratio: 0 });
  const body = new FormData();
  body.append("upload", file);
  body.append("genome_build", metadata.genome_build || "");
  body.append("panel", metadata.panel || "");
  const result = await xhrSend({
    method: "POST",
    url: `/api/cases/${caseId}/vcf`,
    body,
    credentials: "include",
    onUploadProgress: (loaded, total) => {
      if (total > 0) onProgress?.({ phase: "uploading", ratio: Math.min(0.99, loaded / total) });
      else onProgress?.({ phase: "uploading", ratio: null });
    },
  });
  onProgress?.({ phase: "validating", ratio: null });
  const caseRecord = await readJsonResponse<CaseRecord>(result.status, result.bodyText);
  return fromCaseVcf(caseRecord);
}

async function uploadPresigned(
  caseId: string,
  file: File,
  metadata: Record<string, string>,
  onProgress?: (update: AttachProgress) => void,
): Promise<AcceptedInput> {
  onProgress?.({ phase: "uploading", ratio: 0 });
  const ticket = await api<{ ticket: string; upload_url: string }>(`/api/cases/${caseId}/uploads`, {
    method: "POST",
  });
  const local = ticket.upload_url.startsWith("/");
  const put = await xhrSend({
    method: "PUT",
    url: ticket.upload_url,
    body: file,
    credentials: local ? "include" : "omit",
    onUploadProgress: (loaded, total) => {
      if (total > 0) onProgress?.({ phase: "uploading", ratio: Math.min(0.99, loaded / total) });
      else onProgress?.({ phase: "uploading", ratio: null });
    },
  });
  if (put.status < 200 || put.status >= 300) {
    throw new ApiError(put.status, "The file did not upload.");
  }
  onProgress?.({ phase: "validating", ratio: null });
  const caseRecord = await api<CaseRecord>(`/api/cases/${caseId}/uploads/complete`, {
    method: "POST",
    body: JSON.stringify({
      ticket: ticket.ticket,
      original_name: file.name,
      genome_build: metadata.genome_build || "",
      panel: metadata.panel || "",
    }),
  });
  return fromCaseVcf(caseRecord);
}

export type VcfAdapterOptions = {
  genome_builds?: string[];
  panels?: string[];
};

export function createVcfSingleSampleAdapter(options: VcfAdapterOptions = {}): InputFormatAdapter {
  const builds = options.genome_builds?.length ? options.genome_builds : DEFAULT_BUILDS;
  const panels = options.panels?.length ? options.panels : DEFAULT_PANELS;

  return {
    code: "vcf_single_sample",
    shortLabel: "VCF",
    acceptAttr: ".vcf,.gz,text/plain",
    supportsReuse: true,
    metadataFields: [
      {
        code: "genome_build",
        label: "Genome version",
        required: true,
        options: builds.map((value) => ({ value, label: value })),
        help: "Reference build used when the VCF was produced.",
      },
      {
        code: "panel",
        label: "VCF panel",
        required: true,
        options: panels.map((value) => ({ value, label: value })),
        help: "Only WGS, WES, and CircleDNA are accepted in this demo.",
      },
    ],

    helpText(maxUploadMb) {
      return `Single-sample VCF (.vcf or .vcf.gz), up to ${maxUploadMb} MB`;
    },

    precheckFile(file, maxUploadMb) {
      const maxBytes = maxUploadMb * 1024 * 1024;
      if (file.size > maxBytes) {
        return `This file is larger than the ${maxUploadMb} MB upload limit.`;
      }
      const name = file.name.toLowerCase();
      if (!name.endsWith(".vcf") && !name.endsWith(".vcf.gz") && !name.endsWith(".gz")) {
        return "Choose a .vcf or .vcf.gz file.";
      }
      return null;
    },

    validateMetadata(metadata) {
      if (!builds.includes((metadata.genome_build || "").trim())) {
        return `Choose a genome version (${builds.join(", ")}).`;
      }
      if (!panels.includes((metadata.panel || "").trim())) {
        return `Choose a VCF panel (${panels.join(", ")}).`;
      }
      return null;
    },

    readyFacts(accepted) {
      return [
        { label: "File", value: accepted.original_name, emphasize: true },
        { label: "Size", value: formatBytes(accepted.size_bytes) },
        {
          label: "Sample",
          value: accepted.facts.sample_name || "unknown",
          emphasize: true,
        },
        {
          label: "Genome",
          value: accepted.facts.genome_build || "not set",
          emphasize: true,
        },
        {
          label: "Panel",
          value: accepted.facts.panel || "not set",
          emphasize: true,
        },
      ];
    },

    warnAfterAccept(accepted) {
      const sample = (accepted.facts.sample_name || "").trim();
      if (!sample || sample.toLowerCase() === "unknown") {
        return "Sample name could not be read clearly. Confirm this is the intended single-sample VCF.";
      }
      return null;
    },

    reuseOptionLabel(item) {
      const sample = item.facts.sample_name || "unknown";
      const build = item.facts.genome_build || "?";
      const panel = item.facts.panel || "?";
      return `${item.original_name} · ${build} · ${panel} · sample ${sample} · from ${item.case_label}`;
    },

    async listReusable() {
      const body = await api<{
        vcfs: {
          id: string;
          case_id: string;
          case_label: string;
          original_name: string;
          sample_name: string;
          genome_build?: string;
          panel?: string;
          size_bytes: number;
          created_at: string;
        }[];
      }>("/api/vcfs");
      return body.vcfs.map(
        (item): ReusableInput => ({
          id: item.id,
          case_id: item.case_id,
          case_label: item.case_label,
          original_name: item.original_name,
          size_bytes: item.size_bytes,
          created_at: item.created_at,
          facts: {
            sample_name: item.sample_name || "",
            genome_build: item.genome_build || "",
            panel: item.panel || "",
          },
        }),
      );
    },

    async uploadNew(caseId, file, mode: UploadMode, metadata, onProgress) {
      if (mode === "presigned") return uploadPresigned(caseId, file, metadata, onProgress);
      return uploadProxy(caseId, file, metadata, onProgress);
    },

    async reuse(caseId, sourceFileId, onProgress) {
      onProgress?.({ phase: "validating", ratio: null });
      const caseRecord = await api<CaseRecord>(`/api/cases/${caseId}/vcf/reuse`, {
        method: "POST",
        body: JSON.stringify({ source_file_id: sourceFileId }),
      });
      return fromCaseVcf(caseRecord);
    },
  };
}

/** Default adapter when caps are not yet loaded. */
export const vcfSingleSampleAdapter = createVcfSingleSampleAdapter();

export function vcfAdapterFromCaps(caps?: InputAttachCaps): InputFormatAdapter {
  return createVcfSingleSampleAdapter(caps?.vcf);
}

function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}
