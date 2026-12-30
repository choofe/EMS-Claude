/** Copies `text`; false = the browser refused, so the caller leaves the text selected for a manual copy. */
export async function copyText(text: string, field: HTMLInputElement | HTMLTextAreaElement | null): Promise<boolean> {
  try {
    if (navigator.clipboard) { await navigator.clipboard.writeText(text); return true; }
  } catch { /* plain http on a LAN or a refused permission: fall through to the selection */ }
  field?.focus();
  field?.select();
  return !!document.execCommand?.("copy");
}
