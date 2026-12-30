/**
 * Which account does THIS tab belong to? The refresh cookie is shared by all tabs, the page on screen is not: after
 * another tab signs in or out, this one must send and store nothing more. Only the user id (never a token) is shared.
 */
export type SessionChange = "switched" | "signed_out" | "no_storage" | "unsupported";

const KEY = "ems.sessionUser"; // id of the account that owns the browser's cookie; 0 = signed out

let tabUser: number | null = null;
let changed: SessionChange | null = null; // one-way: only a page load clears it
let generation = 0; // counts the times this tab let go of an account
let leaving = false; // this tab is signing out: it stays bound to its account until that is over
const listeners = new Set<(c: SessionChange) => void>();

/**
 * The lock shared by all tabs that every cookie call needs. Browsers give it to secure pages only (HTTPS or
 * localhost). There is no other way to order those calls, so without it no session is used at all.
 */
export const cookieLocks = (): LockManager | null => (window.isSecureContext && navigator.locks ? navigator.locks : null);

/** null: nothing recorded yet. "unavailable": the record cannot be read, so nothing can be verified. */
export function cookieOwner(): number | null | "unavailable" {
  try {
    const raw = localStorage.getItem(KEY);
    return raw === null ? null : Number(raw);
  } catch {
    return "unavailable";
  }
}

/** Without a readable AND writable record other tabs cannot be told apart, so the app must not be used. */
export function storageWorks(): boolean {
  try {
    localStorage.setItem(`${KEY}.probe`, "1");
    const readBack = localStorage.getItem(`${KEY}.probe`);
    localStorage.removeItem(`${KEY}.probe`);
    return readBack === "1";
  } catch {
    return false;
  }
}

export function announceOwner(userId: number): boolean {
  try {
    localStorage.setItem(KEY, String(userId));
    return true;
  } catch {
    return false; // the caller decides: a new session is refused, a sign-out still goes to the server
  }
}

export const bindTab = (userId: number) => {
  if (tabUser !== null && tabUser !== userId) generation += 1;
  tabUser = userId;
};
export const releaseTab = () => { generation += 1; tabUser = null; leaving = false; };
/** A request remembers this: if it has changed, the request must not be renewed or repeated. */
export const tabGeneration = () => generation;
export const sessionChange = () => changed;
export const signingOut = () => leaving;

/** Sign-out starts: the other tabs are told at once; this one may from now on only finish signing out. */
export function beginSignOut() {
  leaving = true;
  announceOwner(0);
}

export function markChanged(kind: SessionChange) {
  if (changed) return;
  changed = kind;
  listeners.forEach((l) => l(kind));
}

/** True when this tab must not send or store. Cheap (no network). `forSignOut` marks the calls that ARE the sign-out. */
export function checkSession(forSignOut = false): boolean {
  if (changed) return true;
  if (tabUser === null) return false;
  const id = cookieOwner();
  if (id === "unavailable") {
    markChanged("no_storage");
    return true;
  }
  if (id === null || id === tabUser || (leaving && id === 0)) return leaving && !forSignOut;
  markChanged(id === 0 ? "signed_out" : "switched");
  return true;
}

/** A renewed token must belong to the account of this tab. */
export function claimRenewed(userId: number): boolean {
  if (tabUser === null || tabUser === userId) return true;
  markChanged("switched");
  return false;
}

/** Device-local copies are written only for the account that is signed in now. */
export function mayWriteFor(userId: number): boolean {
  if (checkSession()) return false;
  const id = cookieOwner();
  return id === null || id === userId;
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
export function resetTabSession() { tabUser = null; changed = null; leaving = false; listeners.clear(); }
