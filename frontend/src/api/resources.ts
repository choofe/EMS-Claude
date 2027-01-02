import { request } from "./http";
import type {
  ManagedTagItem, MergeCandidate, Part, SimilarPart, Unit, TagItem, FailureState, KpiActivities, KpiLabor, KpiMyLabor, KpiFailureAnalysis, KpiFailureState, KpiMetric, KpiPeriod, TagIn, EpisodeChip, Candidate, EpisodeSummary, EpisodeRequest, EquipmentFailureState, StoppedItem, Suggestions, Dashboard, Draft, DraftPayload, EntryConfig, Equipment, Mode, QuickPick, ReportCreateBody, ReportCreated, ReportColumn, ReportDetail, ReportListPage, ReportListQuery, Group, ImportBatch, ImportCommit, ImportPreview, NoGroupAlert, Page, PersonnelBatchPerson, PersonnelCancelPreview, PersonnelCancelResult, PersonnelCommit, PersonnelCorrection, PersonnelImportBatch, PersonnelPreview, ReportType, Role, SameNameCheck, Setting, TokenResponse, User } from "./types";

export const authApi = {
  login: (username: string, password: string) =>
    request<TokenResponse>("/auth/login", { method: "POST", body: { username, password }, auth: false }),
  logout: () => request<void>("/auth/logout", { method: "POST", csrf: true, auth: false, signOut: true }),
  changePassword: (current_password: string, new_password: string) =>
    request<TokenResponse>("/auth/change-password", { method: "POST", body: { current_password, new_password } }),
};

export type Paging = { limit: number; offset: number };

export interface ProfileBody { username: string; password: string; role_code: string; must_change_password: boolean }
export interface PersonCreateBody {
  first_name: string; last_name: string; personnel_code: string; mobile: string; group_ids: number[]; profile?: ProfileBody;
}

export const usersApi = {
  list: (q: Paging & { q?: string; role_code?: string; is_active?: boolean; group_id?: number; has_login?: boolean }) =>
    request<Page<User>>("/users", { query: q }),
  noGroupAlert: () => request<NoGroupAlert>("/users/no-group-alert"),
  dismissNoGroupAlert: () => request<NoGroupAlert>("/users/no-group-alert/dismiss", { method: "POST" }),
  create: (body: { username: string; full_name: string; role_code: string; password: string; group_ids: number[]; must_change_password: boolean }) =>
    request<User>("/users", { method: "POST", body }),
  sameName: (first_name: string, last_name: string, signal?: AbortSignal) =>
    request<SameNameCheck>("/users/same-name", { query: { first_name, last_name }, signal }),
  createPerson: (body: PersonCreateBody) => request<User>("/users/people", { method: "POST", body }),
  createProfile: (id: number, body: ProfileBody) => request<User>(`/users/${id}/profile`, { method: "POST", body }),
  update: (id: number, body: { full_name?: string; first_name?: string; last_name?: string; role_code?: string }) =>
    request<User>(`/users/${id}`, { method: "PATCH", body }),
  setActive: (id: number, active: boolean) =>
    request<User>(`/users/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),
  setPersonnelCode: (id: number, personnel_code: string, why: { reason?: string; note?: string }) =>
    request<User>(`/users/${id}/personnel-code`, { method: "PUT", body: { personnel_code, ...why } }),
  setMobile: (id: number, mobile: string) => request<User>(`/users/${id}/mobile`, { method: "PUT", body: { mobile } }),
  setUsername: (id: number, username: string, reason: string, note?: string) =>
    request<User>(`/users/${id}/username`, { method: "PUT", body: { username, reason, note } }),
  setLogin: (id: number, enabled: boolean) => request<User>(`/users/${id}/login/${enabled ? "enable" : "disable"}`, { method: "POST" }),
  setGroups: (id: number, group_ids: number[]) =>
    request<User>(`/users/${id}/groups`, { method: "PUT", body: { group_ids } }),
  resetPassword: (id: number, password: string, must_change_password: boolean) =>
    request<User>(`/users/${id}/reset-password`, { method: "POST", body: { password, must_change_password } }),
  forceChange: (id: number) => request<User>(`/users/${id}/force-password-change`, { method: "POST" }),
  forceChangeAll: () => request<{ users_affected: number }>("/users/force-password-change-all", { method: "POST" }),
  roles: () => request<Role[]>("/roles"),
};

export const groupsApi = {
  list: (q: Paging & { include_inactive?: boolean }) => request<Page<Group>>("/groups", { query: q }),
  create: (body: { code: string; name: string; description: string | null }) =>
    request<Group>("/groups", { method: "POST", body }),
  update: (id: number, body: { name?: string; description?: string | null }) =>
    request<Group>(`/groups/${id}`, { method: "PATCH", body }),
  setActive: (id: number, active: boolean) =>
    request<Group>(`/groups/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),
};

export const equipmentApi = {
  list: (q: Paging & { q?: string; group_id?: number; is_active?: boolean; stopped?: boolean }) =>
    request<Page<Equipment>>("/equipment", { query: q }),
  get: (id: number) => request<Equipment>(`/equipment/${id}`),
  create: (body: { equipment_code: string; group_id: number; description: string | null }) =>
    request<Equipment>("/equipment", { method: "POST", body }),
  update: (id: number, body: { description: string | null }) =>
    request<Equipment>(`/equipment/${id}`, { method: "PATCH", body }),
  move: (id: number, group_id: number) =>
    request<Equipment>(`/equipment/${id}/move`, { method: "POST", body: { group_id } }),
  setActive: (id: number, active: boolean) =>
    request<Equipment>(`/equipment/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),
};

export const reportTypesApi = {
  list: (include_inactive: boolean) => request<ReportType[]>("/report-types", { query: { include_inactive } }),
  create: (body: { code: string; name_fa: string; is_failure: boolean; labor_mode: Mode; equipment_mode: Mode; help_fa: string | null }) =>
    request<ReportType>("/report-types", { method: "POST", body }),
  update: (id: number, body: { name_fa?: string; is_failure?: boolean; labor_mode?: Mode; equipment_mode?: Mode; help_fa?: string | null }) =>
    request<ReportType>(`/report-types/${id}`, { method: "PATCH", body }),
  setActive: (id: number, active: boolean) =>
    request<ReportType>(`/report-types/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),
};

export type ListName = "failure-types" | "restore-actions";
/** Management of the two chip lists (who may write what is decided by the server). */
export const tagListsApi = {
  list: (name: ListName, include_inactive: boolean) => request<ManagedTagItem[]>(`/${name}`, { query: { include_inactive } }),
  create: (name: ListName, body: { name: string; group_id: number | null }) => request<ManagedTagItem>(`/${name}`, { method: "POST", body }),
  rename: (name: ListName, id: number, value: string) => request<ManagedTagItem>(`/${name}/${id}`, { method: "PATCH", body: { name: value } }),
  setActive: (name: ListName, id: number, active: boolean) =>
    request<ManagedTagItem>(`/${name}/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),
  remove: (name: ListName, id: number) => request<void>(`/${name}/${id}`, { method: "DELETE" }),
};

/** Units and consumable parts (docs/management-api.md). */
export const unitsApi = {
  list: (include_inactive: boolean) => request<Unit[]>("/units", { query: { include_inactive } }),
  create: (name: string) => request<Unit>("/units", { method: "POST", body: { name } }),
  rename: (id: number, name: string) => request<Unit>(`/units/${id}`, { method: "PATCH", body: { name } }),
  setActive: (id: number, active: boolean) => request<Unit>(`/units/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),
  remove: (id: number) => request<void>(`/units/${id}`, { method: "DELETE" }),
};
export const partsApi = {
  list: (include_inactive: boolean) => request<Part[]>("/parts", { query: { include_inactive } }),
  similar: (name: string) => request<SimilarPart[]>("/parts/similar", { query: { name } }),
  mergePreview: (name: string) => request<MergeCandidate[]>("/parts/merge-preview", { query: { name } }),
  create: (body: { name: string; unit_id: number; group_id: number | null; merge_part_ids?: number[] }) =>
    request<Part>("/parts", { method: "POST", body }),
  update: (id: number, body: { name?: string; unit_id?: number }) => request<Part>(`/parts/${id}`, { method: "PATCH", body }),
  setActive: (id: number, active: boolean) => request<Part>(`/parts/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),
  remove: (id: number) => request<void>(`/parts/${id}`, { method: "DELETE" }),
};

export const settingsApi = {
  list: () => request<Setting[]>("/settings"),
  update: (key: string, value: number) => request<Setting>(`/settings/${key}`, { method: "PUT", body: { value } }),
};

export const dashboardApi = { summary: () => request<Dashboard>("/dashboard/summary") };

export type KpiRange = { date_from: string; date_to: string; group_id?: number };
export const kpiApi = {
  catalog: () => request<KpiMetric[]>("/kpi/catalog"),
  activities: (q: KpiRange & { period: KpiPeriod; top: number }) => request<KpiActivities>("/kpi/activities", { query: q }),
  labor: (q: KpiRange & { period: KpiPeriod }) => request<KpiLabor>("/kpi/labor", { query: q }),
  myLabor: (q: KpiRange & { period: KpiPeriod }) => request<KpiMyLabor>("/kpi/labor/me", { query: q }),
  failureState: (q: KpiRange & { period: KpiPeriod }) => request<KpiFailureState>("/kpi/failures/state", { query: q }),
  failureAnalysis: (q: KpiRange & { top: number; top_stop: number }) => request<KpiFailureAnalysis>("/kpi/failures/analysis", { query: q }),
};

const uploadForm = (groupId: number, file: File, extra: Record<string, string> = {}) => {
  const form = new FormData();
  form.append("group_id", String(groupId));
  for (const [k, v] of Object.entries(extra)) form.append(k, v);
  form.append("file", file);
  return form;
};

export const importApi = {
  preview: (groupId: number, file: File) =>
    request<ImportPreview>("/equipment/import/preview", { method: "POST", form: uploadForm(groupId, file) }),
  commit: (groupId: number, file: File, previewSha256: string) =>
    request<ImportCommit>("/equipment/import/commit", { method: "POST", form: uploadForm(groupId, file, { preview_sha256: previewSha256 }) }),
  template: (format: "xlsx" | "csv") => request<Blob>("/equipment/import/template", { query: { format }, blob: true }),
  batches: (q: Paging) => request<Page<ImportBatch>>("/equipment/import/batches", { query: q }),
  undo: (id: number) => request<{ batch_id: number; deleted_count: number }>(`/equipment/import/batches/${id}/undo`, { method: "POST" }),
};

const personnelForm = (file: File, corrections: PersonnelCorrection[], extra: Record<string, string> = {}) => {
  const form = new FormData();
  for (const [k, v] of Object.entries(extra)) form.append(k, v);
  if (corrections.length) form.append("corrections", JSON.stringify(corrections));
  form.append("file", file);
  return form;
};

export const personnelImportApi = {
  preview: (file: File, corrections: PersonnelCorrection[] = []) =>
    request<PersonnelPreview>("/personnel/import/preview", { method: "POST", form: personnelForm(file, corrections) }),
  commit: (file: File, previewSha256: string, corrections: PersonnelCorrection[]) =>
    request<PersonnelCommit>("/personnel/import/commit", { method: "POST", form: personnelForm(file, corrections, { preview_sha256: previewSha256 }) }),
  /** the preview keeps nothing, so the file is sent again (POST; the answer is a CSV blob). */
  problemsCsv: (file: File, corrections: PersonnelCorrection[]) =>
    request<Blob>("/personnel/import/problems.csv", { method: "POST", form: personnelForm(file, corrections), blob: true }),
  batches: (q: Paging) => request<Page<PersonnelImportBatch>>("/personnel/import/batches", { query: q }),
  batchPeople: (id: number, q: Paging) => request<Page<PersonnelBatchPerson>>(`/personnel/import/batches/${id}/people`, { query: q }),
  cancelPreview: (id: number) => request<PersonnelCancelPreview>(`/personnel/import/batches/${id}/cancel-preview`, { method: "POST" }),
  cancel: (id: number, fingerprint: string) =>
    request<PersonnelCancelResult>(`/personnel/import/batches/${id}/cancel`, { method: "POST", body: { fingerprint } }),
};

export const reportsApi = {
  list: (q: ReportListQuery, signal?: AbortSignal) => request<ReportListPage>("/reports", { query: q as Record<string, string | number | boolean | undefined>, signal }),
  columns: () => request<ReportColumn[]>("/reports/columns"),
  detail: (id: number) => request<ReportDetail>(`/reports/${id}`),
  setFollowup: (id: number, done: boolean) => request<ReportDetail>(`/reports/${id}/followup`, { method: "PUT", body: { done } }),
  entryConfig: () => request<EntryConfig>("/reports/entry-config"),
  failureState: (equipmentId: number) => request<FailureState>("/reports/failure-state", { query: { equipment_id: equipmentId } }),
  failureTypes: (groupId: number) => request<TagItem[]>("/failure-types", { query: { group_id: groupId } }),
  restoreActions: (groupId: number) => request<TagItem[]>("/restore-actions", { query: { group_id: groupId } }),
  candidates: (q: { equipment_id?: number; group_id?: number; q?: string; limit?: number; favorites_only?: boolean }) =>
    request<Candidate[]>("/reports/participant-candidates", { query: q }),
  suggestions: (q: { equipment_id?: number; group_id?: number }) =>
    request<Suggestions>("/reports/participant-suggestions", { query: q }),
  addFavorite: (userId: number) => request<void>(`/reports/favorite-people/${userId}`, { method: "PUT" }),
  removeFavorite: (userId: number) => request<{ can_restore: boolean }>(`/reports/favorite-people/${userId}`, { method: "DELETE" }),
  setFavoritesFilter: (favoritesOnly: boolean) =>
    request<{ favorites_only: boolean }>("/reports/favorites-filter", { method: "PUT", body: { favorites_only: favoritesOnly } }),
  quickPick: () => request<QuickPick>("/reports/equipment-quick-pick"),
  heartbeat: () => request<{ ok: boolean; server_time: string }>("/reports/heartbeat", { method: "POST" }),
  create: (body: ReportCreateBody) => request<ReportCreated>("/reports", { method: "POST", body }),
  drafts: (signal?: AbortSignal, signOut?: boolean) => request<Draft[]>("/reports/drafts", { signal, signOut }),
  createDraft: (payload: DraftPayload) => request<Draft>("/reports/drafts", { method: "POST", body: { payload } }),
  updateDraft: (id: number, payload: DraftPayload, version: number) =>
    request<Draft>(`/reports/drafts/${id}`, { method: "PUT", body: { payload, version } }),
  deleteDraft: (id: number, signal?: AbortSignal, signOut?: boolean) => request<void>(`/reports/drafts/${id}`, { method: "DELETE", signal, signOut }),
};

/** The most the server returns for the stopped list; a page that reaches it must say so (it has no continuation). */
export const STOPPED_LIMIT = 200;

export const failureSummaryApi = {
  stopped: () => request<StoppedItem[]>("/failure-summary/stopped", { query: { limit: STOPPED_LIMIT } }),
  episode: (id: number) => request<EpisodeSummary>(`/failure-summary/episodes/${id}`),
  requests: (id: number) => request<EpisodeRequest[]>(`/failure-summary/episodes/${id}/requests`),
  changeCauses: (id: number, causes: TagIn[], expected: TagIn[]) =>
    request<{ causes: EpisodeChip[] }>(`/failure-episodes/${id}/causes`, { method: "PUT", body: { causes, expected_causes: expected } }),
  equipment: (id: number) => request<EquipmentFailureState>(`/failure-summary/equipment/${id}`),
};
