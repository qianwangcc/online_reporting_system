import type { InputAttachCaps } from "../types";
import { createVcfSingleSampleAdapter, vcfSingleSampleAdapter } from "./vcfSingleSample";
import type { InputFormatAdapter } from "./types";

const EXTRA: Record<string, InputFormatAdapter> = {};

/** Resolve adapter for a service `input` code. Caps come from /api/auth/me.upload. */
export function adapterForInput(
  inputKind: string | undefined | null,
  caps?: InputAttachCaps,
): InputFormatAdapter {
  if (inputKind && EXTRA[inputKind]) return EXTRA[inputKind];
  if (!inputKind || inputKind === vcfSingleSampleAdapter.code) {
    return createVcfSingleSampleAdapter(caps?.vcf);
  }
  return createVcfSingleSampleAdapter(caps?.vcf);
}

export function registerInputAdapter(adapter: InputFormatAdapter): void {
  EXTRA[adapter.code] = adapter;
}

export type { InputFormatAdapter };
