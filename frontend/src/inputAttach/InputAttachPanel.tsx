/**
 * Presentational attach panel. Pair with useInputAttachment; format copy comes from the adapter.
 */

import { useEffect, useState } from "react";
import type { InputFormatAdapter } from "./adapters/types";
import { stageLabel } from "./status";
import type { InputAttachmentStatus, InputSource, ReusableInput } from "./types";

export type InputAttachPanelProps = {
  adapter: InputFormatAdapter;
  status: InputAttachmentStatus;
  maxUploadMb: number;
  disabled?: boolean;
  onSourceChange: (source: InputSource) => void;
  onFileChange: (file: File | null) => void;
  onReuseChange: (fileId: string | null) => void;
  onMetadataChange: (code: string, value: string) => void;
  onReset?: () => void;
};

export function InputAttachPanel({
  adapter,
  status,
  maxUploadMb,
  disabled = false,
  onSourceChange,
  onFileChange,
  onReuseChange,
  onMetadataChange,
  onReset,
}: InputAttachPanelProps) {
  const [prior, setPrior] = useState<ReusableInput[]>([]);
  const locked = disabled || status.stage === "uploading" || status.stage === "validating" || status.stage === "ready";
  const warning = status.accepted ? adapter.warnAfterAccept(status.accepted) : null;
  const facts = status.accepted ? adapter.readyFacts(status.accepted) : [];
  const showMetadata = status.source === "upload" && adapter.metadataFields.length > 0;

  useEffect(() => {
    if (!adapter.supportsReuse) {
      setPrior([]);
      return;
    }
    let cancelled = false;
    adapter
      .listReusable()
      .then((items) => {
        if (!cancelled) setPrior(items);
      })
      .catch(() => {
        if (!cancelled) setPrior([]);
      });
    return () => {
      cancelled = true;
    };
  }, [adapter]);

  return (
    <fieldset className="input-attach stack" disabled={disabled} style={{ border: "none", padding: 0, margin: 0 }}>
      <legend className="muted" style={{ padding: 0 }}>
        {adapter.shortLabel} input
      </legend>

      {adapter.supportsReuse ? (
        <div className="row">
          <label>
            <input
              type="radio"
              name="input_source"
              checked={status.source === "upload"}
              onChange={() => onSourceChange("upload")}
              disabled={locked}
            />{" "}
            Upload new {adapter.shortLabel}
          </label>
          <label>
            <input
              type="radio"
              name="input_source"
              checked={status.source === "reuse"}
              onChange={() => onSourceChange("reuse")}
              disabled={locked || prior.length === 0}
            />{" "}
            Reuse previous {adapter.shortLabel}
          </label>
        </div>
      ) : null}

      {status.source === "upload" || !adapter.supportsReuse ? (
        <label>
          {adapter.helpText(maxUploadMb)}
          <input
            name="input_file"
            type="file"
            accept={adapter.acceptAttr}
            disabled={locked}
            onChange={(event) => onFileChange(event.target.files?.[0] ?? null)}
          />
        </label>
      ) : (
        <label>
          Previously uploaded {adapter.shortLabel}
          <select
            name="source_file_id"
            value={status.reuseFileId || ""}
            disabled={locked}
            onChange={(event) => onReuseChange(event.target.value || null)}
          >
            <option value="" disabled>
              Select…
            </option>
            {prior.map((item) => (
              <option key={item.id} value={item.id}>
                {adapter.reuseOptionLabel(item)}
              </option>
            ))}
          </select>
        </label>
      )}

      {showMetadata
        ? adapter.metadataFields.map((field) => (
            <label key={field.code}>
              {field.label}
              {field.help ? <span className="muted"> — {field.help}</span> : null}
              <select
                name={`meta_${field.code}`}
                value={status.metadata[field.code] || ""}
                disabled={locked}
                required={field.required}
                onChange={(event) => onMetadataChange(field.code, event.target.value)}
              >
                <option value="" disabled>
                  Select {field.label.toLowerCase()}…
                </option>
                {field.options.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          ))
        : null}

      {status.source === "reuse" && status.reuseFileId ? (
        <p className="muted">Genome version and panel are taken from the selected file.</p>
      ) : null}

      {adapter.supportsReuse && prior.length === 0 ? (
        <p className="muted">No previous {adapter.shortLabel} files yet. Upload one for the first run.</p>
      ) : null}

      {status.selectedFile && status.source === "upload" && status.stage !== "ready" ? (
        <p className="muted">
          Selected: {status.selectedFile.name} · {formatLocalBytes(status.selectedFile.size)}
        </p>
      ) : null}

      <div className={`input-attach-status stage-${status.stage}`} role="status" aria-live="polite">
        <div className="input-attach-status-title">{stageLabel(status.stage, adapter.shortLabel)}</div>

        {status.stage === "uploading" ? (
          <div className="input-attach-progress" aria-label="Upload progress">
            <div
              className="input-attach-progress-bar"
              style={{ width: status.progress != null ? `${status.progress}%` : "35%" }}
              data-indeterminate={status.progress == null ? "true" : "false"}
            />
            <span className="muted">
              {status.progress != null ? `${status.progress}% transferred` : "Transferring…"}
            </span>
          </div>
        ) : null}

        {status.stage === "validating" ? (
          <p className="muted">Confirming format and storage acceptance…</p>
        ) : null}

        {status.stage === "ready" && facts.length > 0 ? (
          <ul className="input-attach-ready">
            {facts.map((fact) => (
              <li key={fact.label}>
                {fact.label}: {fact.emphasize ? <strong>{fact.value}</strong> : fact.value}
              </li>
            ))}
          </ul>
        ) : null}

        {warning ? <p className="input-attach-warn">{warning}</p> : null}

        {status.stage === "failed" && status.error ? <p className="error">{status.error}</p> : null}

        {status.stage === "ready" && onReset ? (
          <button type="button" className="secondary" onClick={onReset}>
            Choose a different {adapter.shortLabel}
          </button>
        ) : null}

        {status.stage === "failed" && status.caseId ? (
          <p className="muted">You can fix the file and try again; the case draft is kept.</p>
        ) : null}
      </div>
    </fieldset>
  );
}

function formatLocalBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}
