/**
 * Which account does THIS tab belong to? The refresh cookie is shared by all tabs, the page on screen is not: after
 * another tab signs in or out, this one must send and store nothing more. Only the user id (never a token) is shared.
 */
export type SessionChange = "switched" | "signed_out";

const KEY = "ems.sessionUser"; // id of the account that owns the browser's cookie; 0 = signed out

let tabUser: number | null = null;
let changed: SessionChange | null = null; // one-way: only a page load clears it
const listeners = new Set<(c: SessionChange) => void>();

function owner(): number | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw === null ? null : Number(raw);
  } catch {
    return null; // storage unavailable: the check of the renewed token (claimRenewed) still applies
  }
}

export function announceOwner(userId: number) {
  try { localStorage.setItem(KEY, String(userId)); } catch { /* see owner() */ }
}

export const bindTab = (userId: number) => { tabUser = userId; };
export const releaseTab = () => { tabUser = null; };
export const sessionChange = () => changed;

function markChanged(kind: SessionChange) {
  if (changed) return;
  changed = kind;
  listeners.forEach((l) => l(kind));
}

/** True when this tab no longer belongs to the signed-in account. Cheap (no network): called before every request. */
export function checkSession(): boolean {
  if (changed) return true;
  const id = owner();
  if (tabUser === null || id === null || id === tabUser) return false;
  markChanged(id === 0 ? "signed_out" : "switched");
  return true;
}

/** A renewed token must belong to the account of this tab. */
export function claimRenewed(userId: number): boolean {
  if (tabUser === null || tabUser === userId) return true;
  announceOwner(userId);
  markChanged("switched");
  return false;
}

/** Device-local copies are written only for the account that is signed in now. */
export function mayWriteFor(userId: number): boolean {
  const id = owner();
  return !checkSession() && (id === null || id === userId);
}

export function watchSession(listener: (c: SessionChange) => void): () => void {
  listeners.add(listener);
  const check = () => { checkSession(); };
  const events = ["storage", "focus", "pageshow"] as const;
  events.forEach((e) => window.addEventListener(e, check));
  document.addEventListener("visibilitychange", check);
  return () => {
    listeners.delete(listener);
    events.forEach((e) => window.removeEventListener(e, check));
    document.removeEventListener("visibilitychange", check);
  };
}

/** Tests only: what a page load does. */
export function resetTabSession() { tabUser = null; changed = null; listeners.clear(); }
