import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, getAccessToken, request, refreshSession, REQUEST_TIMEOUT_MS, setAccessToken, setSessionHandlers } from "./http";
import { json, makeUser, mockFetch, resetClientState, tokenBody } from "../test/utils";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

describe("request()", () => {
  it("sends the bearer token, JSON body and query string; skips empty query values", async () => {
    setAccessToken("abc");
    const m = mockFetch({ "POST /users": () => json(201, { id: 1 }) });
    await request("/users", { method: "POST", body: { a: 1 }, query: { q: "x", empty: "", none: undefined, n: 0 } });
    const c = m.calls[0];
    expect(c.headers.get("Authorization")).toBe("Bearer abc");
    expect(c.headers.get("Content-Type")).toBe("application/json");
    expect(c.body).toEqual({ a: 1 });
    expect(Object.fromEntries(c.query)).toEqual({ q: "x", n: "0" });
  });

  it("multipart uploads send the FormData untouched with NO Content-Type (browser adds the boundary); blob responses are returned as Blob", async () => {
    setAccessToken("abc");
    const m = mockFetch({
      "POST /up": () => json(200, { ok: true }),
      "GET /dl": () => new Response("a,b", { status: 200, headers: { "content-type": "text/csv" } }),
    });
    const form = new FormData();
    form.append("file", new File(["x"], "a.csv"));
    await request("/up", { method: "POST", form });
    expect(m.calls[0].body).toBe(form);
    expect(m.calls[0].headers.get("Content-Type")).toBeNull();
    expect(m.calls[0].headers.get("Authorization")).toBe("Bearer abc");
    const blob = await request<Blob>("/dl", { blob: true });
    expect(blob.size).toBe(3);                       // a Blob, not parsed JSON
    expect(blob.type).toBe("text/csv");
    expect(await blob.text()).toBe("a,b");
  });

  it("login-style calls (auth:false) never send a token and never trigger a refresh on 401", async () => {
    setAccessToken("abc");
    const m = mockFetch({ "POST /auth/login": () => json(401, { detail: "invalid_credentials" }) });
    await expect(request("/auth/login", { method: "POST", body: {}, auth: false })).rejects.toMatchObject({ status: 401, code: "invalid_credentials" });
    expect(m.calls).toHaveLength(1);
    expect(m.calls[0].headers.get("Authorization")).toBeNull();
  });

  it("on 401 refreshes ONCE (with the CSRF header) and retries with the new token", async () => {
    setAccessToken("old");
    let first = true;
    const m = mockFetch({
      "GET /users": (c) => (c.headers.get("Authorization") === "Bearer tok-boss" ? json(200, { items: [] }) : json(401, { detail: "not_authenticated" })),
      "POST /auth/refresh": () => { first = false; return json(200, tokenBody(makeUser())); },
    });
    await expect(request("/users")).resolves.toEqual({ items: [] });
    expect(first).toBe(false);
    expect(m.count("POST /auth/refresh")).toBe(1);
    expect(m.calls.find((c) => c.path === "/auth/refresh")!.headers.get("X-Requested-With")).toBe("ems-web");
    expect(getAccessToken()).toBe("tok-boss");
  });

  it("many parallel 401s share ONE refresh (a second use of the same refresh token would end the session)", async () => {
    setAccessToken("old");
    const m = mockFetch({
      "GET /users": (c) => (c.headers.get("Authorization") === "Bearer tok-boss" ? json(200, []) : json(401, { detail: "not_authenticated" })),
      "GET /groups": (c) => (c.headers.get("Authorization") === "Bearer tok-boss" ? json(200, []) : json(401, { detail: "not_authenticated" })),
      "POST /auth/refresh": async () => { await new Promise((r) => setTimeout(r, 20)); return json(200, tokenBody(makeUser())); },
    });
    await Promise.all([request("/users"), request("/groups"), request("/users"), request("/groups")]);
    expect(m.count("POST /auth/refresh")).toBe(1);
  });

  it("refresh failure signs out: handler called, token cleared, original 401 surfaced", async () => {
    setAccessToken("old");
    const expired = vi.fn();
    setSessionHandlers({ expired });
    mockFetch({ "GET /users": () => json(401, { detail: "not_authenticated" }), "POST /auth/refresh": () => json(401, { detail: "invalid_refresh_token" }) });
    await expect(request("/users")).rejects.toMatchObject({ status: 401, code: "not_authenticated" });
    expect(expired).toHaveBeenCalledTimes(1);
    expect(getAccessToken()).toBeNull();
  });

  it("a 401 that persists after a successful refresh also ends the session (no refresh loop)", async () => {
    const expired = vi.fn();
    setSessionHandlers({ expired });
    const m = mockFetch({ "GET /users": () => json(401, { detail: "not_authenticated" }), "POST /auth/refresh": () => json(200, tokenBody(makeUser())) });
    await expect(request("/users")).rejects.toBeInstanceOf(ApiError);
    expect(m.count("POST /auth/refresh")).toBe(1);
    expect(expired).toHaveBeenCalledTimes(1);
  });

  it("403 password_change_required notifies the app", async () => {
    const need = vi.fn();
    setSessionHandlers({ passwordChange: need });
    mockFetch({ "GET /users": () => json(403, { detail: "password_change_required" }) });
    await expect(request("/users")).rejects.toMatchObject({ status: 403, code: "password_change_required" });
    expect(need).toHaveBeenCalledTimes(1);
  });

  it("normalises error shapes: plain code, object detail, Retry-After, validation, non-JSON, network", async () => {
    mockFetch({
      "GET /a": () => json(409, { detail: "username_taken" }),
      "GET /b": () => json(409, { detail: { code: "group_has_active_equipment", count: 3 } }),
      "GET /c": () => json(429, { detail: "too_many_attempts" }, { "Retry-After": "120" }),
      "GET /d": () => json(422, { detail: [{ loc: ["body"], msg: "bad" }] }),
      "GET /e": () => new Response("<html>boom</html>", { status: 502 }),
    });
    await expect(request("/a")).rejects.toMatchObject({ code: "username_taken" });
    await expect(request("/b")).rejects.toMatchObject({ code: "group_has_active_equipment", detail: { count: 3 } });
    await expect(request("/c")).rejects.toMatchObject({ code: "too_many_attempts", retryAfter: 120 });
    await expect(request("/d")).rejects.toMatchObject({ code: "validation_error" });
    await expect(request("/e")).rejects.toMatchObject({ code: "http_502" });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(request("/f")).rejects.toMatchObject({ status: 0, code: "network_error" });
  });

  it("a request that never answers fails with network_error after the timeout instead of hanging the UI", async () => {
    vi.useFakeTimers();
    try {
      vi.stubGlobal("fetch", vi.fn((_url: string, init: RequestInit) => new Promise((_, reject) => {
        init.signal!.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      })));
      const result = request("/slow").catch((e) => e);
      await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS - 1000);
      let settled = false;
      void result.then(() => { settled = true; });
      await Promise.resolve();
      expect(settled).toBe(false); // still waiting just before the limit
      await vi.advanceTimersByTimeAsync(1500);
      await expect(result).resolves.toMatchObject({ status: 0, code: "network_error" });
    } finally {
      vi.useRealTimers();
    }
  });

  it("a caller-supplied AbortSignal cancels the request (clean-ups with their own deadline)", async () => {
    vi.stubGlobal("fetch", vi.fn((_url: string, init: RequestInit) => new Promise((_, reject) => {
      const fail = () => reject(new DOMException("aborted", "AbortError")); // like the real fetch: also when already aborted
      if (init.signal!.aborted) fail(); else init.signal!.addEventListener("abort", fail);
    })));
    const ctl = new AbortController();
    const result = request("/slow", { signal: ctl.signal }).catch((e) => e);
    ctl.abort();
    await expect(result).resolves.toMatchObject({ status: 0, code: "network_error" });
    const already = new AbortController();
    already.abort();
    await expect(request("/slow2", { signal: already.signal })).rejects.toMatchObject({ code: "network_error" }); // aborted before sending
  });

  it("204 responses resolve to undefined", async () => {
    mockFetch({ "POST /auth/logout": () => json(204) });
    await expect(request("/auth/logout", { method: "POST", csrf: true, auth: false })).resolves.toBeUndefined();
  });
});

describe("token storage", () => {
  it("the access token never touches localStorage, sessionStorage or document.cookie", async () => {
    localStorage.clear();
    sessionStorage.clear();
    mockFetch({ "POST /auth/refresh": () => json(200, tokenBody(makeUser())), "GET /users": () => json(200, []) });
    await refreshSession();
    await request("/users");
    expect(getAccessToken()).toBe("tok-boss");
    setAccessToken("set-after-login");
    expect(getAccessToken()).toBe("set-after-login");
    expect({ ...localStorage }).toEqual({ "ems.sessionUser": "1" }); // the owner's id, never a token
    expect(sessionStorage.length).toBe(0);
    expect(document.cookie).toBe("");
  });
});

describe("refreshSession()", () => {
  it("concurrent callers get the same promise and a later call starts a fresh refresh", async () => {
    const m = mockFetch({ "POST /auth/refresh": () => json(200, tokenBody(makeUser())) });
    const [a, b] = [refreshSession(), refreshSession()];
    await Promise.all([a, b]);
    expect(m.count("POST /auth/refresh")).toBe(1);
    await refreshSession();
    expect(m.count("POST /auth/refresh")).toBe(2);
  });
});

describe("401 invalid_credentials on an authenticated call", () => {
  it("is a wrong typed password, not an expired token: no refresh, no resend, no sign-out, the error reaches the caller", async () => {
    setAccessToken("good");
    let expired = 0;
    setSessionHandlers({ expired: () => { expired++; } });
    const m = mockFetch({
      "POST /auth/change-password": () => json(401, { detail: "invalid_credentials" }),
      "POST /auth/refresh": () => json(200, tokenBody(makeUser())),
    });
    await expect(request("/auth/change-password", { method: "POST", body: { current_password: "x", new_password: "y" } }))
      .rejects.toMatchObject({ status: 401, code: "invalid_credentials" });
    expect(m.count("POST /auth/change-password")).toBe(1);   // one attempt = one failed attempt on the server
    expect(m.count("POST /auth/refresh")).toBe(0);
    expect(expired).toBe(0);
    expect(getAccessToken()).toBe("good");
  });
});
