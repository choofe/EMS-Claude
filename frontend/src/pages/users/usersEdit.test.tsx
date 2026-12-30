import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../../test/utils";
import type { User } from "../../api/types";

const reset = () => { resetClientState(); sessionStorage.clear(); };
beforeEach(reset);
afterEach(() => { reset(); vi.useRealTimers(); });

const ts = "2026-03-20T20:30:00";
const page = <T,>(items: T[]) => json(200, { items, total: items.length, limit: 25, offset: 0 });
const user = (o: Partial<User> = {}): User => ({
  id: 2, username: "ali", full_name: "علی رضایی", first_name: null, last_name: null, personnel_code: 1234, mobile: "09121234567", has_login: true,
  login_enabled: true, role_code: "USER", role_label_fa: "تکنسین کاربر", is_active: true, must_change_password: false, group_ids: [1], needs_group: false,
  created_at: ts, updated_at: ts, ...o,
});
const ROLES = [{ code: "USER", label_fa: "تکنسین کاربر" }, { code: "EXPERT", label_fa: "کارشناس" }, { code: "MANAGEMENT", label_fa: "مدیریت" }];
const routes = (users: User[], extra: Record<string, () => Response | Promise<Response>> = {}) => ({
  "POST /auth/refresh": () => json(200, tokenBody(makeUser())), "GET /roles": () => json(200, ROLES),
  "GET /groups": () => page([]), "GET /settings": () => json(200, []), "GET /users": () => page(users),
  "GET /users/no-group-alert": () => json(200, { count: 0, show: false }), ...extra,
});
const openMenu = async (name: string, item: string) => {
  await userEvent.click(await screen.findByRole("button", { name: `عملیات ${name}` }));
  await userEvent.click(await screen.findByRole("menuitem", { name: item }));
};
const choose = async (label: string, option: string) => {
  await userEvent.click(screen.getByRole("combobox", { name: label }));
  await userEvent.click(await screen.findByRole("option", { name: option }));
};
const save = () => screen.getByRole("button", { name: "ذخیره" });

describe("editing people (Pl)", () => {
  it("offers each action only where it applies: no role/username/login items for a person without an account, no role or status for oneself", async () => {
    mockFetch(routes([user({ id: 1, username: "boss", role_code: "MANAGEMENT", role_label_fa: "مدیریت" }), user({ id: 7, username: null, full_name: "سارا کریمی", has_login: false, login_enabled: false, role_code: null, role_label_fa: null })]));
    renderApp("/users");
    await userEvent.click(await screen.findByRole("button", { name: "عملیات سارا کریمی" }));
    for (const n of ["ویرایش نام", "تغییر کد پرسنلی", "تغییر شماره موبایل", "وضعیت و ورود"]) expect(await screen.findByRole("menuitem", { name: n })).toBeInTheDocument();
    for (const n of ["تغییر نام کاربری", "تغییر نقش"]) expect(screen.queryByRole("menuitem", { name: n })).not.toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(await screen.findByRole("button", { name: "عملیات boss" }));
    expect(await screen.findByRole("menuitem", { name: "تغییر نام کاربری" })).toBeInTheDocument();
    for (const n of ["تغییر نقش", "وضعیت و ورود"]) expect(screen.queryByRole("menuitem", { name: n })).not.toBeInTheDocument();
  });

  it("the first personnel code of an old person needs no reason", async () => {
    const m = mockFetch(routes([user({ personnel_code: null })], { "PUT /users/2/personnel-code": () => json(200, user()) }));
    renderApp("/users");
    await openMenu("ali", "تغییر کد پرسنلی");
    expect(screen.queryByRole("combobox", { name: "دلیل تغییر" })).not.toBeInTheDocument();
    expect(save()).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/کد پرسنلی \(/), "55");
    await userEvent.click(save());
    await waitFor(() => expect(m.count("PUT /users/2/personnel-code")).toBe(1));
    expect(m.calls.find((c) => c.method === "PUT")!.body).toEqual({ personnel_code: "55" });
  });

  it("changing an existing code warns about the import key and needs a reason; «سایر» also needs a note", async () => {
    const m = mockFetch(routes([user()], { "PUT /users/2/personnel-code": () => json(200, user({ personnel_code: 4321 })) }));
    renderApp("/users");
    await openMenu("ali", "تغییر کد پرسنلی");
    expect(screen.getByText(/کلید تشخیص تکراری/)).toBeInTheDocument();
    const field = screen.getByLabelText(/کد پرسنلی \(/);
    expect(save()).toBeDisabled();  // unchanged value
    await userEvent.clear(field);
    await userEvent.type(field, "4321");
    expect(save()).toBeDisabled();  // no reason yet
    await choose("دلیل تغییر", "سایر");
    expect(save()).toBeDisabled();  // «سایر» needs a note
    await userEvent.type(screen.getByLabelText("توضیح (الزامی)"), "ادغام واحد");
    await userEvent.click(save());
    await waitFor(() => expect(m.count("PUT /users/2/personnel-code")).toBe(1));
    expect(m.calls.find((c) => c.method === "PUT")!.body).toEqual({ personnel_code: "4321", reason: "OTHER", note: "ادغام واحد" });
  });

  it("a taken code is shown in Persian and keeps the dialog open", async () => {
    mockFetch(routes([user()], { "PUT /users/2/personnel-code": () => json(409, { detail: "personnel_code_taken" }) }));
    renderApp("/users");
    await openMenu("ali", "تغییر کد پرسنلی");
    const field = screen.getByLabelText(/کد پرسنلی \(/);
    await userEvent.clear(field);
    await userEvent.type(field, "9");
    await choose("دلیل تغییر", "اشتباه تایپی");
    await userEvent.click(save());
    expect(await screen.findByText(/قبلاً برای فرد دیگری ثبت شده/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "ذخیره" })).toBeInTheDocument();
  });

  it("an old refusal disappears as soon as the form is edited again", async () => {
    mockFetch(routes([user()], { "PUT /users/2/personnel-code": () => json(409, { detail: "personnel_code_taken" }) }));
    renderApp("/users");
    await openMenu("ali", "تغییر کد پرسنلی");
    const field = screen.getByLabelText(/کد پرسنلی \(/);
    await userEvent.clear(field);
    await userEvent.type(field, "9");
    await choose("دلیل تغییر", "اشتباه تایپی");
    await userEvent.click(save());
    expect(await screen.findByText(/قبلاً برای فرد دیگری ثبت شده/)).toBeInTheDocument();
    await userEvent.type(field, "1");
    await waitFor(() => expect(screen.queryByText(/قبلاً برای فرد دیگری ثبت شده/)).not.toBeInTheDocument());
  });

  it("mandatory inputs are exposed as required; the note only when the reason is «سایر»", async () => {
    mockFetch(routes([user()]));
    renderApp("/users");
    await openMenu("ali", "تغییر کد پرسنلی");
    expect(screen.getByLabelText(/کد پرسنلی \(/)).toHaveAttribute("aria-required", "true");
    expect(screen.getByRole("combobox", { name: "دلیل تغییر" })).toHaveAttribute("aria-required", "true");
    expect(screen.getByLabelText("توضیح (اختیاری)")).toHaveAttribute("aria-required", "false");
    await choose("دلیل تغییر", "سایر");
    expect(screen.getByLabelText("توضیح (الزامی)")).toHaveAttribute("aria-required", "true");
  });

  it("the mobile number changes without a reason and cannot be sent unchanged or empty", async () => {
    const m = mockFetch(routes([user()], { "PUT /users/2/mobile": () => json(200, user({ mobile: "09351112233" })) }));
    renderApp("/users");
    await openMenu("ali", "تغییر شماره موبایل");
    const field = screen.getByLabelText("شماره موبایل");
    expect(field).toHaveValue("09121234567");
    expect(screen.queryByRole("combobox", { name: "دلیل تغییر" })).not.toBeInTheDocument();
    expect(save()).toBeDisabled();
    await userEvent.clear(field);
    expect(save()).toBeDisabled();
    await userEvent.type(field, "09351112233");
    await userEvent.click(save());
    await waitFor(() => expect(m.count("PUT /users/2/mobile")).toBe(1));
    expect(m.calls.find((c) => c.method === "PUT")!.body).toEqual({ mobile: "09351112233" });
  });

  it("a username change always needs a reason", async () => {
    const m = mockFetch(routes([user()], { "PUT /users/2/username": () => json(200, user({ username: "ali.r" })) }));
    renderApp("/users");
    await openMenu("ali", "تغییر نام کاربری");
    const field = screen.getByLabelText("نام کاربری (انگلیسی)");
    await userEvent.clear(field);
    await userEvent.type(field, "ali.r");
    expect(save()).toBeDisabled();
    await choose("دلیل تغییر", "تغییر نام فرد");
    await userEvent.click(save());
    await waitFor(() => expect(m.count("PUT /users/2/username")).toBe(1));
    expect(m.calls.find((c) => c.method === "PUT")!.body).toEqual({ username: "ali.r", reason: "NAME_CHANGE" });
  });

  it("a role change needs a different role, says what changes, and warns about a manager role", async () => {
    const m = mockFetch(routes([user()], { "PATCH /users/2": () => json(200, user({ role_code: "MANAGEMENT" })) }));
    renderApp("/users");
    await openMenu("ali", "تغییر نقش");
    const submit = screen.getByRole("button", { name: "تغییر نقش" });
    expect(submit).toBeDisabled();
    await choose("نقش جدید", "کارشناس");
    expect(screen.queryByText(/همهٔ گروه‌ها دسترسی دارد/)).not.toBeInTheDocument();
    await choose("نقش جدید", "مدیریت");
    expect(screen.getByText(/به «مدیریت» تغییر می‌کند/)).toBeInTheDocument();
    expect(screen.getByText(/بهتر است تغییر رمز در اولین ورود فعال شود/)).toBeInTheDocument();
    await userEvent.click(submit);
    await waitFor(() => expect(m.count("PATCH /users/2")).toBe(1));
    expect(m.calls.find((c) => c.method === "PATCH")!.body).toEqual({ role_code: "MANAGEMENT" });  // the warning never forces a password change
  });

  it("the last manager's refusal is shown in Persian", async () => {
    mockFetch(routes([user({ id: 3, username: "boss2", role_code: "MANAGEMENT", role_label_fa: "مدیریت" })], { "PATCH /users/3": () => json(409, { detail: "last_management" }) }));
    renderApp("/users");
    await openMenu("boss2", "تغییر نقش");
    await choose("نقش جدید", "کارشناس");
    await userEvent.click(screen.getByRole("button", { name: "تغییر نقش" }));
    expect(await screen.findByText("دست‌کم یک مدیر فعال باید باقی بماند.")).toBeInTheDocument();
  });

  it("the two switches act separately: login off keeps the person active, and the answer updates the labels", async () => {
    const off = user({ login_enabled: false });
    const m = mockFetch(routes([user()], { "POST /users/2/login/disable": () => json(200, off), "POST /users/2/deactivate": () => json(200, { ...off, is_active: false }) }));
    renderApp("/users");
    await openMenu("ali", "وضعیت و ورود");
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "ورود به سامانه: روشن" }));
    expect(await within(dialog).findByRole("checkbox", { name: "ورود به سامانه: خاموش" })).toBeInTheDocument();
    expect(within(dialog).getByRole("checkbox", { name: "وضعیت فرد: فعال" })).toBeChecked();
    expect(m.count("POST /users/2/deactivate")).toBe(0);
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "وضعیت فرد: فعال" }));
    expect(await within(dialog).findByRole("checkbox", { name: "وضعیت فرد: غیرفعال" })).toBeInTheDocument();
    expect(within(dialog).getByText(/فرد غیرفعال است، ورود ندارد/)).toBeInTheDocument();  // the login switch is replaced by a text
    expect(within(dialog).queryByRole("checkbox", { name: /ورود به سامانه/ })).not.toBeInTheDocument();
  });

  it("a person without an account has no login switch, and a refused switch shows its Persian reason", async () => {
    mockFetch(routes([user({ id: 7, username: null, full_name: "سارا کریمی", has_login: false, login_enabled: false, role_code: null, role_label_fa: null })], { "POST /users/7/deactivate": () => json(409, { detail: "last_management" }) }));
    renderApp("/users");
    await openMenu("سارا کریمی", "وضعیت و ورود");
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByText(/ورود به سامانه/)).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "وضعیت فرد: فعال" }));
    expect(await within(dialog).findByText("دست‌کم یک مدیر فعال باید باقی بماند.")).toBeInTheDocument();
    expect(within(dialog).getByRole("checkbox", { name: "وضعیت فرد: فعال" })).toBeChecked();  // nothing changed
  });
});
