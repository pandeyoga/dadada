import React, { act } from "react";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import { AxiosError } from "axios";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import PrototypeApp from "@/prototype/PrototypeApp";
import { __initModeForTest } from "@/prototype/services/mode";
import { appApi, setAccessToken } from "@/prototype/services/live/http";
import { withStepUp } from "@/prototype/surfaces/live/StepUpSheet";

const LIVE = { demo_allowed: false, estate_enabled: true, api_version: "v1", estate: null };
const H1 = { id: "h1", unit_code: "C-12", estate_name: "Estora Residence", role: "owner", status: "active" };
const BUDI = {
  id: "m2", name: "Budi", role: "adult_member", status: "active", phone_masked: "+62813****2222",
  permissions: ["guests.invite", "sos.send"], valid_until: null, version: 3,
};

const ok = (config, data, status = 200) => ({ data, status, statusText: "OK", headers: {}, config, request: {} });
const problem = (status, code) => new AxiosError(`HTTP ${status}`, "ERR_BAD_REQUEST", {}, {}, {
  data: { code }, status, statusText: "", headers: {}, config: {},
});
const fail = (config, status, code) =>
  Promise.reject(new AxiosError(`HTTP ${status}`, "ERR_BAD_REQUEST", config, {}, {
    data: { code, detail: "Verifikasi ulang diperlukan." }, status, statusText: "", headers: {}, config,
  }));

let calls;
let steppedUp;
let stepUpCode;
function server() {
  calls = [];
  steppedUp = false;
  appApi.defaults.adapter = async (config) => {
    const call = {
      method: config.method.toUpperCase(),
      url: config.url,
      body: config.data ? JSON.parse(config.data) : undefined,
      key: config.headers["Idempotency-Key"],
      params: config.params,
    };
    calls.push(call);
    switch (`${call.method} ${call.url}`) {
      case "GET /me":
        return ok(config, { profile: { name: "Rina", phone_masked: null }, capabilities: { resident: true, buyer: false, partner: false }, households: [H1] });
      case "GET /households/h1/members":
        return ok(config, { items: [BUDI] });
      case "POST /auth/step-up/request":
        return ok(config, { sent: true, dev_code: "246810", message: "Kode verifikasi dikirim lewat WhatsApp." });
      case "POST /auth/step-up/verify":
        if (call.body.code !== stepUpCode) return fail(config, 400, "invalid_code");
        steppedUp = true;
        return ok(config, { step_up_until: "2026-12-14T03:05:00+00:00" });
      case "POST /households/h1/members":
        if (!steppedUp) return fail(config, 403, "step_up_required");
        return ok(config, { ...BUDI, id: "m3", name: call.body.full_name, status: "invited", version: 1 }, 201);
      case "DELETE /households/h1/members/m2":
        if (!steppedUp) return fail(config, 403, "step_up_required");
        return ok(config, { ...BUDI, status: "revoked", version: 4 });
      default:
        return Promise.reject(new AxiosError("HTTP 404", "ERR_BAD_REQUEST", config, {}, {
          data: { code: "not_found" }, status: 404, statusText: "", headers: {}, config,
        }));
    }
  };
}
const sent = (method, url) => calls.filter((c) => c.method === method && c.url === url);

const mount = (path) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes><Route path="/app/*" element={<PrototypeApp hostname="app.contoh.id" />} /></Routes>
    </MemoryRouter>
  );
const type = (el, v) => fireEvent.change(el, { target: { value: v } });
const click = (el) => fireEvent.click(el);

beforeEach(() => {
  window.localStorage.clear();
  stepUpCode = "246810";
  server();
  __initModeForTest(LIVE);
  setAccessToken("akses-uji");
});

async function openInvite() {
  mount("/app/warga/anggota?rumah=h1");
  click(await screen.findByRole("button", { name: "Undang anggota" }));
  type(screen.getByLabelText("Nama"), "Sari");
  type(screen.getByLabelText("Nomor WhatsApp"), "0813-1111-2222");
  click(screen.getByRole("button", { name: "Kirim undangan" }));
  return screen.findByRole("dialog", { name: "Verifikasi ulang" });
}

test("undang tanpa step-up -> sheet; setelah verifikasi aksi diulang dengan kunci sama", async () => {
  const sheet = await openInvite();
  await waitFor(() => expect(sent("POST", "/auth/step-up/request")).toHaveLength(1));
  expect(await within(sheet).findByText("246810")).toBeTruthy(); // dev_code
  expect(within(sheet).getByText("Kode verifikasi dikirim lewat WhatsApp.")).toBeTruthy();
  type(within(sheet).getByLabelText("Kode OTP 6 angka"), "246810");
  await waitFor(() => expect(sent("POST", "/households/h1/members")).toHaveLength(2));
  const [first, again] = sent("POST", "/households/h1/members");
  expect(first.key).toMatch(/^[0-9a-f-]{36}$/);
  expect(again.key).toBe(first.key);
  expect(again.body).toEqual(first.body);
  expect(sent("POST", "/auth/step-up/verify").map((c) => c.body)).toEqual([{ code: "246810" }]);
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Verifikasi ulang" })).toBeNull());
  expect(await screen.findByText("Undangan terkirim ke Sari.")).toBeTruthy();
});

test("kode salah: pesan galat, aksi belum diulang; kode benar berikutnya melanjutkan", async () => {
  const sheet = await openInvite();
  type(within(sheet).getByLabelText("Kode OTP 6 angka"), "000000");
  expect((await within(sheet).findByRole("alert")).textContent).toContain("Kode salah atau sudah tidak berlaku.");
  expect(sent("POST", "/households/h1/members")).toHaveLength(1);
  type(within(sheet).getByLabelText("Kode OTP 6 angka"), "246810");
  expect(await screen.findByText("Undangan terkirim ke Sari.")).toBeTruthy();
  const [first, again] = sent("POST", "/households/h1/members");
  expect(again.key).toBe(first.key);
});

test("kode ditolak: ketukan tambahan pada kotak penuh tidak memverifikasi ulang", async () => {
  const sheet = await openInvite();
  const box = within(sheet).getByLabelText("Kode OTP 6 angka");
  type(box, "000000");
  expect((await within(sheet).findByRole("alert")).textContent).toContain("Kode salah atau sudah tidak berlaku.");
  await waitFor(() => expect(box).toBeEnabled());
  type(box, "0000001"); // jsdom mengabaikan maxLength
  type(box, "1000000");
  await act(() => new Promise((r) => setTimeout(r, 30)));
  expect(sent("POST", "/auth/step-up/verify").map((c) => c.body.code)).toEqual(["000000"]);
  expect(box).toHaveAttribute("maxlength", "6");
  type(box, "246810");
  expect(await screen.findByText("Undangan terkirim ke Sari.")).toBeTruthy();
  expect(sent("POST", "/auth/step-up/verify").map((c) => c.body.code)).toEqual(["000000", "246810"]);
});

test("cabut dengan kode pengelola 8 digit: DELETE diulang dengan kunci dan versi sama", async () => {
  stepUpCode = "87654321";
  mount("/app/warga/anggota?rumah=h1");
  click(await screen.findByRole("button", { name: "Cabut akses Budi" }));
  click(within(screen.getByRole("dialog", { name: "Cabut akses" })).getByRole("button", { name: "Cabut akses" }));
  const sheet = await screen.findByRole("dialog", { name: "Verifikasi ulang" });
  click(within(sheet).getByRole("button", { name: "Pakai kode dari pengelola" }));
  type(within(sheet).getByLabelText("Kode dari pengelola 8 angka"), "87654321");
  await waitFor(() => expect(sent("DELETE", "/households/h1/members/m2")).toHaveLength(2));
  const [first, again] = sent("DELETE", "/households/h1/members/m2");
  expect(again.key).toBe(first.key);
  expect([first.params, again.params]).toEqual([{ version: 3 }, { version: 3 }]);
  expect(sent("POST", "/auth/step-up/verify").map((c) => c.body)).toEqual([{ code: "87654321" }]);
});

test("sheet ditutup: aksi tidak diulang", async () => {
  const sheet = await openInvite();
  await act(async () => click(within(sheet).getByRole("button", { name: "Tutup" })));
  expect(screen.queryByRole("dialog", { name: "Verifikasi ulang" })).toBeNull();
  expect(sent("POST", "/households/h1/members")).toHaveLength(1);
  expect(sent("POST", "/auth/step-up/verify")).toHaveLength(0);
  await waitFor(() => expect(screen.getByRole("button", { name: "Kirim undangan" })).toBeEnabled()); // bisa dicoba lagi
  expect(screen.queryByRole("alert")).toBeNull(); // dibatalkan pengguna: tanpa pesan galat
});

describe("withStepUp", () => {
  test("galat lain diteruskan tanpa meminta step-up", async () => {
    const ask = jest.fn();
    const err = problem(409, "state_conflict");
    const action = jest.fn().mockRejectedValue(err);
    await expect(withStepUp(action, ask)).rejects.toBe(err);
    expect(ask).not.toHaveBeenCalled();
    expect(action).toHaveBeenCalledTimes(1);
  });

  test("step_up_required lagi setelah verifikasi: tidak berulang tanpa akhir", async () => {
    const ask = jest.fn().mockResolvedValue({ step_up_until: "x" });
    const action = jest.fn().mockRejectedValue(problem(403, "step_up_required"));
    await expect(withStepUp(action, ask)).rejects.toMatchObject({ response: { status: 403 } });
    expect(ask).toHaveBeenCalledTimes(1);
    expect(action).toHaveBeenCalledTimes(2);
  });

  test("verifikasi dibatalkan: aksi tidak diulang", async () => {
    const cancelled = Object.assign(new Error("batal"), { cancelled: true });
    const ask = jest.fn().mockRejectedValue(cancelled);
    const action = jest.fn().mockRejectedValueOnce(problem(403, "step_up_required")).mockResolvedValue("ok");
    await expect(withStepUp(action, ask)).rejects.toBe(cancelled);
    expect(action).toHaveBeenCalledTimes(1);
  });
});
