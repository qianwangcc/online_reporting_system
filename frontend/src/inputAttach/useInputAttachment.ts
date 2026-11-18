/**
 * State machine for attaching case input (any format via InputFormatAdapter).
 * Keeps caseId after create so a failed check can retry on the same draft case.
 */

import { useCallback, useRef, useState } from "react";
import type { CaseRecord } from "../api";
import type { InputFormatAdapter } from "./adapters/types";
import { canStartRun, initialStatus, isBusy } from "./status";
import type { AcceptedInput, InputAttachmentStatus, InputSource, UploadMode } from "./types";

function errText(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong.";
}

export type UseInputAttachmentOptions = {
  adapter: InputFormatAdapter;
  uploadMode: UploadMode;
  maxUploadMb: number;
};

export type EnsureAttachedResult = {
  caseId: string;
  accepted: AcceptedInput;
};

export function useInputAttachment(options: UseInputAttachmentOptions) {
  const { adapter, uploadMode, maxUploadMb } = options;
  const [status, setStatus] = useState<InputAttachmentStatus>(() => initialStatus());
  const statusRef = useRef(status);
  statusRef.current = status;
  const runId = useRef(0);

  const patch = useCallback((partial: Partial<InputAttachmentStatus>) => {
    setStatus((prev) => {
      const next = { ...prev, ...partial };
      statusRef.current = next;
      return next;
    });
  }, []);

  const setSource = useCallback(
    (source: InputSource) => {
      if (isBusy(statusRef.current) || statusRef.current.stage === "ready") return;
      if (source === "reuse" && !adapter.supportsReuse) return;
      setStatus({
        ...initialStatus(source),
        caseId: statusRef.current.caseId,
      });
    },
    [adapter.supportsReuse],
  );

  const setSelectedFile = useCallback(
    (file: File | null) => {
      if (isBusy(statusRef.current) || statusRef.current.stage === "ready") return;
      if (file) {
        const blocked = adapter.precheckFile(file, maxUploadMb);
        if (blocked) {
          patch({
            selectedFile: null,
            stage: "failed",
            error: blocked,
            accepted: null,
            progress: null,
          });
          return;
        }
      }
      patch({
        selectedFile: file,
        stage: "idle",
        error: null,
        accepted: null,
        progress: null,
      });
    },
    [adapter, maxUploadMb, patch],
  );

  const setReuseFileId = useCallback(
    (id: string | null) => {
      if (isBusy(statusRef.current) || statusRef.current.stage === "ready") return;
      patch({
        reuseFileId: id,
        stage: "idle",
        error: null,
        accepted: null,
        progress: null,
      });
    },
    [patch],
  );

  const setMetadata = useCallback(
    (code: string, value: string) => {
      if (isBusy(statusRef.current) || statusRef.current.stage === "ready") return;
      const metadata = { ...statusRef.current.metadata, [code]: value };
      patch({
        metadata,
        stage: statusRef.current.stage === "failed" ? "idle" : statusRef.current.stage,
        error: null,
      });
    },
    [patch],
  );

  const reset = useCallback(() => {
    runId.current += 1;
    setStatus(initialStatus(statusRef.current.source));
  }, []);

  const clearError = useCallback(() => {
    if (statusRef.current.stage === "failed") {
      patch({ stage: "idle", error: null, progress: null });
    }
  }, [patch]);

  const ensureAttached = useCallback(
    async (createCase: () => Promise<CaseRecord>): Promise<EnsureAttachedResult> => {
      const current = statusRef.current;
      if (canStartRun(current) && current.caseId && current.accepted) {
        return { caseId: current.caseId, accepted: current.accepted };
      }

      if (current.source === "upload" && !current.selectedFile) {
        throw new Error(`Choose a ${adapter.shortLabel} file.`);
      }
      if (current.source === "reuse") {
        if (!adapter.supportsReuse) {
          throw new Error(`Reuse is not available for ${adapter.shortLabel}.`);
        }
        if (!current.reuseFileId) {
          throw new Error(`Choose a previously uploaded ${adapter.shortLabel}.`);
        }
      }
      if (current.source === "upload") {
        const metaError = adapter.validateMetadata(current.metadata);
        if (metaError) throw new Error(metaError);
      }

      const token = ++runId.current;
      let caseId = current.caseId;
      try {
        if (!caseId) {
          const created = await createCase();
          if (token !== runId.current) throw new Error("The upload was cancelled.");
          caseId = created.id;
          patch({ caseId, error: null });
        }

        patch({
          stage: current.source === "upload" ? "uploading" : "validating",
          progress: current.source === "upload" ? 0 : null,
          error: null,
          accepted: null,
        });

        const onProgress = (update: { phase: "uploading" | "validating"; ratio: number | null }) => {
          if (token !== runId.current) return;
          patch({
            stage: update.phase,
            progress: update.phase === "uploading" && update.ratio != null ? Math.round(update.ratio * 100) : null,
          });
        };

        const accepted =
          current.source === "upload"
            ? await adapter.uploadNew(caseId, current.selectedFile!, uploadMode, current.metadata, onProgress)
            : await adapter.reuse(caseId, current.reuseFileId!, onProgress);

        if (token !== runId.current) throw new Error("The upload was cancelled.");

        patch({
          stage: "ready",
          progress: 100,
          accepted,
          error: null,
          caseId,
        });
        return { caseId, accepted };
      } catch (err) {
        if (token !== runId.current) throw err;
        patch({
          stage: "failed",
          progress: null,
          accepted: null,
          error: errText(err),
        });
        throw err;
      }
    },
    [adapter, uploadMode, patch],
  );

  return {
    status,
    adapter,
    setSource,
    setSelectedFile,
    setReuseFileId,
    setMetadata,
    ensureAttached,
    reset,
    clearError,
    busy: isBusy(status),
    ready: canStartRun(status),
  };
}
