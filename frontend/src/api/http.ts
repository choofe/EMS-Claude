/**
 * HTTP client. Security model (docs/auth.md):
 *  - the ACCESS token lives only in this module's memory (never localStorage/cookies);
 *  - the refresh token is an HttpOnly cookie we cannot read; /auth/refresh and /auth/logout need the CSRF header;
 *  - refresh is SINGLE-FLIGHT inside the tab (one shared promise) and across tabs (Web Locks): the server treats a
 *    second use of the same refresh token as theft and ends the session.
 */
import { announceOwner, checkSession, claimRenewed, cookieLocks, cookieOwner, markChanged, sessionChange, signingOut, storageWorks, tabGeneration } from "../lib/tabSession";
import type { TokenResponse } from "./types";

const API_BASE: string = import.meta.env.VITE_API_BASE_URL ?? "";
const CSRF_HEADERS = { "X-Requested-With": "ems-web" };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    public detail: Record<string, unknown> = {},
    public retryAfter?: number,
  ) {
    super(code);
  }
}

let accessToken: string | null = null;
let onSessionExpired: (() => void) | null = null;
let onPasswordChangeRequired: (() => void) | null = null;

export const setAccessToken = (token: string | null) => {
  accessToken = token;
};
export const getAccessToken = () => accessToken;
export const setSessionHandlers = (h: { expired?: () => void; passwordChange?: () => void }) => {
  onSessionExpired = h.expired ?? null;
  onPasswordChangeRequired = h.passwordChange ?? null;
};

async function toApiError(res: Response): Promise<ApiError> {
  let code = `http_${res.status}`;
  let detail: Record<string, unknown> = {};
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") code = body.detail;
    else if (body?.detail && typeof body.detail === "object" && !Array.isArray(body.detail)) {
      detail = body.detail;
      if (typeof detail.code === "string") code = detail.code;
    } else if (res.status === 422) code = "validation_error";
  } catch {
    /* non-JSON error body: keep the generic code */
  }
  const retry = Number(res.headers.get("Retry-After"));
  return new ApiError(res.status, code, detail, Number.isFinite(retry) && retry > 0 ? retry : undefined);
}

/** No request may hang the UI: a lost connection (phone in a lift, Wi-Fi dropped) must surface as an error, not as a frozen page. */
export const REQUEST_TIMEOUT_MS = 30_000;
const TRANSFER_TIMEOUT_MS = 120_000; // file uploads / downloads

async function rawFetch(path: string, init: RequestInit, timeoutMs: number = REQUEST_TIMEOUT_MS, outer?: AbortSignal): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const onOuterAbort = () => controller.abort();
  if (outer?.aborted) controller.abort(); else outer?.addEventListener("abort", onOuterAbort, { once: true }); // the caller can cancel too
  try {
    return await fetch(`${API_BASE}${path}`, { credentials: "include", ...init, signal: controller.signal });
  } catch {
    throw new ApiError(0, "network_error");
  } finally {
    clearTimeout(timer);
    outer?.removeEventListener("abort", onOuterAbort);
  }
}

const sessionChanged = () => new ApiError(0, "session_changed");

/** rawFetch's deadline ends with the headers; a body that stalls must not keep the other tabs waiting on the lock. */
function withDeadline<T>(work: Promise<T>): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new ApiError(0, "network_error")), REQUEST_TIMEOUT_MS);
    work.then(resolve, reject).finally(() => clearTimeout(timer));
  });
}

/** A 2xx answer is trusted only if it names a token and its owner; TypeScript does not check that at run time. */
function isSession(body: unknown): body is TokenResponse {
  const b = body as { access_token?: unknown; user?: { id?: unknown } | null } | null;
  const id = b?.user?.id;
  return typeof b?.access_token === "string" && b.access_token !== "" && typeof id === "number" && Number.isInteger(id) && id > 0;
}

/**
 * After a sign-out only an explicit sign-in opens a session again. Without this, a renewal that was on its way (or
 * queued for the lock) would overwrite the signed-out record of another tab.
 */
function refuseAfterSignOut(path: string) {
  if (path === "/auth/login" || signingOut() || cookieOwner() !== 0) return;
  checkSession(); // a tab that had an account shows the notice
  throw sessionChanged();
}

/** Every call that sets or clears the refresh cookie. */
const COOKIE_PATHS = ["/auth/login", "/auth/refresh", "/auth/logout", "/auth/change-password"];

/**
 * One cookie call at a time across all tabs. The owner record (and, for a renewal, the new token) is committed while
 * the lock is held, so it follows the order in which the cookie itself changed. No path goes around the lock.
 */
function cookieExchange(path: string, send: () => Promise<Response>, commit?: (body: TokenResponse) => void): Promise<Response> {
  const locks = cookieLocks();
  if (!locks) return Promise.reject(new ApiError(0, "unsupported_browser"));
  const run = async () => {
    if (path !== "/auth/logout") {
      if (!storageWorks()) {
        markChanged("no_storage");
        throw new ApiError(0, "storage_unavailable");
      }
      if (path === "/auth/login" && signingOut()) throw sessionChanged();
      refuseAfterSignOut(path);
    }
    const res = await send();
    if (!res.ok) return res;
    if (path === "/auth/logout") {
      announceOwner(0);
      return res;
    }
    let body: TokenResponse;
    try {
      const parsed: unknown = await withDeadline(res.clone().json());
      if (!isSession(parsed)) throw new ApiError(0, "invalid_response");
      body = parsed;
    } catch (error) {
      announceOwner(0); // the cookie has changed but its owner is unknown
      throw error;
    }
    refuseAfterSignOut(path); // signed out while the call was on its way
    if (!signingOut() && !announceOwner(body.user.id)) {
      markChanged("no_storage");
      throw new ApiError(0, "storage_unavailable");
    }
    commit?.(body);
    return res;
  };
  return locks.request("ems-refresh", run) as unknown as Promise<Response>;
}

async function doRefresh(): Promise<TokenResponse> {
  let renewed: TokenResponse | undefined;
  const res = await cookieExchange(
    "/auth/refresh",
    () => {
      if (checkSession(signingOut())) throw sessionChanged(); // do not rotate another account's cookie
      return rawFetch("/auth/refresh", { method: "POST", headers: CSRF_HEADERS });
    },
    (body) => {
      if (!claimRenewed(body.user.id)) throw sessionChanged();
      accessToken = body.access_token;
      renewed = body;
    },
  );
  if (!res.ok) throw await toApiError(res);
  return renewed as TokenResponse;
}

let refreshInFlight: Promise<TokenResponse> | null = null;

/** Single-flight refresh. Across tabs, cookieExchange serialises it so the second tab uses the already-rotated cookie. */
export function refreshSession(): Promise<TokenResponse> {
  if (!refreshInFlight) {
    refreshInFlight = doRefresh().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

type Query = Record<string, string | number | boolean | null | undefined>;

export interface RequestOptions {
  method?: string;
  body?: unknown;
  /** multipart upload (file imports). No Content-Type is set: the browser adds the multipart boundary. */
  form?: FormData;
  /** return the response body as a Blob (file downloads) instead of JSON. */
  blob?: boolean;
  query?: Query;
  /** false for endpoints that must not carry/refresh a token (login). */
  auth?: boolean;
  csrf?: boolean;
  /** lets the caller cancel the request (best-effort clean-ups that must not outlive a deadline). */
  signal?: AbortSignal;
  /** this call is part of signing out: it stays allowed while the sign-out runs. */
  signOut?: boolean;
}

function withQuery(path: string, query?: Query): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

async function isWrongPassword(res: Response): Promise<boolean> {
  try {
    return (await res.clone().json())?.detail === "invalid_credentials";
  } catch {
    return false;
  }
}

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, form, blob = false, query, auth = true, csrf = false, signOut = false } = opts;
  const send = () => {
    // every call made with this tab's identity (token or cookie); sign-in itself is neither
    if ((auth || csrf) && checkSession(signOut)) throw sessionChanged();
    return rawFetch(withQuery(path, query), {
      method,
      headers: {
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(csrf ? CSRF_HEADERS : {}),
        ...(auth && accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
    }, form || blob ? TRANSFER_TIMEOUT_MS : REQUEST_TIMEOUT_MS, opts.signal);
  };

  const call = () => (COOKIE_PATHS.includes(path) ? cookieExchange(path, send) : send());
  const generation = tabGeneration();
  // an answer that arrives after the tab changed hands is neither renewed nor repeated, and touches nothing
  const sameAccount = () => {
    if (auth && generation !== tabGeneration()) throw sessionChanged();
  };
  let res = await call();
  // A 401 `invalid_credentials` on an authenticated call (change-password with a wrong CURRENT password) is a verdict
  // on the typed password, not on the token: no refresh, no resend (a resend would count a second failed attempt
  // toward the lockout) and above all no sign-out.
  if (res.status === 401 && auth && !(await isWrongPassword(res))) {
    sameAccount();
    try {
      await refreshSession();
    } catch {
      accessToken = null;
      if (sessionChange()) throw sessionChanged();
      onSessionExpired?.();
      throw await toApiError(res);
    }
    sameAccount();
    res = await call();
    if (res.status === 401) {
      sameAccount();
      accessToken = null;
      onSessionExpired?.();
    }
  }
  if (!res.ok) {
    const err = await toApiError(res);
    if (res.status === 403 && err.code === "password_change_required") onPasswordChangeRequired?.();
    throw err;
  }
  if (res.status === 204) return undefined as T;
  return (blob ? await res.blob() : await res.json()) as T;
}
