// Rumah tangga warga (Task 11): anggota, undangan, kontak darurat. Daftar tetap `{items}` (T13-a).
import { appApi } from "./http";

// Versi teks persetujuan PDP yang ditampilkan layar undangan (`member_service.CONSENT_TEXT_VERSION`).
export const CONSENT_TEXT_VERSION = "pdp-2026-12";

const enc = encodeURIComponent;
const body = (res) => res.data;
const idem = (key) => ({ headers: { "Idempotency-Key": key } });
const members = (hid) => `/households/${enc(hid)}/members`;
const contacts = (hid) => `/households/${enc(hid)}/emergency-contacts`;

export function listMembers(hid) {
  return appApi.get(members(hid)).then(body);
}

export function inviteMember(hid, payload, key) {
  return appApi.post(members(hid), payload, idem(key)).then(body);
}

export function updateMember(hid, mid, payload, key) {
  return appApi.patch(`${members(hid)}/${enc(mid)}`, payload, idem(key)).then(body);
}

export function revokeMember(hid, mid, version, key) {
  return appApi.delete(`${members(hid)}/${enc(mid)}`, { params: { version }, ...idem(key) }).then(body);
}

export function listInvitations() {
  return appApi.get("/me/invitations").then(body);
}

export function acceptInvitation(iid, key) {
  const payload = { consent: { text_version: CONSENT_TEXT_VERSION } };
  return appApi.post(`/invitations/${enc(iid)}/accept`, payload, idem(key)).then(body);
}

export function getEmergencyContacts(hid) {
  return appApi.get(contacts(hid)).then(body);
}

export function putEmergencyContacts(hid, payload, key) {
  return appApi.put(contacts(hid), payload, idem(key)).then(body);
}
