import React, { act } from "react";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import { AxiosError } from "axios";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import PrototypeApp from "@/prototype/PrototypeApp";
import * as store from "@/prototype/services/store";
import { __initModeForTest } from "@/prototype/services/mode";
import { appApi, getAccessToken, setAccessToken, refreshAccess } from "@/prototype/services/live/http";
import { logout } from "@/prototype/services/api/session";

const LIVE = { demo_allowed: false, estate_enabled: true, api_version: "v1", estate: null };
const H1 = { id: "h1", unit_code: "C-12", estate_name: "Estora Residence", role: "owner", status: "active" };
const H2 = { id: "h2", unit_code: "D-7", estate_name: "Estora Residence", role: "tenant_lead", status: "active" };
const INV = { id: "m9", unit_code: "C-12", estate_name: "Estora Residence", role: "adult_member", expires_at: "2026-12-17T03:00:00+00:00" };
const OWNER_ROW = {
  id: "m1", name: "Rina", role: "owner", status: "active", phone_masked: "+62812****7890",
  permissions: ["bills.pay", "bills.view", "guests.invite", "members.manage", "sos.send"], valid_until: null, version: 1,
};
const BUDI = {
  id: "m2", name: "Budi", role: "adult_member", status: "active", phone_masked: "+62813****2222",
  permissions: ["guests.invite", "sos.send"], valid_until: null, version: 3,
};

const ok = (config, data, status = 200) => ({ data, status, statusText: "OK", headers: {}, config, request: {} });
const fail = (config, status, data) =>
  Promise.reject(new AxiosError(`HTTP ${status}`, "ERR_BAD_REQUEST", config, {}, {
    data, status, statusText: "", headers: {}, config,
  }));

// Server tiruan: `world` bisa diubah uji; `routes` menimpa jawaban per "METODE /url".
let calls;
let world;
let routes;
const DEFAULT = {
  "POST /auth/otp/request": (c) => ok(c, { sent: true, masked: "+62812****7890", dev_code: null, message: "Bila nomor terdaftar, kode dikirim lewat WhatsApp." }),
  "POST /auth/otp/verify": (c) => ok(c, { access_token: `akses-${Date.now()}`, expires_in: 900, profile: { name: "Rina", phone_masked: "+62812****7890" } }),
  "POST /auth/logout": (c) => ok(c, "", 204),
  "GET /me": (c) => ok(c, { profile: { name: "Rina", phone_masked: "+62812****7890" }, capabilities: { resident: true, buyer: false, partner: false }, households: world.households }),
  "GET /me/invitations": (c) => ok(c, { items: world.invitations }),
  "GET /households/h1/members": (c) => ok(c, { items: world.members }),
};
function server() {
  calls = [];
  appApi.defaults.adapter = async (config) => {
    const call = {
      method: config.method.toUpperCase(),
      url: config.url,
      body: config.data ? JSON.parse(config.data) : undefined,
      key: config.headers["Idempotency-Key"],
      params: config.params,
    };
    calls.push(call);
    const h = routes[`${call.method} ${call.url}`] || DEFAULT[`${call.method} ${call.url}`];
    return h ? h(config, call) : fail(config, 404, { code: "not_found" });
  };
}
const sent = (method, url) => calls.filter((c) => c.method === method && c.url === url);

const Where = () => {
  const l = useLocation();
  return <div data-testid="where">{`${l.pathname}${l.search}`}</div>;
};
const mount = (path) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Where />
      <Routes><Route path="/app/*" element={<PrototypeApp hostname="app.contoh.id" />} /></Routes>
    </MemoryRouter>
  );
const where = () => screen.getByTestId("where").textContent;
const type = (el, v) => fireEvent.change(el, { target: { value: v } });
const click = (el) => fireEvent.click(el);

let online = true;
Object.defineProperty(window.navigator, "onLine", { configurable: true, get: () => online });
const goOnline = (v) => act(() => {
  online = v;
  window.dispatchEvent(new Event(v ? "online" : "offline"));
});

let getState;
beforeEach(async () => {
  window.localStorage.clear();
  window.sessionStorage.clear();
  online = true;
  world = { households: [H1], invitations: [], members: [OWNER_ROW, BUDI] };
  routes = {};
  server();
  __initModeForTest(LIVE);
  try { await logout(); } catch (e) { /* sesi live uji sebelumnya */ }
  setAccessToken(null);
  calls = [];
  getState = jest.spyOn(store, "getState");
});
afterEach(() => {
  getState.mockRestore();
  if (!online) goOnline(true);
});

async function loginWithPhone() {
  type(screen.getByLabelText("Nomor WhatsApp"), "0812-3456-7890");
  click(screen.getByRole("button", { name: /Kirim kode/ }));
}

test("login live: OTP -> verifikasi -> /app/warga", async () => {
  routes["POST /auth/otp/request"] = (c) =>
    ok(c, { sent: true, masked: "+62812****7890", dev_code: "654321", message: "Bila nomor terdaftar, kode dikirim lewat WhatsApp." });
  mount("/app/masuk");
  await loginWithPhone();
  const otp = await screen.findByLabelText("Kode OTP 6 angka");
  expect(screen.getByText("+62812****7890")).toBeTruthy();
  expect(screen.getByText("654321")).toBeTruthy(); // dev_code dari server ditampilkan
  expect(screen.queryByText(/Kode apa pun diterima/)).toBeNull(); // teks demo tidak di live
  type(otp, "654321");
  await waitFor(() => expect(where()).toBe("/app/warga"));
  expect(await screen.findByText("C-12")).toBeTruthy();
  expect(screen.getByText("Estora Residence")).toBeTruthy();
  expect(screen.getByText("Pemilik")).toBeTruthy();
  expect(screen.getByText("Aktif")).toBeTruthy();
  expect(sent("POST", "/auth/otp/verify")[0].body).toMatchObject({ phone: "0812-3456-7890", code: "654321" });
  expect(getState).not.toHaveBeenCalled(); // store demo tidak dibaca dalam mode live
});

test("login live dengan kode pengelola 8 digit", async () => {
  mount("/app/masuk");
  await loginWithPhone();
  await screen.findByLabelText("Kode OTP 6 angka");
  click(screen.getByRole("button", { name: "Pakai kode dari pengelola" }));
  const staff = screen.getByLabelText("Kode dari pengelola 8 angka");
  expect(document.querySelectorAll('[data-testid="otp-slot"]').length).toBe(8);
  type(staff, "1234-5678");
  await waitFor(() => expect(where()).toBe("/app/warga"));
  expect(sent("POST", "/auth/otp/verify").map((c) => c.body.code)).toEqual(["12345678"]);
  expect(getState).not.toHaveBeenCalled();
});

const settle = () => act(() => new Promise((r) => setTimeout(r, 30)));

test("kode ditolak: ketukan tambahan pada kotak penuh tidak memverifikasi ulang", async () => {
  routes["POST /auth/otp/verify"] = (c) => fail(c, 400, { code: "invalid_code" });
  mount("/app/masuk");
  await loginWithPhone();
  const otp = await screen.findByLabelText("Kode OTP 6 angka");
  type(otp, "000000");
  expect((await screen.findByRole("alert")).textContent).toContain("Kode salah atau sudah tidak berlaku.");
  await waitFor(() => expect(otp).toBeEnabled());
  // jsdom tidak menegakkan maxLength: ketukan ke-7 sampai ke onChange, seperti keyboard yang mengabaikannya.
  type(otp, "0000001");
  type(otp, "1000000"); // ketukan di depan kode: tidak boleh menggeser kode lalu mengirimnya
  await settle();
  expect(sent("POST", "/auth/otp/verify")).toHaveLength(1);
  expect(otp).toHaveValue("000000");
  expect(otp).toHaveAttribute("maxlength", "6"); // peramban sungguhan menolak ketukan ke-7
});

test("tempel kode berpemisah ke kotak 8 angka: hanya angka, dipotong 8", async () => {
  mount("/app/masuk");
  await loginWithPhone();
  await screen.findByLabelText("Kode OTP 6 angka");
  click(screen.getByRole("button", { name: "Pakai kode dari pengelola" }));
  const staff = screen.getByLabelText("Kode dari pengelola 8 angka");
  fireEvent.paste(staff, { clipboardData: { getData: () => "Kode: 1234-5678-9" } });
  await waitFor(() => expect(where()).toBe("/app/warga"));
  expect(sent("POST", "/auth/otp/verify").map((c) => c.body.code)).toEqual(["12345678"]);
  expect(staff).toHaveAttribute("maxlength", "8"); // tempel tidak terpotong maxLength
});

test("tanpa rumah tangga -> /app/undangan; terima -> /app/warga", async () => {
  world.households = [];
  world.invitations = [INV];
  routes["POST /invitations/m9/accept"] = (c) => {
    world.households = [{ ...H1, role: "adult_member" }];
    world.invitations = [];
    return ok(c, { household: world.households[0], member_id: "m9" });
  };
  mount("/app/masuk");
  await loginWithPhone();
  type(await screen.findByLabelText("Kode OTP 6 angka"), "111111");
  await waitFor(() => expect(where()).toBe("/app/undangan"));
  const card = (await screen.findByText("C-12")).closest("li");
  expect(within(card).getByText("Estora Residence")).toBeTruthy();
  expect(within(card).getByText("Anggota dewasa")).toBeTruthy();
  expect(within(card).getByText(/17 Des 2026/)).toBeTruthy();
  expect(screen.getByText(/pdp-2026-12/)).toBeTruthy();
  click(within(card).getByRole("button", { name: /Terima/ }));
  await waitFor(() => expect(where()).toBe("/app/warga"));
  const [accept] = sent("POST", "/invitations/m9/accept");
  expect(accept.body).toEqual({ consent: { text_version: "pdp-2026-12" } });
  expect(accept.key).toMatch(/^[0-9a-f-]{36}$/);
  expect(await screen.findByText("Anggota dewasa")).toBeTruthy();
  expect(screen.getByText("C-12")).toBeTruthy();
});

test("beranda: kartu undangan tertunda dan tautan anggota per rumah", async () => {
  setAccessToken("akses-uji");
  world.households = [H1, H2];
  world.invitations = [INV];
  mount("/app/warga");
  expect(await screen.findByText("D-7")).toBeTruthy();
  expect(screen.getByText("Penyewa utama")).toBeTruthy();
  expect(await screen.findByText(/1 undangan menunggu/)).toBeTruthy();
  expect(screen.getByRole("link", { name: /Lihat undangan/ }).getAttribute("href")).toBe("/app/undangan");
  const links = screen.getAllByRole("link", { name: /Anggota rumah/ }).map((a) => a.getAttribute("href"));
  expect(links).toEqual(["/app/warga/anggota?rumah=h1", "/app/warga/anggota?rumah=h2"]);
});

test("penyewa tanpa tanggal berlaku: tombol kirim nonaktif", async () => {
  setAccessToken("akses-uji");
  mount("/app/warga/anggota?rumah=h1");
  click(await screen.findByRole("button", { name: "Undang anggota" }));
  type(screen.getByLabelText("Nama"), "Sari");
  type(screen.getByLabelText("Nomor WhatsApp"), "0813-1111-2222");
  const submit = screen.getByRole("button", { name: "Kirim undangan" });
  expect(submit).toBeEnabled();
  type(screen.getByLabelText("Peran"), "tenant_member");
  expect(submit).toBeDisabled();
  expect(screen.getByText("Penyewa dan ART wajib punya tanggal akhir.")).toBeTruthy();
  type(screen.getByLabelText(/Berlaku sampai/), "2027-06-30");
  expect(submit).toBeEnabled();
  click(submit);
  await waitFor(() => expect(sent("POST", "/households/h1/members")).toHaveLength(1));
  const [invite] = sent("POST", "/households/h1/members");
  expect(invite.body).toEqual({
    full_name: "Sari", phone: "0813-1111-2222", role: "tenant_member", resides: true,
    permissions: ["guests.invite", "sos.send"], valid_until: "2027-06-30",
  });
});

test("izin dibatasi peran; peran yang ditawarkan tanpa owner dan anak", async () => {
  setAccessToken("akses-uji");
  routes["POST /households/h1/members"] = (c, call) => ok(c, { ...BUDI, id: "m3", name: call.body.full_name, status: "invited" }, 201);
  mount("/app/warga/anggota?rumah=h1");
  click(await screen.findByRole("button", { name: "Undang anggota" }));
  const roles = Array.from(screen.getByLabelText("Peran").options).map((o) => [o.value, o.textContent]);
  expect(roles).toEqual([
    ["co_owner", "Pemilik bersama"], ["adult_member", "Anggota dewasa"], ["tenant_lead", "Penyewa utama"],
    ["tenant_member", "Anggota penyewa"], ["helper", "Asisten rumah tangga"],
  ]);
  const perms = () => screen.getAllByRole("checkbox").map((c) => c.getAttribute("aria-label") || c.closest("label").textContent);
  type(screen.getByLabelText("Peran"), "helper");
  expect(perms()).toEqual(["Tinggal di rumah ini", "Kirim SOS"]);
  type(screen.getByLabelText("Peran"), "co_owner");
  expect(perms()).toEqual(["Tinggal di rumah ini", "Lihat tagihan", "Bayar tagihan", "Kelola anggota", "Undang tamu", "Kirim SOS"]);
  click(screen.getByLabelText("Tinggal di rumah ini"));
  expect(perms()).not.toContain("Undang tamu"); // pemilik bersama tidak tinggal: tanpa undang tamu
  click(screen.getByLabelText("Bayar tagihan"));
  type(screen.getByLabelText("Nama"), "Dewi");
  type(screen.getByLabelText("Nomor WhatsApp"), "0814-3333-4444");
  click(screen.getByRole("button", { name: "Kirim undangan" }));
  await waitFor(() => expect(sent("POST", "/households/h1/members")).toHaveLength(1));
  expect(sent("POST", "/households/h1/members")[0].body).toEqual({
    full_name: "Dewi", phone: "0814-3333-4444", role: "co_owner", resides: false,
    permissions: ["bills.view", "members.manage", "sos.send"],
  });
  expect(await screen.findByText("Undangan terkirim ke Dewi.")).toBeTruthy();
});

test("luring: tombol undang nonaktif dengan alasan", async () => {
  setAccessToken("akses-uji");
  world.invitations = [INV];
  goOnline(false);
  const view = mount("/app/warga/anggota?rumah=h1");
  const invite = await screen.findByRole("button", { name: "Undang anggota" });
  expect(invite).toBeDisabled();
  expect(invite).toHaveAccessibleDescription("Sedang luring");
  expect(await screen.findByRole("button", { name: "Cabut akses Budi" })).toBeDisabled(); // data dibaca walau luring
  goOnline(true);
  expect(invite).toBeEnabled();
  expect(screen.queryByText("Sedang luring")).toBeNull();
  view.unmount();
  goOnline(false);
  mount("/app/undangan");
  const accept = await screen.findByRole("button", { name: /Terima/ });
  expect(accept).toBeDisabled();
  expect(accept).toHaveAccessibleDescription("Sedang luring");
  click(accept);
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]); // tanpa antrean diam-diam
});

test("estate_enabled false -> pesan belum aktif", async () => {
  __initModeForTest({ ...LIVE, estate_enabled: false });
  setAccessToken("akses-uji");
  const a = mount("/app/warga");
  expect(screen.getByText("Aplikasi penghuni belum aktif di kawasan ini")).toBeTruthy();
  a.unmount();
  mount("/app/masuk");
  expect(screen.getByText("Aplikasi penghuni belum aktif di kawasan ini")).toBeTruthy();
  expect(screen.queryByLabelText("Nomor WhatsApp")).toBeNull();
  expect(calls).toEqual([]);
});

test("galat state_conflict -> pesan muat ulang", async () => {
  setAccessToken("akses-uji");
  routes["DELETE /households/h1/members/m2"] = (c) =>
    fail(c, 409, { code: "state_conflict", detail: "Data sudah berubah. Muat ulang lalu coba lagi." });
  mount("/app/warga/anggota?rumah=h1");
  click(await screen.findByRole("button", { name: "Cabut akses Budi" }));
  const dialog = screen.getByRole("dialog", { name: "Cabut akses" });
  click(within(dialog).getByRole("button", { name: "Cabut akses" }));
  expect((await within(dialog).findByRole("alert")).textContent).toContain("Data sudah berubah, muat ulang");
  const [revoke] = sent("DELETE", "/households/h1/members/m2");
  expect(revoke.params).toEqual({ version: 3 });
  expect(revoke.key).toMatch(/^[0-9a-f-]{36}$/);
  await waitFor(() => expect(sent("GET", "/households/h1/members").length).toBeGreaterThanOrEqual(2)); // daftar dimuat ulang
});

test("pemilik tidak bisa dicabut dari aplikasi; penyewa utama hanya mengundang penyewa/ART", async () => {
  setAccessToken("akses-uji");
  world.households = [{ ...H1, role: "tenant_lead" }];
  mount("/app/warga/anggota?rumah=h1");
  click(await screen.findByRole("button", { name: "Undang anggota" }));
  expect(Array.from(screen.getByLabelText("Peran").options).map((o) => o.value)).toEqual(["tenant_member", "helper"]);
  expect(screen.queryByRole("button", { name: "Cabut akses Rina" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Cabut akses Budi" })).toBeNull(); // anggota dewasa di luar wewenang
});

test("sesi berakhir -> cache dibersihkan, ke /app/masuk", async () => {
  setAccessToken("akses-uji");
  mount("/app/warga");
  expect(await screen.findByText("C-12")).toBeTruthy();
  routes["POST /auth/refresh"] = (c) => fail(c, 401, { code: "unauthenticated" });
  await act(async () => { await refreshAccess().catch(() => {}); });
  await waitFor(() => expect(where()).toBe("/app/masuk"));
  // Login berikutnya (orang lain di perangkat yang sama) tidak melihat data lama dari cache.
  world.households = [H2];
  await loginWithPhone();
  type(await screen.findByLabelText("Kode OTP 6 angka"), "222222");
  await waitFor(() => expect(where()).toBe("/app/warga"));
  expect(await screen.findByText("D-7")).toBeTruthy();
  expect(screen.queryByText("C-12")).toBeNull();
});

test("muat ulang dengan perangkat tersimpan: refresh -> beranda; refresh ditolak -> /app/masuk", async () => {
  window.localStorage.setItem("rdg_device_id", "a".repeat(32));
  routes["POST /auth/refresh"] = (c) => ok(c, { access_token: "akses-baru", expires_in: 900, profile: { name: "Rina", phone_masked: null } });
  const a = mount("/app/warga");
  expect(await screen.findByText("C-12")).toBeTruthy();
  expect(sent("POST", "/auth/refresh")).toHaveLength(1);
  a.unmount();
  setAccessToken(null);
  routes["POST /auth/refresh"] = (c) => fail(c, 401, { code: "unauthenticated" });
  mount("/app/warga/anggota?rumah=h1");
  await waitFor(() => expect(where()).toBe("/app/masuk"));
  expect(screen.getByLabelText("Nomor WhatsApp")).toBeTruthy();
  expect(sent("POST", "/auth/refresh")).toHaveLength(2);
});

test("keluar: sesi dibuang dan kembali ke /app/masuk", async () => {
  setAccessToken("akses-uji");
  mount("/app/warga");
  click(await screen.findByRole("button", { name: "Keluar" }));
  await waitFor(() => expect(where()).toBe("/app/masuk"));
  expect(sent("POST", "/auth/logout")).toHaveLength(1);
  expect(getAccessToken()).toBeNull();
});

test("keluar gagal (5xx): tetap masuk, pesan galat, perangkat belum dicabut", async () => {
  setAccessToken("akses-uji");
  routes["POST /auth/logout"] = (c) => fail(c, 503, { code: "estate_not_ready" });
  mount("/app/warga");
  const leave = await screen.findByRole("button", { name: "Keluar" });
  click(leave);
  expect((await screen.findByRole("alert")).textContent).toContain("Layanan sedang pemeliharaan");
  expect(where()).toBe("/app/warga");
  expect(getAccessToken()).toBe("akses-uji");
  expect(screen.getByText("C-12")).toBeTruthy();
  expect(leave).toBeEnabled();
});

test("keluar dengan cookie yang sudah tidak berlaku (401): dianggap keluar", async () => {
  setAccessToken("akses-uji");
  routes["POST /auth/logout"] = (c) => fail(c, 401, { code: "unauthenticated" });
  mount("/app/warga");
  click(await screen.findByRole("button", { name: "Keluar" }));
  await waitFor(() => expect(where()).toBe("/app/masuk"));
  expect(getAccessToken()).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("luring: tombol keluar nonaktif dengan alasan", async () => {
  setAccessToken("akses-uji");
  goOnline(false);
  mount("/app/warga");
  const leave = await screen.findByRole("button", { name: "Keluar" });
  expect(leave).toBeDisabled();
  expect(leave).toHaveAccessibleDescription("Sedang luring");
  click(leave);
  await settle();
  expect(sent("POST", "/auth/logout")).toHaveLength(0);
  expect(where()).toBe("/app/warga");
  goOnline(true);
  expect(leave).toBeEnabled();
});
