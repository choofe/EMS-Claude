import { Box, CircularProgress } from "@mui/material";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { authApi, reportsApi } from "../api/resources";
import { clearAllFor, purgeOtherUsers } from "../lib/localDraft";
import { clearNoGroupBannerFlags } from "../pages/users/NoGroupBanner";
import { refreshSession, setAccessToken, setSessionHandlers } from "../api/http";
import type { AuthUser, TokenResponse } from "../api/types";
import { beginSignOut, bindTab, checkSession, cookieLocks, releaseTab, sessionChange, signingOut, storageWorks, watchSession, type SessionChange } from "../lib/tabSession";
import { SessionChanged } from "./SessionChanged";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  status: Status;
  user: AuthUser | null;
  notice: string | null;
  login: (username: string, password: string) => Promise<AuthUser>;
  logout: () => Promise<void>;
  changePassword: (current: string, next: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const DRAFT_CLEANUP_MS = 4000; // sign-out never waits longer than this for the draft clean-up

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [changed, setChanged] = useState<SessionChange | null>(() => sessionChange() ?? (!cookieLocks() ? "unsupported" : storageWorks() ? null : "no_storage"));
  const [leaving, setLeaving] = useState(false);

  const userRef = useRef<AuthUser | null>(null);
  userRef.current = user;

  const accept = useCallback((res: TokenResponse) => {
    bindTab(res.user.id);
    if (checkSession()) return res.user; // a late answer: another account took the browser meanwhile
    purgeOtherUsers(res.user.id); // a different person signing in on this device must never find the previous user's unsaved report
    setAccessToken(res.access_token);
    setUser(res.user);
    setStatus("authenticated");
    setNotice(null);
    return res.user;
  }, []);

  useEffect(() => watchSession((kind) => { setAccessToken(null); setChanged(kind); }), []);

  useEffect(() => {
    setSessionHandlers({
      expired: () => {
        if (!signingOut()) releaseTab(); // a sign-out under way stays bound to its account
        setUser(null);
        setStatus("anonymous");
        setNotice("نشست شما پایان یافت. دوباره وارد شوید.");
      },
      passwordChange: () => setUser((u) => (u ? { ...u, must_change_password: true } : u)),
    });
    // Page load: the access token is memory-only, so try the HttpOnly refresh cookie (single-flight: safe in StrictMode).
    if (cookieLocks() && storageWorks()) refreshSession().then(accept).catch(() => setStatus("anonymous"));
    return () => setSessionHandlers({});
  }, [accept]);

  const login = useCallback(async (username: string, password: string) => { const res = await authApi.login(username, password); clearNoGroupBannerFlags(); return accept(res); }, [accept]);

  const logout = useCallback(async () => {
    // Explicit sign-out discards the author's report draft on the server and on this device (Supervisor's rule, 2026-10-24).
    // Best effort with ONE deadline for the whole clean-up (listing AND deleting): when it passes, in-flight requests are
    // cancelled and sign-out goes on. It must never keep someone from signing out. (A mere session EXPIRY keeps the local copy.)
    if (checkSession()) return; // this tab's account is already gone: do not sign the new one out
    setLeaving(true); // the page goes away, so nothing on it keeps working with this account
    beginSignOut(); // before the clean-up, so no other tab saves a new draft meanwhile
    clearNoGroupBannerFlags();
    const uid = userRef.current?.id;
    const deadline = new AbortController();
    const timer = setTimeout(() => deadline.abort(), DRAFT_CLEANUP_MS);
    try {
      const cleanup = (async () => {
        const drafts = await reportsApi.drafts(deadline.signal, true);
        await Promise.allSettled(drafts.map((d) => reportsApi.deleteDraft(d.id, deadline.signal, true)));
      })();
      const expired = new Promise<void>((resolve) => deadline.signal.addEventListener("abort", () => resolve(), { once: true }));
      await Promise.race([cleanup.catch(() => undefined), expired]);
    } finally {
      clearTimeout(timer);
    }
    if (uid !== undefined) clearAllFor(uid);
    try {
      await authApi.logout();
    } catch {
      /* the cookie is cleared server-side when reachable; locally we always sign out */
    }
    releaseTab();
    setAccessToken(null);
    setUser(null);
    setStatus("anonymous");
    setNotice(null);
    setLeaving(false);
  }, []);

  const changePassword = useCallback(
    async (current: string, next: string) => {
      accept(await authApi.changePassword(current, next));
    },
    [accept],
  );

  const value = useMemo(() => ({ status, user, notice, login, logout, changePassword }), [status, user, notice, login, logout, changePassword]);
  return <AuthContext.Provider value={value}>{changed ? <SessionChanged kind={changed} /> : leaving ? <Box sx={{ display: "grid", placeItems: "center", minHeight: "60vh" }}><CircularProgress aria-label="در حال خروج" /></Box> : children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
