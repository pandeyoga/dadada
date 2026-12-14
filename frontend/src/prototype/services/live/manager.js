// Rute pengelola /api/manager/v1 (setup Task 5, rumah tangga Task 9, kode masuk Task 12).
// Memakai sesi staf yang ada (`apiClient`); badan respons apa adanya (T13-a). Setiap tulis
// membawa `Idempotency-Key` dari aksi pengguna.
import api from "@/services/apiClient";

const M = "/manager/v1";
const enc = encodeURIComponent;
const body = (res) => res.data;
const idem = (key) => ({ headers: { "Idempotency-Key": key } });
const estate = (eid) => `${M}/estates/${enc(eid)}`;
const household = (hid) => `${M}/households/${enc(hid)}`;

// --- kawasan dan setup (Task 5) ---------------------------------------------------------------

export const listEstates = () => api.get(`${M}/estates`).then(body);
export const createEstate = (payload, key) => api.post(`${M}/estates`, payload, idem(key)).then(body);
export const getEstate = (eid) => api.get(estate(eid)).then(body);
export const patchEstate = (eid, payload, key) => api.patch(estate(eid), payload, idem(key)).then(body);
export const activateEstate = (eid, payload, key) =>
  api.post(`${estate(eid)}/activate`, payload, idem(key)).then(body);
export const getSetupStatus = (eid) => api.get(`${estate(eid)}/setup-status`).then(body);

export const listScopes = (eid) => api.get(`${estate(eid)}/scopes`).then(body);
export const createScope = (eid, payload, key) => api.post(`${estate(eid)}/scopes`, payload, idem(key)).then(body);
export const endScope = (eid, sid, payload, key) =>
  api.post(`${estate(eid)}/scopes/${enc(sid)}/end`, payload, idem(key)).then(body);

export const listOperators = () => api.get(`${M}/operators`).then(body);
export const createOperator = (payload, key) => api.post(`${M}/operators`, payload, idem(key)).then(body);
export const addBankAccount = (oid, payload, key) =>
  api.post(`${M}/operators/${enc(oid)}/bank-accounts`, payload, idem(key)).then(body);

export const listBooks = (eid) => api.get(`${estate(eid)}/books`).then(body);
export const createBook = (eid, payload, key) => api.post(`${estate(eid)}/books`, payload, idem(key)).then(body);
export const createTerm = (eid, payload, key) => api.post(`${estate(eid)}/terms`, payload, idem(key)).then(body);

export const listStaff = (eid) => api.get(`${estate(eid)}/staff`).then(body);
export const putStaff = (eid, payload, key) => api.put(`${estate(eid)}/staff`, payload, idem(key)).then(body);

// --- rumah tangga dan batch undangan (Task 9) -------------------------------------------------

/** Filter `status`, kursor, dan `limit` opsional; parameter kosong tidak dikirim. */
export function listHouseholds(eid, { status, cursor, limit } = {}) {
  const params = Object.fromEntries(
    Object.entries({ status, cursor, limit }).filter(([, v]) => v !== undefined && v !== null && v !== "")
  );
  return api.get(`${estate(eid)}/households`, { params }).then(body);
}

export const listPendingLinks = (eid) => api.get(`${estate(eid)}/pending-links`).then(body);
/** Batch undangan kawasan, terbaru dulu; `status` opsional (`draft`, `sending`, `sent`). */
export const listInviteBatches = (eid, { status } = {}) =>
  api.get(`${estate(eid)}/invite-batches`, { params: status ? { status } : {} }).then(body);
export const createInviteBatch = (eid, payload, key) =>
  api.post(`${estate(eid)}/invite-batches`, payload, idem(key)).then(body);
export const sendInviteBatch = (eid, batchId, key) =>
  api.post(`${estate(eid)}/invite-batches/${enc(batchId)}/send`, {}, idem(key)).then(body);

export const getHousehold = (hid) => api.get(household(hid)).then(body);
export const suspendHousehold = (hid, payload, key) =>
  api.post(`${household(hid)}/suspend`, payload, idem(key)).then(body);
export const reinstateHousehold = (hid, payload, key) =>
  api.post(`${household(hid)}/reinstate`, payload, idem(key)).then(body);

// --- kode masuk dari staf (Task 12) -----------------------------------------------------------

/** `{purpose, reason}`. Kode hanya ada di respons ini; jangan disimpan (R16). */
export const issueLoginCode = (hid, mid, payload, key) =>
  api.post(`${household(hid)}/members/${enc(mid)}/login-code`, payload, idem(key)).then(body);
