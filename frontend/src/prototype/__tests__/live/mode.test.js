import {
  loadAppConfig, getAppConfig, getMode, chooseMode, subscribeMode, __initModeForTest, MODE_KEY,
} from "@/prototype/services/mode";

const cfg = (over = {}) => ({ demo_allowed: true, estate_enabled: true, api_version: "v1", estate: null, ...over });
const fetcher = (body) => jest.fn(async () => body);

beforeEach(() => {
  window.sessionStorage.clear();
  window.localStorage.clear();
  __initModeForTest(null);
});

test("sebelum app-config dimuat: mode null, konfigurasi null", () => {
  expect(getMode()).toBeNull();
  expect(getAppConfig()).toBeNull();
  expect(() => chooseMode("live")).toThrow();
});

test("loadAppConfig memetakan respons ke AppConfig", async () => {
  const f = fetcher(cfg({ estate: { name: "Estora Residence", emergency_numbers: ["0215550100"] } }));
  const c = await loadAppConfig(f);
  expect(f).toHaveBeenCalledTimes(1);
  expect(c).toEqual({
    demoAllowed: true,
    estateEnabled: true,
    estate: { name: "Estora Residence", emergency_numbers: ["0215550100"] },
    emergencyNumbers: ["112", "0215550100"],
  });
  expect(getAppConfig()).toEqual(c);
});

test("emergencyNumbers selalu diawali 112", async () => {
  expect((await loadAppConfig(fetcher(cfg()))).emergencyNumbers).toEqual(["112"]);
  const withDup = cfg({ estate: { name: "E", emergency_numbers: ["0811", "112", "0811", ""] } });
  expect((await loadAppConfig(fetcher(withDup))).emergencyNumbers).toEqual(["112", "0811"]);
});

test("respons bukan app-config (mis. index.html) ditolak", async () => {
  await expect(loadAppConfig(fetcher("<!doctype html>"))).rejects.toThrow();
  await expect(loadAppConfig(fetcher({ estate_enabled: true }))).rejects.toThrow();
  expect(getAppConfig()).toBeNull();
  expect(getMode()).toBeNull();
});

test("demoAllowed + belum memilih -> mode null; pilihan disimpan per tab", async () => {
  await loadAppConfig(fetcher(cfg()));
  expect(getMode()).toBeNull();
  expect(chooseMode("demo")).toBe("demo");
  expect(getMode()).toBe("demo");
  expect(window.sessionStorage.getItem(MODE_KEY)).toBe("demo");
  chooseMode("live");
  expect(window.sessionStorage.getItem(MODE_KEY)).toBe("live");
  // Muat ulang tab: pilihan dibaca lagi dari sessionStorage.
  __initModeForTest(null);
  await loadAppConfig(fetcher(cfg()));
  expect(getMode()).toBe("live");
});

test("chooseMode demo ditolak bila demoAllowed false", async () => {
  window.sessionStorage.setItem(MODE_KEY, "demo"); // pilihan lama dari tab yang sama
  await loadAppConfig(fetcher(cfg({ demo_allowed: false })));
  expect(getMode()).toBe("live");
  expect(() => chooseMode("demo")).toThrow("Mode demo tidak tersedia");
  expect(getMode()).toBe("live");
  expect(window.sessionStorage.getItem(MODE_KEY)).toBe("demo"); // tidak ditulis ulang
  expect(() => chooseMode("pembeli")).toThrow();
});

test("server mengizinkan demo di host produksi -> tetap live (gerbang host di klien)", async () => {
  const { location } = window;
  delete window.location;
  window.location = { ...location, hostname: "app.contoh.id" };
  try {
    await loadAppConfig(fetcher(cfg({ demo_allowed: true })));
    expect(getAppConfig().demoAllowed).toBe(false);
    expect(getMode()).toBe("live");
  } finally {
    window.location = location;
  }
});

test("subscribeMode memberi tahu saat konfigurasi dimuat dan mode dipilih", async () => {
  const fn = jest.fn();
  const off = subscribeMode(fn);
  await loadAppConfig(fetcher(cfg()));
  chooseMode("live");
  expect(fn).toHaveBeenCalledTimes(2);
  expect(fn).toHaveBeenLastCalledWith("live");
  off();
  chooseMode("demo");
  expect(fn).toHaveBeenCalledTimes(2);
});

test("mode tidak menulis apa pun ke localStorage", async () => {
  await loadAppConfig(fetcher(cfg()));
  chooseMode("demo");
  expect(window.localStorage.length).toBe(0);
  expect(window.sessionStorage.length).toBe(1);
});
