// Cermin kecil `backend/estate/identity/roles.py` untuk formulir anggota. Server tetap penentu:
// izin di luar batas ditolak `invalid_request`, peran di luar wewenang ditolak 403.

export const ROLE_LABELS = {
  owner: "Pemilik",
  co_owner: "Pemilik bersama",
  adult_member: "Anggota dewasa",
  minor: "Anak",
  tenant_lead: "Penyewa utama",
  tenant_member: "Anggota penyewa",
  helper: "Asisten rumah tangga",
};

export const roleLabel = (role) => ROLE_LABELS[role] || role;

/** `INVITABLE_ROLES`, urut tampil. Tanpa `owner` (lewat BAST) dan `minor` (tanpa akun, I-04). */
export const INVITE_ROLES = ["co_owner", "adult_member", "tenant_lead", "tenant_member", "helper"];

/** `TIME_BOUND_ROLES`: wajib `valid_until`. */
export const TIME_BOUND_ROLES = new Set(["tenant_lead", "tenant_member", "helper"]);

/** Urutan dan label izin di layar. */
export const PERMISSIONS = [
  ["bills.view", "Lihat tagihan"],
  ["bills.pay", "Bayar tagihan"],
  ["members.manage", "Kelola anggota"],
  ["guests.invite", "Undang tamu"],
  ["sos.send", "Kirim SOS"],
];

const OWNER_ROLES = new Set(["owner", "co_owner"]);

/**
 * `role_bounds`: izin maksimum peran, urut `PERMISSIONS`. Klien belum tahu `bill_to`; di F2 tagihan
 * rumah tangga selalu atas nama pemilik (pengalihan ke penyewa menyusul di F3), jadi bawaannya `owner`.
 */
export function roleCeiling(role, { resides, billTo = "owner" }) {
  const out = new Set();
  const bills = () => out.add("bills.view").add("bills.pay");
  if (OWNER_ROLES.has(role)) {
    out.add("members.manage").add("sos.send");
    if (billTo === "owner") bills();
    if (resides) out.add("guests.invite");
  } else if (role === "adult_member") {
    ["bills.view", "guests.invite", "sos.send"].forEach((p) => out.add(p));
  } else if (role === "minor" || role === "helper") {
    out.add("sos.send");
  } else if (role === "tenant_lead") {
    out.add("members.manage").add("guests.invite").add("sos.send");
    if (billTo === "tenant") bills();
  } else if (role === "tenant_member") {
    out.add("guests.invite").add("sos.send");
  }
  return PERMISSIONS.map(([p]) => p).filter((p) => out.has(p));
}

/** `can_manage`: pemilik mengelola semua kecuali `owner`; penyewa utama hanya anggota penyewa dan ART. */
export function canManage(actorRole, targetRole) {
  if (OWNER_ROLES.has(actorRole)) return targetRole !== "owner";
  if (actorRole === "tenant_lead") return targetRole === "tenant_member" || targetRole === "helper";
  return false;
}

/** Peran yang boleh diundang pelaku ini (subset `INVITE_ROLES`). */
export const invitableBy = (actorRole) => INVITE_ROLES.filter((r) => canManage(actorRole, r));
