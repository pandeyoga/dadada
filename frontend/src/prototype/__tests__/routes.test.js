import React from "react";
import { render, waitFor, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";
import PrototypeApp from "@/prototype/PrototypeApp";
import { rupiah } from "@/prototype/lib/format";
import screens from "@/prototype/screens.json";
import * as store from "@/prototype/services/store";
import { __initModeForTest, getMode, MODE_KEY } from "@/prototype/services/mode";
import { appApi } from "@/prototype/services/live/http";

const CONFIG = { demo_allowed: true, estate_enabled: true, api_version: "v1", estate: null };
const Where = () => <div data-testid="where">{useLocation().pathname}</div>;
const mount = (path, hostname) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Where />
      <Routes>
        <Route path="/app/*" element={<PrototypeApp {...(hostname !== undefined ? { hostname } : {})} />} />
        <Route path="/" element={<div data-testid="home" />} />
      </Routes>
    </MemoryRouter>
  );

beforeEach(() => {
  window.sessionStorage.clear();
  delete window.__rdgDemo;
  __initModeForTest(CONFIG, "demo");
});

test.each(screens.map((s) => [s.id, s.path]))("rute %s %s menampilkan layarnya", async (id, path) => {
  mount(path);
  await waitFor(() => expect(document.querySelector(`[data-screen="${id}"]`)).not.toBeNull(), { timeout: 3000 });
});

test("inventaris lengkap: 59 rute unik, 60 id", () => {
  expect(new Set(screens.map((s) => s.path)).size).toBe(59);
  expect(screens.length).toBe(59);
  const ids = screens.flatMap((s) => [s.id, ...(s.extraIds || [])]);
  const expected = [];
  const rng = (p, n) => { for (let i = 1; i <= n; i++) expected.push(`${p}${i}`); };
  rng("U", 2); rng("P", 11); rng("T", 1); rng("W", 29); rng("S", 5); rng("K", 7); rng("M", 5);
  expect(expected.length).toBe(60);
  expect([...ids].sort()).toEqual([...expected].sort());
});

test("rute dinamis tetap memetakan layar yang sama", async () => {
  mount("/app/pembeli/bayar/dp-1");
  await waitFor(() => expect(document.querySelector('[data-screen="P5"]')).not.toBeNull());
});

// Perubahan legacy #7: host non-prototipe tidak lagi dialihkan ke "/", tetapi hanya mendapat rute live.
test("host produksi: tanpa launcher, rute live", async () => {
  __initModeForTest({ ...CONFIG, demo_allowed: false });
  const getState = jest.spyOn(store, "getState");
  const { queryByTestId } = mount("/app/demo", "app.contoh.id");
  await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/app/masuk"));
  expect(document.querySelector('[data-screen="U1"]')).toBeNull();
  expect(document.querySelector('[data-screen="U2"]')).not.toBeNull();
  expect(queryByTestId("home")).toBeNull();
  expect(queryByTestId("mode-ribbon")).toBeNull(); // tidak ada pilihan demo, tidak ada pita
  expect(window.__rdgDemo).toBeUndefined();
  expect(getState).not.toHaveBeenCalled(); // store demo tidak dibaca dalam mode live
  getState.mockRestore();
});

test.each(["/app/warga", "/app/pengelola", "/app/pembeli/bayar/dp-1", "/app"])(
  "host produksi: %s demo tidak dirender", async (path) => {
    __initModeForTest({ ...CONFIG, demo_allowed: false });
    mount(path, "hl5.estora.id");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/app/masuk"));
    expect(Array.from(document.querySelectorAll("[data-screen]")).map((e) => e.dataset.screen)).toEqual(["U2"]);
  }
);

test("host produksi tetap live walau server keliru mengizinkan demo", async () => {
  __initModeForTest(CONFIG, "demo");
  mount("/app/demo", "hl5.estora.id");
  await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/app/masuk"));
  expect(document.querySelector('[data-screen="U1"]')).toBeNull();
  expect(window.__rdgDemo).toBeUndefined();
});

test("host demo + demoAllowed: layar pilih mode", async () => {
  __initModeForTest(CONFIG);
  expect(getMode()).toBeNull();
  mount("/app/warga");
  expect(screen.getByTestId("mode-chooser")).toBeTruthy();
  expect(document.querySelector("[data-screen]")).toBeNull();
  expect(window.__rdgDemo).toBeUndefined();
  fireEvent.click(screen.getByRole("button", { name: /Demo/ }));
  await waitFor(() => expect(document.querySelector('[data-screen="W1"]')).not.toBeNull());
  expect(screen.getByTestId("mode-ribbon").textContent).toBe("Mode demo");
  expect(window.sessionStorage.getItem(MODE_KEY)).toBe("demo");
  expect(typeof window.__rdgDemo.setPersona).toBe("function");
});

test("host demo: pilih Masuk -> rute live dengan pita data asli, tanpa tuas demo", async () => {
  __initModeForTest(CONFIG);
  const getState = jest.spyOn(store, "getState");
  mount("/app/warga");
  fireEvent.click(screen.getByRole("button", { name: /Masuk/ }));
  await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/app/masuk"));
  expect(document.querySelector('[data-screen="U2"]')).not.toBeNull();
  expect(screen.getByTestId("mode-ribbon").textContent).toBe("Data asli");
  expect(window.sessionStorage.getItem(MODE_KEY)).toBe("live");
  expect(window.__rdgDemo).toBeUndefined();
  expect(getState).not.toHaveBeenCalled();
  getState.mockRestore();
});

test("mode demo dipilih: launcher dan tuas demo tersedia", () => {
  mount("/app/demo");
  expect(document.querySelector('[data-screen="U1"]')).not.toBeNull();
  expect(screen.getByTestId("mode-ribbon").textContent).toBe("Mode demo");
  expect(typeof window.__rdgDemo.reset).toBe("function");
});

test("app-config dimuat sekali dari server; gagal -> layar coba lagi", async () => {
  __initModeForTest(null);
  const original = appApi.defaults.adapter;
  const seen = [];
  let up = false;
  appApi.defaults.adapter = async (config) => {
    seen.push(config.url);
    if (!up) throw Object.assign(new Error("Network Error"), { config, isAxiosError: true });
    return { data: { ...CONFIG, demo_allowed: false }, status: 200, statusText: "OK", headers: {}, config, request: {} };
  };
  try {
    const first = mount("/app/warga", "hl5.estora.id");
    expect(document.querySelector("[data-screen]")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("Memuat…");
    await screen.findByText("Tidak ada koneksi. Coba lagi.");
    up = true;
    fireEvent.click(screen.getByRole("button", { name: "Coba lagi" }));
    await waitFor(() => expect(document.querySelector('[data-screen="U2"]')).not.toBeNull());
    first.unmount();
    mount("/app/warga", "hl5.estora.id");
    expect(document.querySelector('[data-screen="U2"]')).not.toBeNull();
    expect(seen).toEqual(["/app-config", "/app-config"]);
  } finally {
    appApi.defaults.adapter = original;
  }
});

test("rupiah", () => {
  expect(rupiah(166000000)).toBe("Rp166.000.000");
});
