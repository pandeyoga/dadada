import { AxiosError } from "axios";
import {
  appApi, setAccessToken, getAccessToken, onSessionEnded, newIdempotencyKey,
} from "@/prototype/services/live/http";
import { messageFor } from "@/prototype/services/live/errors";

const ok = (config, data, status = 200) => ({ data, status, statusText: "OK", headers: {}, config, request: {} });
const fail = (config, status, data) =>
  Promise.reject(new AxiosError(`HTTP ${status}`, "ERR_BAD_REQUEST", config, {}, {
    data, status, statusText: "", headers: {}, config,
  }));
const offline = (config) => Promise.reject(new AxiosError("Network Error", "ERR_NETWORK", config, {}));
const tick = () => new Promise((r) => setTimeout(r, 5));

const OLD = `lama-${Date.now()}`;
const NEW = `baru-${Date.now()}`;
const original = appApi.defaults.adapter;
let ended;
let offEnded;

beforeEach(() => {
  setAccessToken(null);
  ended = jest.fn();
  offEnded = onSessionEnded(ended);
});
afterEach(() => {
  offEnded();
  appApi.defaults.adapter = original;
});

test("appApi: baseURL warga v1 dan cookie refresh ikut terkirim", () => {
  expect(appApi.defaults.baseURL).toMatch(/\/api\/resident\/v1$/);
  expect(appApi.defaults.withCredentials).toBe(true);
});

test("token akses hanya di memori dan dipasang sebagai Bearer", async () => {
  const seen = [];
  appApi.defaults.adapter = async (config) => { seen.push(config.headers.Authorization); return ok(config, {}); };
  await appApi.get("/me");
  setAccessToken(OLD);
  expect(getAccessToken()).toBe(OLD);
  await appApi.get("/me");
  expect(seen).toEqual([undefined, `Bearer ${OLD}`]);
  expect(window.localStorage.length).toBe(0);
  expect(window.sessionStorage.length).toBe(0);
});

test("single-flight: 3 permintaan 401 bersamaan -> 1 refresh, 3 diulang", async () => {
  setAccessToken(OLD);
  const calls = [];
  appApi.defaults.adapter = async (config) => {
    calls.push([config.url, config.headers.Authorization]);
    if (config.url === "/auth/refresh") {
      await tick();
      return ok(config, { access_token: NEW, expires_in: 900, profile: { name: null, phone_masked: null } });
    }
    if (config.headers.Authorization !== `Bearer ${NEW}`) return fail(config, 401, { code: "unauthenticated" });
    return ok(config, { url: config.url });
  };
  const urls = ["/me", "/me/invitations", "/households/h1/members"];
  const res = await Promise.all(urls.map((u) => appApi.get(u)));
  expect(res.map((r) => r.data.url)).toEqual(urls);
  expect(calls.filter(([u]) => u === "/auth/refresh")).toHaveLength(1);
  urls.forEach((u) => {
    expect(calls.filter(([x]) => x === u).map(([, a]) => a)).toEqual([`Bearer ${OLD}`, `Bearer ${NEW}`]);
  });
  expect(getAccessToken()).toBe(NEW);
  expect(ended).not.toHaveBeenCalled();
});

test("401 dengan token yang sudah diganti: ulang tanpa refresh kedua", async () => {
  setAccessToken(OLD);
  const calls = [];
  appApi.defaults.adapter = async (config) => {
    calls.push(config.url);
    if (config.url === "/auth/refresh") return ok(config, { access_token: NEW, expires_in: 900, profile: {} });
    if (config.headers.Authorization !== `Bearer ${NEW}`) {
      if (config.url === "/lambat") await tick(); // terkirim dengan token lama, jawaban 401 datang belakangan
      return fail(config, 401, { code: "unauthenticated" });
    }
    return ok(config, {});
  };
  const slow = appApi.get("/lambat");
  await appApi.get("/me");
  await slow;
  expect(calls.filter((u) => u === "/auth/refresh")).toHaveLength(1);
  expect(calls.filter((u) => u === "/lambat")).toHaveLength(2);
});

test("permintaan yang diulang mendapat 401 lagi: tidak berulang tanpa akhir", async () => {
  setAccessToken(OLD);
  const calls = [];
  appApi.defaults.adapter = async (config) => {
    calls.push(config.url);
    if (config.url === "/auth/refresh") return ok(config, { access_token: NEW, expires_in: 900, profile: {} });
    return fail(config, 401, { code: "unauthenticated" });
  };
  const err = await appApi.get("/me").catch((e) => e);
  expect(err.response.status).toBe(401);
  expect(calls).toEqual(["/me", "/auth/refresh", "/me"]);
});

test("refresh ditolak (401) -> sesi berakhir, token dibuang, galat asli diteruskan", async () => {
  setAccessToken(OLD);
  const calls = [];
  appApi.defaults.adapter = async (config) => { calls.push(config.url); return fail(config, 401, { code: "unauthenticated" }); };
  const err = await appApi.get("/me").catch((e) => e);
  expect(err.config.url).toBe("/me");
  expect(calls).toEqual(["/me", "/auth/refresh"]);
  expect(ended).toHaveBeenCalledTimes(1);
  expect(getAccessToken()).toBeNull();
});

test("refresh gagal untuk 3 permintaan 401 bersamaan -> 1 refresh, 1 sesi berakhir", async () => {
  setAccessToken(OLD);
  const calls = [];
  appApi.defaults.adapter = async (config) => {
    calls.push(config.url);
    if (config.url === "/auth/refresh") await tick();
    return fail(config, 401, { code: "unauthenticated" });
  };
  const errs = await Promise.all(["/me", "/me/invitations", "/households/h1/members"].map((u) => appApi.get(u).catch((e) => e)));
  expect(errs.map((e) => e.response.status)).toEqual([401, 401, 401]);
  expect(calls.filter((u) => u === "/auth/refresh")).toHaveLength(1);
  expect(ended).toHaveBeenCalledTimes(1);
  expect(getAccessToken()).toBeNull();
});

test("401 terlambat setelah sesi berakhir: tanpa refresh lagi, tanpa sesi berakhir kedua", async () => {
  setAccessToken(OLD);
  const calls = [];
  appApi.defaults.adapter = async (config) => {
    calls.push(config.url);
    if (config.url === "/lambat") await tick(); // terkirim dengan token lama, 401-nya datang belakangan
    return fail(config, 401, { code: "unauthenticated" });
  };
  const slow = appApi.get("/lambat").catch((e) => e);
  await appApi.get("/me").catch(() => {});
  expect(ended).toHaveBeenCalledTimes(1);
  const late = await slow;
  const after = await appApi.get("/me/invitations").catch((e) => e);
  expect([late.response.status, after.response.status]).toEqual([401, 401]);
  expect(calls.filter((u) => u === "/auth/refresh")).toHaveLength(1);
  expect(ended).toHaveBeenCalledTimes(1);
});

test("login baru setelah sesi berakhir: 401 berikutnya boleh refresh lagi", async () => {
  setAccessToken(OLD);
  const calls = [];
  appApi.defaults.adapter = async (config) => { calls.push(config.url); return fail(config, 401, { code: "unauthenticated" }); };
  await appApi.get("/me").catch(() => {});
  expect(ended).toHaveBeenCalledTimes(1);
  setAccessToken(NEW); // verifyOtp berhasil
  await appApi.get("/me").catch(() => {});
  expect(calls.filter((u) => u === "/auth/refresh")).toHaveLength(2);
  expect(ended).toHaveBeenCalledTimes(2);
});

test("permintaan yang diulang setelah refresh membawa Idempotency-Key yang sama", async () => {
  setAccessToken(OLD);
  const KEY = "kunci-aksi-0001";
  const sent = [];
  appApi.defaults.adapter = async (config) => {
    if (config.url === "/auth/refresh") return ok(config, { access_token: NEW, expires_in: 900, profile: {} });
    sent.push([config.headers.Authorization, config.headers["Idempotency-Key"], config.data]);
    if (config.headers.Authorization !== `Bearer ${NEW}`) return fail(config, 401, { code: "unauthenticated" });
    return ok(config, {}, 201);
  };
  await appApi.post("/households/h1/members", { role: "helper" }, { headers: { "Idempotency-Key": KEY } });
  expect(sent).toEqual([
    [`Bearer ${OLD}`, KEY, JSON.stringify({ role: "helper" })],
    [`Bearer ${NEW}`, KEY, JSON.stringify({ role: "helper" })],
  ]);
});

test("galat jaringan tidak memicu refresh atau logout", async () => {
  setAccessToken(OLD);
  const calls = [];
  appApi.defaults.adapter = async (config) => { calls.push(config.url); return offline(config); };
  const err = await appApi.get("/me").catch((e) => e);
  expect(err.response).toBeUndefined();
  expect(calls).toEqual(["/me"]);
  expect(ended).not.toHaveBeenCalled();
  expect(getAccessToken()).toBe(OLD);
  expect(messageFor(err)).toBe("Tidak ada koneksi. Coba lagi.");
});

test("refresh tanpa respons (luring) bukan sesi mati", async () => {
  setAccessToken(OLD);
  appApi.defaults.adapter = async (config) =>
    config.url === "/auth/refresh" ? offline(config) : fail(config, 401, { code: "unauthenticated" });
  const err = await appApi.get("/me").catch((e) => e);
  expect(err.response).toBeUndefined();
  expect(ended).not.toHaveBeenCalled();
  expect(getAccessToken()).toBe(OLD);
});

test("refresh dijawab 503 (pemeliharaan) bukan sesi mati", async () => {
  setAccessToken(OLD);
  appApi.defaults.adapter = async (config) =>
    config.url === "/auth/refresh"
      ? fail(config, 503, { code: "estate_not_ready" })
      : fail(config, 401, { code: "unauthenticated" });
  const err = await appApi.get("/me").catch((e) => e);
  expect(err.response.status).toBe(503);
  expect(ended).not.toHaveBeenCalled();
  expect(getAccessToken()).toBe(OLD);
});

test.each(["/auth/otp/request", "/auth/otp/verify", "/auth/logout", "/auth/refresh"])(
  "401 dari %s tidak memicu refresh", async (url) => {
    const calls = [];
    appApi.defaults.adapter = async (config) => { calls.push(config.url); return fail(config, 401, { code: "unauthenticated" }); };
    await appApi.post(url).catch(() => {});
    expect(calls).toEqual([url]);
    expect(ended).not.toHaveBeenCalled();
  }
);

test("newIdempotencyKey: uuid unik yang lolos pola server", () => {
  const keys = Array.from({ length: 20 }, () => newIdempotencyKey());
  keys.forEach((k) => expect(k).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/));
  expect(new Set(keys).size).toBe(20);
});

// Refresh lintas tab (Web Locks). Jar cookie peramban dipakai bersama semua tab; server menerima hanya
// cookie refresh terbaru (R9: cookie lama = pakai ulang -> perangkat dicabut untuk semua tab).
describe("refresh lintas tab", () => {
  const LOCK = "rdg-refresh";
  let locks;

  /** Web Locks tiruan: satu pemegang per nama, sisanya antre sampai callback pemegang selesai. */
  function fakeLocks() {
    let tail = Promise.resolve();
    return {
      request: jest.fn((name, cb) => {
        const run = tail.then(() => cb({ name, mode: "exclusive" }));
        tail = run.catch(() => {});
        return run;
      }),
    };
  }

  beforeEach(() => {
    locks = fakeLocks();
    Object.defineProperty(window.navigator, "locks", { value: locks, configurable: true });
  });
  afterEach(() => {
    delete window.navigator.locks;
  });

  test("refresh menunggu tab lain selesai memutar cookie, lalu memakai cookie barunya", async () => {
    const server = { valid: "c1", revoked: false };
    let jar = "c1";
    setAccessToken(OLD);
    const calls = [];
    appApi.defaults.adapter = async (config) => {
      calls.push(config.url);
      if (config.url === "/auth/refresh") {
        if (jar !== server.valid) {
          server.revoked = true;
          return fail(config, 401, { code: "unauthenticated" });
        }
        server.valid = `${jar}+`;
        jar = server.valid;
        return ok(config, { access_token: NEW, expires_in: 900, profile: {} });
      }
      if (config.headers.Authorization !== `Bearer ${NEW}`) return fail(config, 401, { code: "unauthenticated" });
      return ok(config, {});
    };
    // Tab lain memegang kunci: refresh-nya sudah sampai server (cookie diputar), Set-Cookie belum masuk jar.
    let deliver;
    const other = locks.request(LOCK, () => {
      server.valid = "c2";
      return new Promise((resolve) => {
        deliver = () => {
          jar = "c2";
          resolve();
        };
      });
    });
    const mine = appApi.get("/me");
    await tick();
    expect(calls).toEqual(["/me"]); // refresh tab ini menunggu kunci
    deliver();
    await other;
    await mine;
    expect(calls).toEqual(["/me", "/auth/refresh", "/me"]);
    expect(server.revoked).toBe(false);
    expect(ended).not.toHaveBeenCalled();
    expect(getAccessToken()).toBe(NEW);
    expect(locks.request).toHaveBeenCalledWith(LOCK, expect.any(Function));
  });

  test("tetap satu refresh per tab di bawah kunci; tanpa Web Locks refresh langsung", async () => {
    setAccessToken(OLD);
    const calls = [];
    appApi.defaults.adapter = async (config) => {
      calls.push(config.url);
      if (config.url === "/auth/refresh") return ok(config, { access_token: NEW, expires_in: 900, profile: {} });
      if (config.headers.Authorization !== `Bearer ${NEW}`) return fail(config, 401, { code: "unauthenticated" });
      return ok(config, {});
    };
    await Promise.all(["/me", "/me/invitations"].map((u) => appApi.get(u)));
    expect(calls.filter((u) => u === "/auth/refresh")).toHaveLength(1);
    expect(locks.request).toHaveBeenCalledTimes(1);

    delete window.navigator.locks; // peramban tanpa Web Locks (atau bukan konteks aman)
    setAccessToken(OLD);
    await appApi.get("/me");
    expect(calls.filter((u) => u === "/auth/refresh")).toHaveLength(2);
    expect(getAccessToken()).toBe(NEW);

    const refused = { request: jest.fn(() => Promise.reject(new DOMException("opak", "SecurityError"))) };
    Object.defineProperty(window.navigator, "locks", { value: refused, configurable: true });
    setAccessToken(OLD);
    await appApi.get("/me"); // kunci ditolak: refresh langsung, bukan sesi gagal
    expect(refused.request).toHaveBeenCalledTimes(1);
    expect(calls.filter((u) => u === "/auth/refresh")).toHaveLength(3);
    expect(ended).not.toHaveBeenCalled();
  });

  test("galat refresh di bawah kunci diteruskan apa adanya, tanpa refresh kedua", async () => {
    setAccessToken(OLD);
    const calls = [];
    appApi.defaults.adapter = async (config) => { calls.push(config.url); return fail(config, 401, { code: "unauthenticated" }); };
    const err = await appApi.get("/me").catch((e) => e);
    expect(err.config.url).toBe("/me");
    expect(calls).toEqual(["/me", "/auth/refresh"]);
    expect(ended).toHaveBeenCalledTimes(1);
  });
});
