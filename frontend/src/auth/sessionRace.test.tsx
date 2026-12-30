import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../test/utils";
import { refreshSession, request, setAccessToken } from "../api/http";
import { authApi } from "../api/resources";
import { bindTab, resetTabSession, sessionChange } from "../lib/tabSession";

beforeEach(() => resetClientState());
afterEach(() => { resetClientState(); vi.restoreAllMocks(); });

const KEY = "ems.sessionUser";
const ali = makeUser();
const sara = makeUser({ id: 8, username: "sara", full_name: "سارا" });
const summary = { active_users: 0, inactive_users: 0, active_equipment: 0, inactive_equipment: 0, active_groups: 0, groups: [] };
const code = (p: Promise<unknown>) => p.then(() => "sent", (e: { code: string }) => e.code);
const deferred = () => { let release!: (r: Response) => void; const promise = new Promise<Response>((r) => { release = r; }); return { promise, release }; };
const tick = () => new Promise((r) => setTimeout(r, 0));

/** One exclusive queue per name, as the Web Locks of one browser give it to all tabs. */
function webLocks() {
  let tail: Promise<unknown> = Promise.resolve();
  vi.stubGlobal("navigator", { ...navigator, locks: { request: (_: string, run: () => Promise<unknown>) => { const p = tail.then(run); tail = p.catch(() => undefined); return p; } } });
}

describe("a sign-in while a renewal is on its way", () => {
  it("with Web Locks the sign-in waits, so the newer account keeps the cookie and the record", async () => {
    webLocks();
    const renewal = deferred();
    const m = mockFetch({ "POST /auth/refresh": () => renewal.promise, "POST /auth/login": () => json(200, tokenBody(sara)) });
    bindTab(ali.id);
    const first = refreshSession();
    const second = authApi.login("sara", "pw");
    await tick();
    expect(m.count("POST /auth/login")).toBe(0);
    renewal.release(json(200, tokenBody(ali)));
    await Promise.all([first, second]);
    expect(localStorage.getItem(KEY)).toBe(String(sara.id));
    expect(await code(request("/x"))).toBe("session_changed"); // the old tab
    resetTabSession(); // a page load afterwards
    expect(localStorage.getItem(KEY)).toBe(String(sara.id));
  });

  it("without Web Locks a renewal that lands after the sign-in signs everybody out", async () => {
    const renewal = deferred();
    const m = mockFetch({ "POST /auth/refresh": () => renewal.promise, "POST /auth/login": () => json(200, tokenBody(sara)), "POST /auth/logout": () => json(204) });
    bindTab(ali.id);
    localStorage.setItem(KEY, String(ali.id));
    const first = code(refreshSession());
    await authApi.login("sara", "pw");
    renewal.release(json(200, tokenBody(ali)));
    expect(await first).toBe("session_changed");
    expect(m.count("POST /auth/logout")).toBe(1);
    expect(localStorage.getItem(KEY)).toBe("0");
  });

  it("a password change answered before another sign-in does not take the record back", async () => {
    webLocks();
    const change = deferred();
    mockFetch({ "POST /auth/change-password": () => change.promise, "POST /auth/login": () => json(200, tokenBody(sara)) });
    bindTab(ali.id);
    setAccessToken("tok-boss");
    const first = authApi.changePassword("a", "b");
    const second = authApi.login("sara", "pw");
    change.release(json(200, tokenBody(ali)));
    await Promise.all([first, second]);
    expect(localStorage.getItem(KEY)).toBe(String(sara.id));
  });
});

describe("late answers", () => {
  it("without Web Locks a password change that lands after another sign-in signs everybody out", async () => {
    const change = deferred();
    const m = mockFetch({ "POST /auth/change-password": () => change.promise, "POST /auth/login": () => json(200, tokenBody(sara)), "POST /auth/logout": () => json(204) });
    bindTab(ali.id);
    localStorage.setItem(KEY, String(ali.id));
    setAccessToken("tok-boss");
    const first = code(authApi.changePassword("a", "b"));
    await authApi.login("sara", "pw");
    change.release(json(200, tokenBody(ali)));
    expect(await first).toBe("session_changed");
    expect(m.count("POST /auth/logout")).toBe(1);
  });

  it("an answer accepted after the browser changed hands removes nothing of the new account", async () => {
    const hers = "ems.reportForm.8";
    localStorage.setItem(hers, "{}");
    const write = Storage.prototype.setItem;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (this: Storage, k: string, v: string) {
      write.call(this, k, v);
      if (k === KEY && v === String(ali.id)) write.call(this, k, String(sara.id)); // another tab, right after the answer
    });
    mockFetch({ "POST /auth/refresh": () => json(200, tokenBody(ali)) });
    renderApp("/dashboard");
    expect(await screen.findByRole("heading", { name: "کاربر دیگری وارد شده است" })).toBeInTheDocument();
    expect(localStorage.getItem(hers)).toBe("{}");
  });
});

describe("a sign-in answer whose body never ends", () => {
  it("is given up at the request deadline, so the next cookie call gets the lock", async () => {
    webLocks();
    vi.useFakeTimers();
    const m = mockFetch({ "POST /auth/login": () => new Response(new ReadableStream(), { status: 200 }), "POST /auth/logout": () => json(204) });
    const first = code(authApi.login("sara", "pw"));
    const second = code(authApi.logout());
    await vi.advanceTimersByTimeAsync(1_000);
    expect(m.count("POST /auth/logout")).toBe(0);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(await first).toBe("network_error");
    expect(await second).toBe("sent");
    vi.useRealTimers();
  });
});

describe("storage that cannot be used", () => {
  const app = { "POST /auth/refresh": () => json(200, tokenBody(ali)), "GET /dashboard/summary": () => json(200, summary) };

  it("cannot be written: no session is opened", async () => {
    const m = mockFetch(app);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("denied"); });
    renderApp("/dashboard");
    expect(await screen.findByRole("heading", { name: "ذخیره‌سازی مرورگر در دسترس نیست" })).toBeInTheDocument();
    expect(m.calls.length).toBe(0);
    expect(await code(authApi.login("sara", "pw"))).toBe("storage_unavailable");
    expect(m.calls.length).toBe(0);
  });

  it("can be written but not read: no session is opened", async () => {
    const m = mockFetch({});
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("denied"); });
    expect(await code(authApi.login("sara", "pw"))).toBe("storage_unavailable");
    expect(m.calls.length).toBe(0);
  });

  it("fails while a sign-in is under way: the sign-in is not reported as done", async () => {
    mockFetch({ "POST /auth/login": () => {
      vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); });
      return json(200, tokenBody(sara));
    } });
    expect(await code(authApi.login("sara", "pw"))).toBe("storage_unavailable");
    expect(sessionChange()).toBe("no_storage");
  });

  it("cannot be read any more: the tab stops instead of carrying on unchecked", async () => {
    const m = mockFetch({});
    bindTab(ali.id);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("denied"); });
    expect(await code(request("/reports", { method: "POST", body: {} }))).toBe("session_changed");
    expect(sessionChange()).toBe("no_storage");
    expect(m.calls.length).toBe(0);
  });
});

describe("signing out", () => {
  const signOut = async () => {
    await userEvent.click(await screen.findByRole("button", { name: "حساب کاربری" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "خروج" }));
  };
  const app = (over: Record<string, () => Response | Promise<Response>>) => ({
    "POST /auth/refresh": () => json(200, tokenBody(ali)),
    "GET /dashboard/summary": () => json(200, summary),
    "POST /auth/logout": () => json(204),
    ...over,
  });

  it("while the clean-up is pending nothing else is sent and the page is gone", async () => {
    const list = deferred();
    const m = mockFetch(app({ "GET /reports/drafts": () => list.promise }));
    renderApp("/dashboard");
    await signOut();
    expect(await screen.findByRole("progressbar", { name: "در حال خروج" })).toBeInTheDocument();
    expect(await code(request("/reports/drafts", { method: "POST", body: {} }))).toBe("session_changed");
    expect(await code(request("/reports/drafts"))).toBe("session_changed");
    expect(m.count("POST /reports/drafts")).toBe(0);
    list.release(json(200, []));
    expect(await screen.findByRole("heading", { name: "ورود به سامانه" })).toBeInTheDocument();
  });

  it("another sign-in during the clean-up: its drafts and session are left alone", async () => {
    const list = deferred();
    let owner = ali;
    const m = mockFetch(app({
      "GET /reports/drafts": () => list.promise,
      "POST /auth/refresh": () => json(200, tokenBody(owner)),
      "DELETE /reports/drafts/5": () => json(204),
    }));
    renderApp("/dashboard");
    await signOut();
    await waitFor(() => expect(m.count("GET /reports/drafts")).toBe(1));
    owner = sara;
    localStorage.setItem(KEY, String(sara.id));
    list.release(json(401, { detail: "not_authenticated" })); // would have renewed as sara and repeated
    expect(await screen.findByRole("heading", { name: "کاربر دیگری وارد شده است" })).toBeInTheDocument();
    expect(m.count("GET /reports/drafts")).toBe(1);
    expect(m.count("DELETE /reports/drafts/5")).toBe(0);
    expect(m.count("POST /auth/logout")).toBe(0);
    expect(localStorage.getItem(KEY)).toBe(String(sara.id));
  });

  it("a refused renewal during the clean-up does not free the tab to sign the next account out", async () => {
    const m = mockFetch(app({
      "GET /reports/drafts": () => json(401, {}),
      "POST /auth/refresh": () => {
        if (!m.count("GET /reports/drafts")) return json(200, tokenBody(ali));
        localStorage.setItem(KEY, String(sara.id));
        return json(401, { detail: "invalid_refresh_token" });
      },
    }));
    renderApp("/dashboard");
    await signOut();
    expect(await screen.findByRole("heading", { name: "کاربر دیگری وارد شده است" })).toBeInTheDocument();
    expect(m.count("POST /auth/logout")).toBe(0);
  });

  it("an expired access token is still renewed for its own clean-up", async () => {
    let n = 0;
    const m = mockFetch(app({ "GET /reports/drafts": () => (n++ ? json(200, []) : json(401, {})) }));
    renderApp("/dashboard");
    await signOut();
    expect(await screen.findByRole("heading", { name: "ورود به سامانه" })).toBeInTheDocument();
    expect(m.count("GET /reports/drafts")).toBe(2);
    expect(m.count("POST /auth/logout")).toBe(1);
    expect(localStorage.getItem(KEY)).toBe("0");
  });
});
