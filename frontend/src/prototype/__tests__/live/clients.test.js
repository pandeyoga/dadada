import { AxiosError } from "axios";
import api from "@/services/apiClient";
import { appApi } from "@/prototype/services/live/http";
import * as household from "@/prototype/services/live/household";
import * as manager from "@/prototype/services/live/manager";
import { messageFor } from "@/prototype/services/live/errors";

jest.mock("@/services/apiClient", () => ({
  __esModule: true,
  default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn() },
}));

const KEY = "kunci-uji-0001";
const BODY = { a: 1 };
const idem = { headers: { "Idempotency-Key": KEY } };

describe("household (appApi)", () => {
  let seen;
  beforeEach(() => {
    seen = [];
    appApi.defaults.adapter = async (config) => {
      seen.push(config);
      return { data: { items: [{ id: "x" }] }, status: 200, statusText: "OK", headers: {}, config, request: {} };
    };
  });

  test.each([
    ["listMembers", ["h/1"], "get", "/households/h%2F1/members"],
    ["inviteMember", ["h1", BODY, KEY], "post", "/households/h1/members", BODY],
    ["updateMember", ["h1", "m1", BODY, KEY], "patch", "/households/h1/members/m1", BODY],
    ["revokeMember", ["h1", "m1", 3, KEY], "delete", "/households/h1/members/m1"],
    ["listInvitations", [], "get", "/me/invitations"],
    ["acceptInvitation", ["i1", KEY], "post", "/invitations/i1/accept", { consent: { text_version: "pdp-2026-12" } }],
    ["getEmergencyContacts", ["h1"], "get", "/households/h1/emergency-contacts"],
    ["putEmergencyContacts", ["h1", BODY, KEY], "put", "/households/h1/emergency-contacts", BODY],
  ])("%s", async (fn, args, method, url, ...sent) => {
    // Sisa parameter: baris tanpa badan tidak boleh membuat jest menganggap uji ini memakai `done`.
    const [body] = sent;
    const out = await household[fn](...args);
    expect(out).toEqual({ items: [{ id: "x" }] }); // T13-a: badan respons apa adanya
    const [c] = seen;
    expect([c.method, c.url]).toEqual([method, url]);
    expect(c.data === undefined ? undefined : JSON.parse(c.data)).toEqual(body);
    expect(c.headers["Idempotency-Key"]).toBe(args.includes(KEY) ? KEY : undefined);
  });

  test("revokeMember mengirim version sebagai query", async () => {
    await household.revokeMember("h1", "m1", 3, KEY);
    expect(seen[0].params).toEqual({ version: 3 });
  });
});

describe("manager (apiClient staf)", () => {
  beforeEach(() => {
    ["get", "post", "put", "patch", "delete"].forEach((m) => api[m].mockReset().mockResolvedValue({ data: { ok: m } }));
  });

  const M = "/manager/v1";
  test.each([
    ["listEstates", [], "get", [`${M}/estates`]],
    ["createEstate", [BODY, KEY], "post", [`${M}/estates`, BODY, idem]],
    ["getEstate", ["e1"], "get", [`${M}/estates/e1`]],
    ["patchEstate", ["e1", BODY, KEY], "patch", [`${M}/estates/e1`, BODY, idem]],
    ["activateEstate", ["e1", BODY, KEY], "post", [`${M}/estates/e1/activate`, BODY, idem]],
    ["getSetupStatus", ["e1"], "get", [`${M}/estates/e1/setup-status`]],
    ["listScopes", ["e1"], "get", [`${M}/estates/e1/scopes`]],
    ["createScope", ["e1", BODY, KEY], "post", [`${M}/estates/e1/scopes`, BODY, idem]],
    ["endScope", ["e1", "s1", BODY, KEY], "post", [`${M}/estates/e1/scopes/s1/end`, BODY, idem]],
    ["listOperators", [], "get", [`${M}/operators`]],
    ["createOperator", [BODY, KEY], "post", [`${M}/operators`, BODY, idem]],
    ["addBankAccount", ["o1", BODY, KEY], "post", [`${M}/operators/o1/bank-accounts`, BODY, idem]],
    ["listBooks", ["e1"], "get", [`${M}/estates/e1/books`]],
    ["createBook", ["e1", BODY, KEY], "post", [`${M}/estates/e1/books`, BODY, idem]],
    ["createTerm", ["e1", BODY, KEY], "post", [`${M}/estates/e1/terms`, BODY, idem]],
    ["listStaff", ["e1"], "get", [`${M}/estates/e1/staff`]],
    ["putStaff", ["e1", BODY, KEY], "put", [`${M}/estates/e1/staff`, BODY, idem]],
    ["listHouseholds", ["e1", { status: "active", cursor: "c1", limit: 20 }], "get",
      [`${M}/estates/e1/households`, { params: { status: "active", cursor: "c1", limit: 20 } }]],
    ["listPendingLinks", ["e1"], "get", [`${M}/estates/e1/pending-links`]],
    ["listInviteBatches", ["e1", { status: "draft" }], "get", [`${M}/estates/e1/invite-batches`, { params: { status: "draft" } }]],
    ["createInviteBatch", ["e1", BODY, KEY], "post", [`${M}/estates/e1/invite-batches`, BODY, idem]],
    ["sendInviteBatch", ["e1", "b1", KEY], "post", [`${M}/estates/e1/invite-batches/b1/send`, {}, idem]],
    ["getHousehold", ["h1"], "get", [`${M}/households/h1`]],
    ["suspendHousehold", ["h1", BODY, KEY], "post", [`${M}/households/h1/suspend`, BODY, idem]],
    ["reinstateHousehold", ["h1", BODY, KEY], "post", [`${M}/households/h1/reinstate`, BODY, idem]],
    ["issueLoginCode", ["h1", "m1", BODY, KEY], "post", [`${M}/households/h1/members/m1/login-code`, BODY, idem]],
  ])("%s", async (fn, args, method, expected) => {
    await expect(manager[fn](...args)).resolves.toEqual({ ok: method });
    expect(api[method]).toHaveBeenCalledTimes(1);
    expect(api[method].mock.calls[0]).toEqual(expected);
  });

  test("listHouseholds tanpa filter tidak mengirim parameter kosong", async () => {
    await manager.listHouseholds("e1");
    expect(api.get.mock.calls[0]).toEqual([`${M}/estates/e1/households`, { params: {} }]);
  });

  test("listInviteBatches tanpa filter tidak mengirim status", async () => {
    await manager.listInviteBatches("e1");
    expect(api.get.mock.calls[0]).toEqual([`${M}/estates/e1/invite-batches`, { params: {} }]);
  });

  test("id dari pengguna di-encode", async () => {
    await manager.getHousehold("../x");
    expect(api.get.mock.calls[0][0]).toBe(`${M}/households/..%2Fx`);
  });
});

describe("messageFor", () => {
  const err = (status, data) => new AxiosError("x", "ERR_BAD_REQUEST", {}, {}, { status, data, headers: {}, config: {} });
  test.each([
    ["state_conflict", "Data sudah berubah, muat ulang"],
    ["replica_set_required", "Layanan sedang pemeliharaan"],
    ["estate_not_ready", "Layanan sedang pemeliharaan"],
    ["estate_disabled", "Layanan sedang pemeliharaan"],
    ["config_missing", "Layanan sedang pemeliharaan"],
    ["step_up_required", "Verifikasi ulang diperlukan"],
    ["invalid_code", "Kode salah atau sudah tidak berlaku."],
    ["rate_limited", "Terlalu sering. Coba lagi nanti."],
    ["not_found", "Terjadi kesalahan. Coba lagi."],
    ["kode_baru_entah", "Terjadi kesalahan. Coba lagi."],
  ])("%s -> %s", (code, msg) => {
    expect(messageFor({ code, detail: "detail server" })).toBe(msg);
    expect(messageFor(err(400, { code, detail: "detail server" }))).toBe(msg);
  });

  test.each(["limit_reached", "invalid_request"])("%s -> detail dari server", (code) => {
    expect(messageFor({ code, detail: "Batas undangan tertunda tercapai." })).toBe("Batas undangan tertunda tercapai.");
    expect(messageFor(err(409, { code, detail: "Nomor HP tidak valid." }))).toBe("Nomor HP tidak valid.");
    expect(messageFor({ code })).toBe("Terjadi kesalahan. Coba lagi.");
  });

  test("tanpa respons -> tidak ada koneksi; masukan kosong -> umum", () => {
    expect(messageFor(new AxiosError("Network Error", "ERR_NETWORK", {}, {}))).toBe("Tidak ada koneksi. Coba lagi.");
    expect(messageFor(null)).toBe("Terjadi kesalahan. Coba lagi.");
    expect(messageFor(err(500, "<html>"))).toBe("Terjadi kesalahan. Coba lagi.");
  });
});
