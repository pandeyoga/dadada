import { AxiosError } from "axios";
import * as demo from "@/prototype/services/demo/session";
import * as store from "@/prototype/services/store";
import {
  requestOtp, verifyOtp, setPersona, logout, simulateBast, setLocation, homePathFor,
} from "@/prototype/services/api/session";
import { appApi, getAccessToken, setAccessToken } from "@/prototype/services/live/http";
import { deviceInfo } from "@/prototype/services/live/auth";
import { __initModeForTest } from "@/prototype/services/mode";

jest.mock("@/prototype/services/demo/session");
jest.mock("@/prototype/services/store");

const LIVE = { demo_allowed: false, estate_enabled: true, api_version: "v1", estate: null };
const DEMO = { ...LIVE, demo_allowed: true };
const PHONE = "0812-3456-7890";
const CODE = "123456";
const TOKEN = `akses-${Date.now()}`;
const HOUSEHOLD = { id: "h1", unit_code: "C-12", estate_name: "Estora", role: "owner", status: "active" };

const ok = (config, data, status = 200) => ({ data, status, statusText: "OK", headers: {}, config, request: {} });
const fail = (config, status, data) =>
  Promise.reject(new AxiosError(`HTTP ${status}`, "ERR_BAD_REQUEST", config, {}, {
    data, status, statusText: "", headers: {}, config,
  }));

let calls;
let households;
function server() {
  calls = [];
  appApi.defaults.adapter = async (config) => {
    calls.push({ method: config.method, url: config.url, body: config.data ? JSON.parse(config.data) : undefined });
    switch (config.url) {
      case "/auth/otp/request":
        return ok(config, { sent: true, masked: "+62812****7890", dev_code: null, message: "Kode dikirim." });
      case "/auth/otp/verify":
        return ok(config, { access_token: TOKEN, expires_in: 900, profile: { name: "Rina", phone_masked: "+62812****7890" } });
      case "/me":
        return ok(config, { profile: {}, capabilities: { resident: true, buyer: false, partner: false }, households });
      case "/auth/logout":
        return ok(config, "", 204);
      default:
        return fail(config, 404, { code: "not_found" });
    }
  };
}

const demoFns = () => Object.entries(demo).filter(([, v]) => typeof v === "function" && v.mock);
const storeFns = () => Object.entries(store).filter(([, v]) => typeof v === "function" && v.mock);
const storageDump = (s) => Array.from({ length: s.length }, (_, i) => [s.key(i), s.getItem(s.key(i))]);

beforeEach(async () => {
  jest.clearAllMocks();
  window.localStorage.clear();
  window.sessionStorage.clear();
  setAccessToken(null);
  households = [HOUSEHOLD];
  server();
  __initModeForTest(LIVE);
  try { await logout(); } catch (e) { /* sesi live sebelumnya */ }
  calls = [];
});

// Fasad mengimpor keduanya; dalam mode live tidak satu pun fungsi demo/store dipanggil (G15, §8.6).
test("live tidak mengimpor demo/store", async () => {
  await requestOtp(PHONE);
  await verifyOtp(CODE);
  homePathFor({ session: { loggedIn: false } });
  await logout();
  expect(calls.map((c) => c.url)).toEqual(["/auth/otp/request", "/auth/otp/verify", "/me", "/auth/logout"]);
  expect(demoFns().length).toBeGreaterThanOrEqual(7);
  demoFns().forEach(([name, fn]) => expect([name, fn.mock.calls.length]).toEqual([name, 0]));
  storeFns().forEach(([name, fn]) => expect([name, fn.mock.calls.length]).toEqual([name, 0]));
});

test("verifyOtp live memakai nomor dari requestOtp", async () => {
  const r = await requestOtp(PHONE);
  expect(r.sentTo).toBe("+62812****7890");
  await verifyOtp(CODE);
  const verify = calls.find((c) => c.url === "/auth/otp/verify");
  expect(verify.body).toEqual({ phone: PHONE, code: CODE, device: deviceInfo() });
  expect(verify.body.device).toMatchObject({ platform: "web" });
  expect(verify.body.device.device_id).toMatch(/^[0-9a-f]{32}$/);
});

test("verifyOtp live tanpa requestOtp ditolak tanpa memanggil server", async () => {
  await expect(verifyOtp(CODE)).rejects.toThrow("Minta kode masuk dulu.");
  expect(calls).toEqual([]);
});

test("token akses tidak pernah masuk localStorage", async () => {
  await requestOtp(PHONE);
  await verifyOtp(CODE);
  expect(getAccessToken()).toBe(TOKEN);
  expect(storageDump(window.localStorage).map(([k]) => k)).toEqual(["rdg_device_id"]);
  [...storageDump(window.localStorage), ...storageDump(window.sessionStorage)].forEach(([, v]) =>
    expect(v).not.toContain(TOKEN));
  await logout();
  expect(getAccessToken()).toBeNull();
});

test("homePathFor live: rumah tangga -> /app/warga, tanpa -> /app/undangan, belum masuk -> /app/masuk", async () => {
  expect(homePathFor()).toBe("/app/masuk");
  await requestOtp(PHONE);
  await verifyOtp(CODE);
  expect(homePathFor()).toBe("/app/warga");
  await logout();
  expect(homePathFor()).toBe("/app/masuk");
  households = [];
  await requestOtp(PHONE);
  await verifyOtp(CODE);
  expect(homePathFor()).toBe("/app/undangan");
});

test("galat live menjadi pesan Indonesia", async () => {
  appApi.defaults.adapter = async (config) =>
    fail(config, 422, { code: "invalid_request", detail: "Nomor HP tidak valid." });
  await expect(requestOtp("12")).rejects.toThrow("Nomor HP tidak valid.");
});

test("setPersona/simulateBast/setLocation hanya untuk demo", () => {
  expect(() => setPersona("resident")).toThrow("Hanya untuk demo");
  expect(() => simulateBast()).toThrow("Hanya untuk demo");
  expect(() => setLocation("outside")).toThrow("Hanya untuk demo");
  demoFns().forEach(([name, fn]) => expect([name, fn.mock.calls.length]).toEqual([name, 0]));
});

test.each([["demo", "demo"], ["belum dipilih", undefined]])("mode %s -> services/demo/session", async (_, mode) => {
  __initModeForTest(DEMO, mode);
  const state = { session: { loggedIn: false } };
  await requestOtp(PHONE);
  await verifyOtp(CODE);
  homePathFor(state);
  setPersona("buyer");
  simulateBast();
  setLocation("outside");
  logout();
  expect(demo.requestOtp).toHaveBeenCalledWith(PHONE);
  expect(demo.verifyOtp).toHaveBeenCalledWith(CODE);
  expect(demo.homePathFor).toHaveBeenCalledWith(state);
  expect(demo.setPersona).toHaveBeenCalledWith("buyer");
  expect(demo.simulateBast).toHaveBeenCalledTimes(1);
  expect(demo.setLocation).toHaveBeenCalledWith("outside");
  expect(demo.logout).toHaveBeenCalledTimes(1);
  expect(calls).toEqual([]);
  expect(getAccessToken()).toBeNull();
});

test("deviceInfo: id perangkat uuid tanpa tanda hubung, tetap sama di localStorage", () => {
  const a = deviceInfo();
  expect(a.device_id).toMatch(/^[0-9a-f]{32}$/);
  expect(a.platform).toBe("web");
  expect(a.name.length).toBeGreaterThan(0);
  expect(a.name.length).toBeLessThanOrEqual(60);
  expect(deviceInfo().device_id).toBe(a.device_id);
  expect(window.localStorage.getItem("rdg_device_id")).toBe(a.device_id);
});
