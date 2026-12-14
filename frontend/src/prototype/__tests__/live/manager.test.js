import React, { act } from "react";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import { AxiosError } from "axios";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import api from "@/services/apiClient";
import PrototypeApp from "@/prototype/PrototypeApp";
import * as store from "@/prototype/services/store";
import * as liveHooks from "@/prototype/lib/useLive";
import { __initModeForTest } from "@/prototype/services/mode";
import { appApi } from "@/prototype/services/live/http";

// Layar pengelola live (Task 15): sesi staf = `apiClient` yang ada; server tiruan di adapter axios-nya.
const LIVE = { demo_allowed: false, estate_enabled: true, api_version: "v1", estate: null };
const M = "/manager/v1";
const UUID = /^[0-9a-f-]{36}$/;

const ESTATE = {
  id: "e1", code: "EST-1", name: "Estora Residence", kind: "perumahan", timezone: "Asia/Jakarta",
  status: "setup", go_live_period: null, project_id: "p1", version: 3, escalation_contacts: [],
  settings: { due_day: 10 },
};
const CONTACT = { id: "c1", name: "Pak Joko", phone_e164: "+6281234567890", kind: "on_call_manager", order: 0, user_id: null };
const GAPS = {
  has_scope: true, has_operator_term: false, has_book: true, has_go_live_period: false,
  has_escalation_contact: true, missing: ["term", "go_live_period"], can_activate: false,
};
const READY = {
  has_scope: true, has_operator_term: true, has_book: true, has_go_live_period: true,
  has_escalation_contact: true, missing: [], can_activate: true,
};
const OPERATOR = {
  id: "o1", kind: "badan_pengelola", legal_name: "PT Estora Kelola",
  tax_profile: { is_pkp: true, pkp_since: null, npwp_masked: null }, bank_accounts: [], version: 1,
};
const hh = (id, unit, status, source, batch = null, invited = status !== "pending_activation") => ({
  id, estate_id: "e1", unit_id: `u-${id}`, unit_code: unit, status, status_reason: null, occupancy: "owner_occupied",
  ipl_start_period: "2027-01", onboarding: { source, invite_batch_id: batch }, started_on: "2026-11-01", ended_on: null,
  owner_invite_open: invited, version: 2,
});
const RINA = {
  id: "m1", person_id: "p1", full_name: "Rina", phone_masked: "+62812****7890", role: "owner", resides: true,
  permissions: ["bills.pay", "bills.view", "guests.invite", "members.manage", "sos.send"], status: "active",
  valid_from: null, valid_until: null, invite_status: null, invite_expires_at: null,
};
const CODE = "48213579";

const ok = (config, data, status = 200) => ({ data, status, statusText: "OK", headers: {}, config, request: {} });
const fail = (config, status, data) =>
  Promise.reject(new AxiosError(`HTTP ${status}`, "ERR_BAD_REQUEST", config, {}, {
    data, status, statusText: "", headers: {}, config,
  }));
const offline = (config) => Promise.reject(new AxiosError("Network Error", "ERR_NETWORK", config, {}));
const inTenMinutes = () => new Date(Date.now() + 10 * 60 * 1000).toISOString();

// Server staf tiruan: `world` bisa diubah uji; `routes` menimpa jawaban per "METODE /url".
let calls;
let world;
let routes;
const DEFAULT = {
  [`GET ${M}/estates`]: (c) => ok(c, { items: world.estates }),
  [`GET ${M}/estates/e1/setup-status`]: (c) => ok(c, world.status),
  [`GET ${M}/estates/e2/setup-status`]: (c) => ok(c, world.status),
  [`GET ${M}/estates/e1/scopes`]: (c) => ok(c, { items: world.scopes }),
  [`GET ${M}/estates/e2/scopes`]: (c) => ok(c, { items: [] }),
  [`GET ${M}/operators`]: (c) => ok(c, { items: world.operators }),
  [`GET ${M}/estates/e1/books`]: (c) => ok(c, { items: world.books }),
  [`GET ${M}/estates/e2/books`]: (c) => ok(c, { items: [] }),
  [`GET ${M}/estates/e1/households`]: (c, call) =>
    ok(c, { items: world.households.filter((h) => !call.params.status || h.status === call.params.status), next_cursor: null }),
  [`GET ${M}/estates/e1/pending-links`]: (c) => ok(c, { items: world.links }),
  [`GET ${M}/estates/e1/invite-batches`]: (c, call) =>
    ok(c, { items: world.batches.filter((b) => !call.params.status || b.status === call.params.status) }),
  [`GET ${M}/households/h1`]: (c) => ok(c, { ...world.households.find((h) => h.id === "h1"), members: world.members }),
};
function server() {
  calls = [];
  api.defaults.adapter = async (config) => {
    const call = {
      method: config.method.toUpperCase(),
      url: config.url,
      body: config.data ? JSON.parse(config.data) : undefined,
      key: config.headers["Idempotency-Key"],
      params: config.params || {},
    };
    calls.push(call);
    const h = routes[`${call.method} ${call.url}`] || DEFAULT[`${call.method} ${call.url}`];
    return h ? h(config, call) : fail(config, 404, { code: "not_found" });
  };
  // Layar pengelola tidak memakai klien warga.
  appApi.defaults.adapter = async (config) => {
    calls.push({ method: config.method.toUpperCase(), url: `resident:${config.url}` });
    return fail(config, 404, { code: "not_found" });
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
const region = (name) => screen.findByRole("region", { name });
const storageText = () => JSON.stringify({ ...window.localStorage }) + JSON.stringify({ ...window.sessionStorage });

let getState;
let clients;
beforeEach(() => {
  window.localStorage.clear();
  window.sessionStorage.clear();
  world = {
    estates: [ESTATE], status: GAPS, scopes: [], operators: [OPERATOR], books: [], links: [], members: [RINA], batches: [],
    households: [hh("h1", "C-12", "active", "bast_live")],
  };
  routes = {};
  server();
  __initModeForTest(LIVE);
  getState = jest.spyOn(store, "getState");
  // Cache react-query layar live: dipakai untuk memastikan kode masuk tidak tertinggal di sana.
  clients = jest.spyOn(liveHooks, "createLiveQueryClient");
});
afterEach(() => {
  getState.mockRestore();
  clients.mockRestore();
});

test("setup: butir missing tampil; Aktifkan nonaktif sampai can_activate", async () => {
  mount("/app/pengelola/setup");
  const missing = await screen.findByRole("list", { name: "Butir yang kurang" });
  expect(within(missing).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
    "Ketentuan operator", "Periode mulai tagihan",
  ]);
  const activate = screen.getByRole("button", { name: "Aktifkan" });
  expect(activate).toBeDisabled();

  routes[`PATCH ${M}/estates/e1`] = (c, call) => {
    world.estates = [{ ...ESTATE, go_live_period: call.body.go_live_period, version: 4, escalation_contacts: [CONTACT] }];
    world.status = READY;
    return ok(c, world.estates[0]);
  };
  const golive = within(await region("Periode mulai tagihan"));
  type(golive.getByLabelText("Bulan mulai tagihan"), "2027-01");
  click(golive.getByRole("button", { name: "Simpan periode" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Aktifkan" })).toBeEnabled());
  const [patch] = sent("PATCH", `${M}/estates/e1`);
  expect(patch.body).toEqual({ version: 3, go_live_period: "2027-01" });
  expect(patch.key).toMatch(UUID);
  expect(screen.queryByRole("list", { name: "Butir yang kurang" })).toBeNull();
  expect(screen.getByText("Semua syarat aktivasi terpenuhi.")).toBeTruthy();

  routes[`POST ${M}/estates/e1/activate`] = (c) => {
    world.estates = [{ ...world.estates[0], status: "active", version: 5 }];
    return ok(c, world.estates[0]);
  };
  click(screen.getByRole("button", { name: "Aktifkan" }));
  expect(await screen.findByText("Kawasan sudah aktif.")).toBeTruthy();
  const [act1] = sent("POST", `${M}/estates/e1/activate`);
  expect(act1.body).toEqual({ version: 4 });
  expect(act1.key).toMatch(UUID);
  expect(act1.key).not.toBe(patch.key);
  expect(screen.queryByRole("button", { name: "Aktifkan" })).toBeNull();
  expect(calls.filter((c) => c.url.startsWith("resident:"))).toEqual([]);
  expect(getState).not.toHaveBeenCalled(); // store demo tidak dibaca
});

test("rekening: hanya nomor masked yang tampil setelah simpan", async () => {
  routes[`POST ${M}/operators/o1/bank-accounts`] = (c) => {
    world.operators = [{
      ...OPERATOR, version: 2,
      bank_accounts: [{ id: "ba1", bank_code: "BCA", number_masked: "******7890", holder_name: "PT Estora Kelola", purpose: "collection" }],
    }];
    return ok(c, world.operators[0]);
  };
  mount("/app/pengelola/setup");
  const op = within(await region("Operator, rekening, dan PKP"));
  expect(await op.findByText("PT Estora Kelola")).toBeTruthy();
  const number = op.getByLabelText("Nomor rekening");
  expect(number).toHaveAttribute("autocomplete", "off");
  type(op.getByLabelText("Kode bank"), "BCA");
  type(number, "1234567890");
  type(op.getByLabelText("Nama pemilik rekening"), "PT Estora Kelola");
  click(op.getByRole("button", { name: "Simpan rekening" }));
  expect(await op.findByText(/\*{6}7890/)).toBeTruthy();
  const [post] = sent("POST", `${M}/operators/o1/bank-accounts`);
  expect(post.body).toEqual({ bank_code: "BCA", number: "1234567890", holder_name: "PT Estora Kelola", purpose: "collection", version: 1 });
  expect(post.key).toMatch(UUID);
  await waitFor(() => expect(op.getByLabelText("Nomor rekening")).toHaveValue(""));
  expect(document.body.innerHTML).not.toContain("1234567890");
  expect(storageText()).not.toContain("1234567890");
});

test("batch: pilih 2 rumah tangga backfill -> buat -> kirim -> status terkirim", async () => {
  world.households = [
    hh("h1", "A-1", "pending_activation", "bast_backfill"),
    hh("h2", "A-2", "pending_activation", "bast_backfill"),
    hh("h3", "B-1", "active", "bast_live"),
  ];
  const batch = { id: "bt1", estate_id: "e1", household_ids: ["h1", "h2"], status: "draft", sent_count: 0, version: 1 };
  routes[`POST ${M}/estates/e1/invite-batches`] = (c) => {
    world.batches = [batch];
    return ok(c, batch, 201);
  };
  routes[`POST ${M}/estates/e1/invite-batches/bt1/send`] = (c) => {
    world.households = world.households.map((h) => (
      h.id === "h3" ? h : { ...h, onboarding: { source: "bast_backfill", invite_batch_id: "bt1" }, owner_invite_open: true }
    ));
    world.batches = [{ ...batch, status: "sent", sent_count: 2, version: 3 }];
    return ok(c, world.batches[0]);
  };
  mount("/app/pengelola/rumah-tangga");
  click(await screen.findByRole("checkbox", { name: "Pilih A-1" }));
  expect(screen.getByText("B-1")).toBeTruthy();
  expect(screen.queryByRole("checkbox", { name: "Pilih B-1" })).toBeNull(); // bukan backfill
  const create = screen.getByRole("button", { name: "Buat batch undangan" });
  click(screen.getByRole("checkbox", { name: "Pilih A-1" })); // batal pilih
  expect(create).toBeDisabled();
  expect(screen.getByText("0 rumah tangga dipilih")).toBeTruthy();
  click(screen.getByRole("checkbox", { name: "Pilih A-1" }));
  click(screen.getByRole("checkbox", { name: "Pilih A-2" }));
  expect(screen.getByText("2 rumah tangga dipilih")).toBeTruthy();
  click(create);
  const card = within(await region("Batch undangan"));
  expect(await card.findByText("Draf")).toBeTruthy();
  const [made] = sent("POST", `${M}/estates/e1/invite-batches`);
  expect(made.body).toEqual({ household_ids: ["h1", "h2"] });
  expect(made.key).toMatch(UUID);
  click(card.getByRole("button", { name: "Kirim undangan" }));
  expect(await card.findByText("Terkirim")).toBeTruthy();
  expect(card.getByText("2 undangan terkirim")).toBeTruthy();
  const [send] = sent("POST", `${M}/estates/e1/invite-batches/bt1/send`);
  expect(send.body).toEqual({});
  expect(send.key).toMatch(UUID);
  expect(send.key).not.toBe(made.key);
  await waitFor(() => expect(screen.queryByRole("checkbox", { name: "Pilih A-1" })).toBeNull()); // sudah diundang
});

test("batch: undangan pemilik kedaluwarsa (live atau batch lama) bisa diundang lagi; undangan terbuka tidak (I-1)", async () => {
  world.households = [
    hh("h1", "A-1", "pending_activation", "bast_live", null, false), // undangan otomatis BAST kedaluwarsa
    hh("h2", "A-2", "pending_activation", "bast_backfill", "bt0", false), // undangan batch lama kedaluwarsa
    hh("h3", "A-3", "pending_activation", "bast_live", null, true), // undangan pemilik masih berlaku
    hh("h4", "A-4", "pending_activation", "bast_backfill", "bt0", true),
  ];
  const batch = { id: "bt1", estate_id: "e1", household_ids: ["h1", "h2"], status: "draft", sent_count: 0, version: 1 };
  routes[`POST ${M}/estates/e1/invite-batches`] = (c) => ok(c, batch, 201);
  mount("/app/pengelola/rumah-tangga");
  click(await screen.findByRole("checkbox", { name: "Pilih A-1" }));
  click(screen.getByRole("checkbox", { name: "Pilih A-2" }));
  expect(screen.queryByRole("checkbox", { name: "Pilih A-3" })).toBeNull();
  expect(screen.queryByRole("checkbox", { name: "Pilih A-4" })).toBeNull();
  expect(screen.getAllByText("Undangan pemilik sebelumnya tidak berlaku lagi.")).toHaveLength(2);
  expect(screen.getAllByText("Undangan pemilik terkirim, menunggu diterima.")).toHaveLength(2);
  click(screen.getByRole("button", { name: "Buat batch undangan" }));
  expect(await within(await region("Batch undangan")).findByText("Draf")).toBeTruthy();
  expect(sent("POST", `${M}/estates/e1/invite-batches`)[0].body).toEqual({ household_ids: ["h1", "h2"] });
});

test("kode step_up tanpa alasan: tombol nonaktif; kode tampil sekali lalu hilang saat ditutup", async () => {
  routes[`POST ${M}/households/h1/members/m1/login-code`] = (c) =>
    ok(c, { code: CODE, expires_at: inTenMinutes(), ttl_minutes: 10, login_with: "+62812****7890", replayed: false });
  mount("/app/pengelola/rumah-tangga?rumah=h1");
  expect(await screen.findByText("+62812****7890")).toBeTruthy(); // nomor anggota masked
  click(screen.getByRole("button", { name: "Buat kode masuk untuk Rina" }));
  const sheet = within(screen.getByRole("dialog", { name: "Kode masuk anggota" }));
  const issue = sheet.getByRole("button", { name: "Buat kode" });
  expect(issue).toBeEnabled(); // login: alasan opsional
  click(sheet.getByLabelText("Verifikasi ulang (step-up)"));
  expect(issue).toBeDisabled();
  type(sheet.getByLabelText(/Alasan/), "HP baru");
  expect(issue).toBeDisabled(); // < 10 karakter
  type(sheet.getByLabelText(/Alasan/), "Warga ganti HP, OTP tidak sampai");
  expect(issue).toBeEnabled();
  click(issue);
  expect(await sheet.findByText(CODE)).toBeTruthy();
  expect(sheet.getByText(/jangan kirim lewat kanal umum/)).toBeTruthy();
  expect(sheet.getByRole("timer").textContent).toMatch(/Berlaku (10:00|09:5\d)/);
  const [post] = sent("POST", `${M}/households/h1/members/m1/login-code`);
  expect(post.body).toEqual({ purpose: "step_up", reason: "Warga ganti HP, OTP tidak sampai" });
  expect(post.key).toMatch(UUID);

  click(sheet.getByRole("button", { name: "Selesai" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByText(CODE)).toBeNull();
  expect(document.body.innerHTML).not.toContain(CODE);
  expect(storageText()).not.toContain(CODE);
  // Kode tidak tertinggal di cache react-query (kueri maupun mutasi).
  const client = clients.mock.results[0].value;
  expect(JSON.stringify(client.getQueryCache().getAll().map((q) => q.state))).not.toContain(CODE);
  expect(client.getMutationCache().getAll()).toEqual([]);

  // Dibuka lagi: formulir baru, kode lama tidak ditampilkan lagi.
  click(screen.getByRole("button", { name: "Buat kode masuk untuk Rina" }));
  const again = within(screen.getByRole("dialog", { name: "Kode masuk anggota" }));
  expect(again.getByRole("button", { name: "Buat kode" })).toBeEnabled();
  expect(again.queryByText(CODE)).toBeNull();
});

test("putar ulang (replayed) tidak menampilkan kode dan menyarankan buat baru", async () => {
  let n = 0;
  routes[`POST ${M}/households/h1/members/m1/login-code`] = (c) => {
    n += 1;
    if (n === 1) return offline(c); // tersimpan di server, jawabannya hilang di jalan
    if (n === 2) return ok(c, { replayed: true, expires_at: inTenMinutes(), ttl_minutes: 10 });
    return ok(c, { code: CODE, expires_at: inTenMinutes(), ttl_minutes: 10, login_with: "+62812****7890", replayed: false });
  };
  mount("/app/pengelola/rumah-tangga?rumah=h1");
  click(await screen.findByRole("button", { name: "Buat kode masuk untuk Rina" }));
  const sheet = within(screen.getByRole("dialog", { name: "Kode masuk anggota" }));
  click(sheet.getByRole("button", { name: "Buat kode" }));
  expect((await sheet.findByRole("alert")).textContent).toContain("Tidak ada koneksi. Coba lagi.");
  click(sheet.getByRole("button", { name: "Buat kode" })); // coba lagi: kunci yang sama
  expect(
    await sheet.findByText("Kode sudah dibuat untuk permintaan ini dan tidak bisa ditampilkan lagi. Buat kode baru.")
  ).toBeTruthy();
  expect(sheet.queryByRole("timer")).toBeNull();
  const posts = () => sent("POST", `${M}/households/h1/members/m1/login-code`);
  expect(posts()).toHaveLength(2);
  expect(posts()[1].key).toBe(posts()[0].key);

  click(sheet.getByRole("button", { name: "Buat kode baru" }));
  expect(await sheet.findByText(CODE)).toBeTruthy();
  expect(posts()).toHaveLength(3);
  expect(posts()[2].key).toMatch(UUID);
  expect(posts()[2].key).not.toBe(posts()[0].key); // kunci baru untuk kode baru
  expect(posts().map((p) => p.body)).toEqual([{ purpose: "login" }, { purpose: "login" }, { purpose: "login" }]);
});

test("ketukan ganda pada Buat kode: satu permintaan, kode tidak ditimpa jawaban putar ulang", async () => {
  routes[`POST ${M}/households/h1/members/m1/login-code`] = (c) =>
    ok(c, { code: CODE, expires_at: inTenMinutes(), ttl_minutes: 10, login_with: null, replayed: false });
  mount("/app/pengelola/rumah-tangga?rumah=h1");
  click(await screen.findByRole("button", { name: "Buat kode masuk untuk Rina" }));
  const sheet = within(screen.getByRole("dialog", { name: "Kode masuk anggota" }));
  const issue = sheet.getByRole("button", { name: "Buat kode" });
  // Dua ketukan dalam satu giliran render: tombol belum sempat nonaktif.
  act(() => {
    issue.click();
    issue.click();
  });
  expect(await sheet.findByText(CODE)).toBeTruthy();
  expect(sent("POST", `${M}/households/h1/members/m1/login-code`)).toHaveLength(1);
});

test("staf belum masuk (401): tautan ke /login, tanpa pengalihan otomatis", async () => {
  routes[`GET ${M}/estates`] = (c) => fail(c, 401, { detail: "Not authenticated" });
  mount("/app/pengelola/setup");
  const link = await screen.findByRole("link", { name: "Masuk ke aplikasi staf" });
  expect(link.getAttribute("href")).toBe("/login");
  await act(() => new Promise((r) => setTimeout(r, 30)));
  expect(where()).toBe("/app/pengelola/setup");
  expect(sent("GET", `${M}/estates`)).toHaveLength(1); // tidak diulang terus
});

test("tanpa kawasan: langkah pertama Buat kawasan", async () => {
  world.estates = [];
  routes[`POST ${M}/estates`] = (c, call) => {
    world.estates = [{ ...ESTATE, ...call.body, version: 1 }];
    return ok(c, world.estates[0], 201);
  };
  mount("/app/pengelola/setup");
  const step = within(await region("Buat kawasan"));
  const submit = step.getByRole("button", { name: "Buat kawasan" });
  expect(submit).toBeDisabled();
  type(step.getByLabelText("ID proyek"), "p1");
  type(step.getByLabelText("Kode kawasan"), "est-1");
  type(step.getByLabelText("Nama kawasan"), "Estora Residence");
  expect(submit).toBeEnabled();
  click(submit);
  expect(await screen.findByRole("list", { name: "Butir yang kurang" })).toBeTruthy();
  const [post] = sent("POST", `${M}/estates`);
  expect(post.body).toEqual({ project_id: "p1", code: "EST-1", name: "Estora Residence", kind: "perumahan", timezone: "Asia/Jakarta" });
  expect(post.key).toMatch(UUID);
});

test("beberapa kawasan: pilih dulu, baru status setup dimuat", async () => {
  world.estates = [ESTATE, { ...ESTATE, id: "e2", code: "EST-2", name: "Estora Hills" }];
  mount("/app/pengelola/setup");
  const pick = await screen.findByLabelText("Kawasan");
  expect(Array.from(pick.options).map((o) => o.textContent)).toEqual(["Pilih kawasan", "Estora Residence (EST-1)", "Estora Hills (EST-2)"]);
  expect(calls.filter((c) => c.url.includes("setup-status"))).toEqual([]);
  type(pick, "e2");
  await waitFor(() => expect(sent("GET", `${M}/estates/e2/setup-status`)).toHaveLength(1));
  expect(where()).toBe("/app/pengelola/setup?kawasan=e2");
  expect(sent("GET", `${M}/estates/e1/setup-status`)).toHaveLength(0);
});

test("tangguhkan hanya untuk rumah tangga aktif; menunggu aktivasi tanpa tombol (I-2)", async () => {
  world.households = [hh("h1", "C-12", "pending_activation", "bast_live", null, true)];
  world.members = [{ ...RINA, status: "invited", invite_status: "pending", invite_expires_at: "2026-12-20T03:00:00+00:00" }];
  mount("/app/pengelola/rumah-tangga?rumah=h1");
  expect(await screen.findByText("Menunggu aktivasi")).toBeTruthy();
  expect(screen.getByText(/^Undangan berlaku sampai /)).toBeTruthy(); // kapan perlu batch baru (I-1)
  expect(screen.getByRole("button", { name: "Buat kode masuk untuk Rina" })).toBeTruthy(); // aksi lain tetap ada
  expect(screen.queryByRole("button", { name: "Tangguhkan" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Aktifkan lagi" })).toBeNull();
});

test("tangguhkan: alasan minimal 10 karakter, kunci per aksi", async () => {
  routes[`POST ${M}/households/h1/suspend`] = (c) => {
    world.households = [{ ...world.households[0], status: "suspended", status_reason: "Sengketa kepemilikan unit", version: 3 }];
    return ok(c, world.households[0]);
  };
  mount("/app/pengelola/rumah-tangga?rumah=h1");
  click(await screen.findByRole("button", { name: "Tangguhkan" }));
  const sheet = within(screen.getByRole("dialog", { name: "Tangguhkan rumah tangga" }));
  const confirm = sheet.getByRole("button", { name: "Tangguhkan" });
  expect(confirm).toBeDisabled();
  type(sheet.getByLabelText(/Alasan/), "Sengketa");
  expect(confirm).toBeDisabled();
  type(sheet.getByLabelText(/Alasan/), "Sengketa kepemilikan unit");
  click(confirm);
  expect(await screen.findByText("Ditangguhkan")).toBeTruthy();
  const [post] = sent("POST", `${M}/households/h1/suspend`);
  expect(post.body).toEqual({ reason: "Sengketa kepemilikan unit", version: 2 });
  expect(post.key).toMatch(UUID);
  expect(await screen.findByRole("button", { name: "Aktifkan lagi" })).toBeTruthy();
});
