/**
 * Shared HTTP helpers for input attach adapters (progress-capable XHR).
 * Format-specific URLs and payloads live in adapters/, not here.
 */

import { ApiError } from "../api";

export async function parseErrorBody(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    /* no JSON body */
  }
  return "The request could not be completed.";
}

export function xhrSend(options: {
  method: string;
  url: string;
  body: Document | XMLHttpRequestBodyInit | null;
  credentials: RequestCredentials;
  onUploadProgress?: (loaded: number, total: number) => void;
}): Promise<{ status: number; bodyText: string }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open(options.method, options.url);
    xhr.withCredentials = options.credentials === "include";
    xhr.upload.onprogress = (event) => {
      if (!options.onUploadProgress) return;
      if (event.lengthComputable && event.total > 0) {
        options.onUploadProgress(event.loaded, event.total);
      } else {
        options.onUploadProgress(event.loaded, 0);
      }
    };
    xhr.onload = () => resolve({ status: xhr.status, bodyText: xhr.responseText });
    xhr.onerror = () => reject(new ApiError(0, "The file did not upload (network error)."));
    xhr.onabort = () => reject(new ApiError(0, "The upload was cancelled."));
    xhr.send(options.body);
  });
}

export async function readJsonResponse<T>(status: number, bodyText: string): Promise<T> {
  let parsed: unknown = null;
  try {
    parsed = bodyText ? JSON.parse(bodyText) : null;
  } catch {
    parsed = null;
  }
  if (status < 200 || status >= 300) {
    const detail =
      parsed && typeof parsed === "object" && typeof (parsed as { detail?: unknown }).detail === "string"
        ? (parsed as { detail: string }).detail
        : "The request could not be completed.";
    throw new ApiError(status, detail);
  }
  return parsed as T;
}
