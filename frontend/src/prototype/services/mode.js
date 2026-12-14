// Mode prototipe dari `GET /api/resident/v1/app-config` (§8.2, perubahan legacy #7).
// Konfigurasi hanya di memori; pilihan mode per tab di sessionStorage["rdg_mode"].
import { appApi } from "./live/http";
import { isPrototypeHost } from "../lib/host";

export const MODE_KEY = "rdg_mode";
const MODES = ["demo", "live"];
const EMERGENCY = "112";

let config = null;
let mode = null;
const listeners = new Set();

const defaultFetcher = () => appApi.get("/app-config").then((res) => res.data);

function storedMode() {
  try {
    return window.sessionStorage.getItem(MODE_KEY);
  } catch (e) {
    return null;
  }
}

function storeMode(m) {
  try {
    window.sessionStorage.setItem(MODE_KEY, m);
  } catch (e) {
    /* diblokir: pilihan berlaku sampai halaman dimuat ulang */
  }
}

function notify() {
  listeners.forEach((fn) => fn(mode));
}

/** Respons server -> AppConfig. Demo juga butuh host prototipe di klien (gerbang host). */
function toAppConfig(raw) {
  if (!raw || typeof raw !== "object" || typeof raw.demo_allowed !== "boolean") {
    throw new Error("Konfigurasi aplikasi tidak valid");
  }
  const estate = raw.estate && typeof raw.estate === "object" ? raw.estate : null;
  const extra = (estate && Array.isArray(estate.emergency_numbers) ? estate.emergency_numbers : [])
    .filter((n) => typeof n === "string" && n !== "");
  return {
    demoAllowed: raw.demo_allowed && isPrototypeHost(window.location.hostname),
    estateEnabled: raw.estate_enabled === true,
    estate,
    emergencyNumbers: Array.from(new Set([EMERGENCY, ...extra])),
  };
}

function modeFor(cfg) {
  if (!cfg) return null;
  if (!cfg.demoAllowed) return "live";
  const saved = storedMode();
  return MODES.includes(saved) ? saved : null;
}

/** Muat konfigurasi; mode dihitung ulang dari konfigurasi dan pilihan tab ini. */
export async function loadAppConfig(fetcher = defaultFetcher) {
  const next = toAppConfig(await fetcher());
  config = next;
  mode = modeFor(next);
  notify();
  return next;
}

export function getAppConfig() {
  return config;
}

/** "demo" | "live" | null (demo diizinkan dan belum dipilih, atau konfigurasi belum dimuat). */
export function getMode() {
  return mode;
}

export function chooseMode(m) {
  if (!MODES.includes(m)) throw new Error("Mode tidak dikenal");
  if (!config) throw new Error("Konfigurasi aplikasi belum dimuat");
  if (m === "demo" && !config.demoAllowed) throw new Error("Mode demo tidak tersedia");
  mode = m;
  storeMode(m);
  notify();
  return m;
}

export function subscribeMode(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Uji: pasang konfigurasi (bentuk respons server) dan mode tanpa jaringan. */
export function __initModeForTest(raw, m) {
  const next = raw ? toAppConfig(raw) : null;
  if (m === "demo" && !(next && next.demoAllowed)) throw new Error("Mode demo tidak tersedia");
  config = next;
  mode = m === undefined ? modeFor(next) : m;
}
