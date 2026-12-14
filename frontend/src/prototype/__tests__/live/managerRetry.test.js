import React, { act } from "react";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import { AxiosError } from "axios";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import api from "@/services/apiClient";
import PrototypeApp from "@/prototype/PrototypeApp";
import * as liveHooks from "@/prototype/lib/useLive";
import { __initModeForTest } from "@/prototype/services/mode";

// Layar pengelola live, perbaikan Task 15: batch undangan bisa dilanjutkan sesudah layar ditinggal (T15-I1),
// coba lagi mengirim badan identik dengan kunci yang sama (T15-I2), admin kawasan tanpa daftar kawasan (T15-I3).
const LIVE = { demo_allowed: false, estate_enabled: true, api_version: "v1", estate: null };
const M = "/manager/v1";
const UUID = /^[0-9a-f-]{36}$/;

const ESTATE = {
  id: "e1", code: "EST-1", name: "Estora Residence", kind: "perumahan", timezone: "Asia/Jakarta",
  status: "setup", go_live_period: null, project_id: "p1", version: 3, escalation_contacts: [],
  settings: { due_day: 10 },
};
const GAPS = {
  has_scope: true, has_operator_term: false, has_book: true, has_go_live_period: false,
  has_escalation_contact: false, missing: ["term", "go_live_period", "escalation_contact"], can_activate: false,
};
const OPERATOR = {
  id: "o1", kind: "badan_pengelola", legal_name: "PT Estora Kelola",
  tax_profile: { is_pkp: true, pkp_since: null, npwp_masked: null }, bank_accounts: [], version: 1,
};
const hh = (id, unit, status, source) => ({
  id, estate_id: "e1", unit_id: `u-${id}`, unit_code: unit, status, status_reason: null, occupancy: "owner_occupied",
  ipl_start_period: "2027-01", onboarding: { source, invite_batch_id: null }, started_on: "2026-11-01", ended_on: null,
  owner_invite_open: status !== "pending_activation", version: 2,
});
const BATCH = { id: "bt1", estate_id: "e1", household_ids: ["h1", "h2"], status: "draft", sent_count: 0, version: 1 };

const ok = (config, data, status = 200) => ({ data, status, statusText: "OK", headers: {}, config, request: {} });
const fail = (config, status, data) =>
  Promise.reject(new AxiosError(`HTTP ${status}`, "ERR_BAD_REQUEST", config, {}, {
    data, status, statusText: "", headers: {}, config,
  }));
const offline = (config) => Promise.reject(new AxiosError("Network Error", "ERR_NETWORK", config, {}));

/**
 * Tulis idempoten tiruan (§8.3): kunci sama + badan sama -> jawaban tersimpan; badan beda -> 422
 * `idempotency_key_reused`. `loseFirst`: tulis pertama tercatat di server, tetapi jawabannya hilang di jalan.
 */
function idempotent(write, { loseFirst = false } = {}) {
  const seen = new Map();
  let lose = loseFirst;
  const handler = (c, call) => {
    const prior = seen.get(call.key);
    if (prior) {
      return prior.raw === call.raw ? ok(c, prior.data, prior.status) : fail(c, 422, { code: "idempotency_key_reused" });
    }
    handler.writes += 1;
    const res = write(c, call);
    if (res instanceof Promise) return res; // galat final (mis. 409): tidak disimpan
    seen.set(call.key, { raw: call.raw, data: res.data, status: res.status });
    if (lose) {
      lose = false;
      return offline(c);
    }
    return res;
  };
  handler.writes = 0;
  return handler;
}

let calls;
let world;
let routes;
const DEFAULT = {
  [`GET ${M}/estates`]: (c) => ok(c, { items: world.estates }),
  [`GET ${M}/estates/e1/setup-status`]: (c) => ok(c, GAPS),
  [`GET ${M}/estates/e1/scopes`]: (c) => ok(c, { items: [] }),
  [`GET ${M}/operators`]: (c) => ok(c, { items: world.operators }),
  [`GET ${M}/estates/e1/books`]: (c) => ok(c, { items: [] }),
  [`GET ${M}/estates/e1/households`]: (c) => ok(c, { items: world.households, next_cursor: null }),
  [`GET ${M}/estates/e1/pending-links`]: (c) => ok(c, { items: [] }),
  [`GET ${M}/estates/e1/invite-batches`]: (c, call) =>
    ok(c, { items: world.batches.filter((b) => !call.params.status || b.status === call.params.status) }),
};
beforeEach(() => {
  window.localStorage.clear();
  world = { estates: [ESTATE], operators: [OPERATOR], households: [hh("h1", "C-12", "active", "bast_live")], batches: [] };
  routes = {};
  calls = [];
  api.defaults.adapter = async (config) => {
    const call = {
      method: config.method.toUpperCase(),
      url: config.url,
      raw: config.data,
      body: config.data ? JSON.parse(config.data) : undefined,
      key: config.headers["Idempotency-Key"],
      params: config.params || {},
    };
    calls.push(call);
    const h = routes[`${call.method} ${call.url}`] || DEFAULT[`${call.method} ${call.url}`];
    return h ? h(config, call) : fail(config, 404, { code: "not_found" });
  };
  __initModeForTest(LIVE);
});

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
const type = (el, v) => fireEvent.change(el, { target: { value: v } });
const click = (el) => fireEvent.click(el);
const region = (name) => screen.findByRole("region", { name });

/** Muat ulang semua kueri layar live, seperti saat layar kembali difokuskan. */
async function refetchAll(clients) {
  const qc = clients.mock.results[clients.mock.results.length - 1].value;
  await act(() => qc.invalidateQueries());
}

describe("T15-I1: batch undangan dapat dilanjutkan", () => {
  test("batch tetap tampil sesudah layar ditutup dan dibuka lagi; Lanjutkan kirim mengirimnya", async () => {
    world.households = [hh("h1", "A-1", "pending_activation", "bast_backfill"), hh("h2", "A-2", "pending_activation", "bast_backfill")];
    routes[`POST ${M}/estates/e1/invite-batches`] = (c) => {
      world.batches = [BATCH];
      return ok(c, BATCH, 201);
    };
    routes[`POST ${M}/estates/e1/invite-batches/bt1/send`] = (c) => {
      world.batches = [{ ...BATCH, status: "sent", sent_count: 2, version: 3 }];
      return ok(c, world.batches[0]);
    };
    const first = mount("/app/pengelola/rumah-tangga");
    click(await screen.findByRole("checkbox", { name: "Pilih A-1" }));
    click(screen.getByRole("checkbox", { name: "Pilih A-2" }));
    click(screen.getByRole("button", { name: "Buat batch undangan" }));
    expect(await within(await region("Batch undangan")).findByText("Draf")).toBeTruthy();
    first.unmount(); // layar ditinggal sebelum kirim

    mount("/app/pengelola/rumah-tangga");
    const card = within(await region("Batch undangan"));
    expect(card.getByText("Draf")).toBeTruthy();
    expect(card.getByText("2 rumah tangga")).toBeTruthy();
    click(card.getByRole("button", { name: "Lanjutkan kirim" }));
    expect(await card.findByText("Terkirim")).toBeTruthy();
    expect(card.getByText("2 undangan terkirim")).toBeTruthy();
    const [made] = sent("POST", `${M}/estates/e1/invite-batches`);
    const [send] = sent("POST", `${M}/estates/e1/invite-batches/bt1/send`);
    expect(send.body).toEqual({});
    expect(send.key).toMatch(UUID);
    expect(send.key).not.toBe(made.key);
    const listed = sent("GET", `${M}/estates/e1/invite-batches`).map((c) => c.params.status);
    expect(listed).toEqual(expect.arrayContaining(["draft", "sending"]));
  });

  test("batch sending dari kunjungan lain: Sedang dikirim dan Lanjutkan kirim", async () => {
    world.batches = [{ ...BATCH, status: "sending", version: 2 }];
    mount("/app/pengelola/rumah-tangga");
    const card = within(await region("Batch undangan"));
    expect(card.getByText("Sedang dikirim")).toBeTruthy();
    expect(card.getByRole("button", { name: "Lanjutkan kirim" })).toBeEnabled();
  });
});

describe("T15-I2: coba lagi mengirim badan yang sama dengan kunci yang sama", () => {
  let clients;
  beforeEach(() => {
    clients = jest.spyOn(liveHooks, "createLiveQueryClient");
  });
  afterEach(() => clients.mockRestore());

  test("rekening: jawaban pertama hilang, operator dimuat ulang dengan versi baru; tanpa rekening ganda", async () => {
    const bank = idempotent((c, call) => {
      const cur = world.operators[0];
      if (call.body.version !== cur.version) return fail(c, 409, { code: "state_conflict" });
      const account = { id: `ba${cur.bank_accounts.length + 1}`, bank_code: call.body.bank_code, number_masked: "******7890",
        holder_name: call.body.holder_name, purpose: call.body.purpose };
      world.operators = [{ ...cur, version: cur.version + 1, bank_accounts: [...cur.bank_accounts, account] }];
      return ok(c, world.operators[0]);
    }, { loseFirst: true });
    routes[`POST ${M}/operators/o1/bank-accounts`] = bank;
    mount("/app/pengelola/setup");
    const op = within(await region("Operator, rekening, dan PKP"));
    expect(await op.findByText("PT Estora Kelola")).toBeTruthy();
    type(op.getByLabelText("Kode bank"), "BCA");
    type(op.getByLabelText("Nomor rekening"), "1234567890");
    type(op.getByLabelText("Nama pemilik rekening"), "PT Estora Kelola");
    click(op.getByRole("button", { name: "Simpan rekening" }));
    expect(await op.findByText("Tidak ada koneksi. Coba lagi.")).toBeTruthy();

    await refetchAll(clients); // operator kini versi 2 dengan rekening yang sudah tercatat
    expect(await op.findByText(/\*{6}7890/)).toBeTruthy();
    click(op.getByRole("button", { name: "Simpan rekening" }));
    expect(await op.findByText("Rekening disimpan.")).toBeTruthy();

    const [first, retry, ...rest] = sent("POST", `${M}/operators/o1/bank-accounts`);
    expect(rest).toEqual([]);
    expect(first.body.version).toBe(1);
    expect(retry.key).toBe(first.key);
    expect(retry.raw).toBe(first.raw);
    expect(bank.writes).toBe(1);
    expect(world.operators[0].bank_accounts).toHaveLength(1);
    await waitFor(() => expect(op.getByLabelText("Nomor rekening")).toHaveValue(""));
  });

  test("kontak eskalasi: jawaban pertama hilang, kawasan dimuat ulang dengan versi baru; tanpa kontak ganda", async () => {
    const patch = idempotent((c, call) => {
      const cur = world.estates[0];
      if (call.body.version !== cur.version) return fail(c, 409, { code: "state_conflict" });
      world.estates = [{ ...cur, escalation_contacts: call.body.escalation_contacts, version: cur.version + 1 }];
      return ok(c, world.estates[0]);
    }, { loseFirst: true });
    routes[`PATCH ${M}/estates/e1`] = patch;
    mount("/app/pengelola/setup");
    const step = within(await region("Daftar eskalasi"));
    type(step.getByLabelText("Nama kontak"), "Pak Joko");
    type(step.getByLabelText("Nomor HP kontak"), "0812-3456-7890");
    click(step.getByRole("button", { name: "Tambah kontak" }));
    expect(await step.findByText("Tidak ada koneksi. Coba lagi.")).toBeTruthy();

    await refetchAll(clients); // kawasan kini versi 4 dengan kontak yang sudah tercatat
    const list = await step.findByRole("list", { name: "Kontak eskalasi" });
    expect(within(list).getByText("Pak Joko")).toBeTruthy();
    click(step.getByRole("button", { name: "Tambah kontak" }));
    await waitFor(() => expect(step.getByLabelText("Nama kontak")).toHaveValue(""));

    const [first, retry, ...rest] = sent("PATCH", `${M}/estates/e1`);
    expect(rest).toEqual([]);
    expect(first.body.version).toBe(3);
    expect(retry.key).toBe(first.key);
    expect(retry.raw).toBe(first.raw);
    expect(patch.writes).toBe(1);
    expect(world.estates[0].escalation_contacts).toHaveLength(1);
    expect(within(list).getAllByText("Pak Joko")).toHaveLength(1);
    expect(step.queryByRole("alert")).toBeNull();
  });

  test("state_conflict: pesan, data dimuat ulang, dan kirim berikutnya aksi baru dengan versi terbaru", async () => {
    // Orang lain sudah menambah kontak (versi 4); layar masih memegang versi 3 sampai dimuat ulang.
    const other = { id: "c9", name: "Bu Sari", phone_e164: "+6281234567891", kind: "estate_emergency", order: 0, user_id: null };
    world.estates = [{ ...ESTATE, version: 4, escalation_contacts: [other] }];
    let staleOnce = true;
    routes[`GET ${M}/estates`] = (c) => {
      if (staleOnce) {
        staleOnce = false;
        return ok(c, { items: [ESTATE] });
      }
      return ok(c, { items: world.estates });
    };
    const patch = idempotent((c, call) => {
      const cur = world.estates[0];
      if (call.body.version !== cur.version) return fail(c, 409, { code: "state_conflict" });
      world.estates = [{ ...cur, go_live_period: call.body.go_live_period, version: cur.version + 1 }];
      return ok(c, world.estates[0]);
    });
    routes[`PATCH ${M}/estates/e1`] = patch;
    mount("/app/pengelola/setup");
    const step = within(await region("Periode mulai tagihan"));
    type(step.getByLabelText("Bulan mulai tagihan"), "2027-01");
    click(step.getByRole("button", { name: "Simpan periode" }));
    expect(await step.findByText("Data sudah berubah, muat ulang")).toBeTruthy();
    expect(await screen.findByText("Bu Sari")).toBeTruthy(); // dimuat ulang
    expect(sent("PATCH", `${M}/estates/e1`)).toHaveLength(1); // tidak dicoba ulang diam-diam

    click(step.getByRole("button", { name: "Simpan periode" }));
    expect(await step.findByText("Saat ini: 2027-01.", { exact: false })).toBeTruthy();
    const [stale, fresh] = sent("PATCH", `${M}/estates/e1`);
    expect(stale.body).toEqual({ version: 3, go_live_period: "2027-01" });
    expect(fresh.body).toEqual({ version: 4, go_live_period: "2027-01" });
    expect(fresh.key).not.toBe(stale.key);
  });
});

describe("T15-I3: admin kawasan yang bukan pemilik org", () => {
  const forbidden = (c) => fail(c, 403, { code: "forbidden", title: "Forbidden", status: 403 });

  test("403 daftar kawasan dengan ?kawasan=e1: rumah tangga e1 dimuat, 403 tidak diulang", async () => {
    routes[`GET ${M}/estates`] = forbidden;
    mount("/app/pengelola/rumah-tangga?kawasan=e1");
    expect(await screen.findByText("C-12")).toBeTruthy();
    expect(screen.getByText(/tautan kawasan dari pemilik organisasi/)).toBeTruthy();
    await act(() => new Promise((r) => setTimeout(r, 30)));
    expect(sent("GET", `${M}/estates`)).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Coba lagi" })).toBeNull();
  });

  test("403 daftar kawasan tanpa ?kawasan: tempel ID kawasan lalu buka", async () => {
    routes[`GET ${M}/estates`] = forbidden;
    mount("/app/pengelola/rumah-tangga");
    const open = await screen.findByRole("button", { name: "Buka kawasan" });
    expect(open).toBeDisabled();
    expect(screen.queryByText("C-12")).toBeNull();
    type(screen.getByLabelText("ID kawasan"), " e1 ");
    click(open);
    expect(await screen.findByText("C-12")).toBeTruthy();
    expect(screen.getByTestId("where").textContent).toBe("/app/pengelola/rumah-tangga?kawasan=e1");
    expect(sent("GET", `${M}/estates`)).toHaveLength(1);
  });
});
