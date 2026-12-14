// Klien HTTP warga (live). Token akses hanya di memori; cookie refresh `rdg_refresh` (HttpOnly,
// Path=/api/resident/v1/auth) dikirim peramban karena `withCredentials`. Pola perpanjangan sama
// dengan `F/services/apiClient.js`: satu refresh bersamaan, lalu permintaan diulang sekali.
import axios from "axios";
import { v4 as uuidv4 } from "uuid";

// Sama dengan `apiClient`: kosong saat build multi-instance -> origin halaman.
export const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || window.location.origin;

export const appApi = axios.create({
  baseURL: `${BACKEND_URL}/api/resident/v1`,
  withCredentials: true,
});

let accessToken = null;
let refreshing = null;
// Refresh ditolak 401: 401 berikutnya tidak memicu refresh lagi sampai ada token baru (login).
let sessionEnded = false;
const endedListeners = new Set();

/** Token akses (900 detik) hanya di memori: tidak pernah ke localStorage/sessionStorage. */
export function setAccessToken(token) {
  accessToken = token || null;
  if (accessToken) sessionEnded = false;
}

export function getAccessToken() {
  return accessToken;
}

/** Dipanggil saat refresh ditolak server (sesi benar-benar berakhir). Mengembalikan pelepas. */
export function onSessionEnded(fn) {
  endedListeners.add(fn);
  return () => endedListeners.delete(fn);
}

function endSession() {
  accessToken = null;
  sessionEnded = true;
  endedListeners.forEach((fn) => fn());
}

const unauthenticated = (e) => Boolean(e && e.response && e.response.status === 401);

/** Kunci per aksi pengguna; dipakai ulang saat aksi yang sama diulang (§8.3). */
export function newIdempotencyKey() {
  return uuidv4();
}

/**
 * Satu `POST /auth/refresh` pada satu waktu (single-flight). Refresh kedua yang berbarengan
 * memakai cookie yang sudah diputar, dan R9 menganggap balapan seperti itu pakai ulang.
 * Ditolak 401 -> sesi diakhiri sekali di sini, berapa pun permintaan yang menunggu.
 */
export function refreshAccess() {
  if (!refreshing) {
    refreshing = appApi
      .post("/auth/refresh")
      .then(
        (res) => {
          setAccessToken(res.data && res.data.access_token);
          return res.data;
        },
        (e) => {
          if (unauthenticated(e)) endSession();
          throw e;
        }
      )
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

// Rute yang 401-nya bukan "token akses kedaluwarsa".
const AUTH_ROUTES = /^\/auth\/(refresh|logout|otp\/)/;

appApi.interceptors.request.use((config) => {
  config.__token = accessToken;
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`;
  return config;
});

appApi.interceptors.response.use(
  (res) => res,
  async (err) => {
    const cfg = err && err.config;
    // Tanpa respons = jaringan (Fase 35), bukan sesi mati: jangan refresh, jangan keluarkan.
    if (!cfg || !err.response || err.response.status !== 401) throw err;
    if (cfg.__retried || AUTH_ROUTES.test(String(cfg.url || ""))) throw err;
    // Sesi sudah berakhir dan belum login lagi: tolak tanpa refresh dan tanpa memberi tahu lagi.
    if (sessionEnded) throw err;
    cfg.__retried = true;
    // Token sudah diganti sejak permintaan ini dikirim: cukup ulang dengan token baru.
    if (!accessToken || cfg.__token === accessToken) {
      try {
        await refreshAccess();
      } catch (refreshErr) {
        if (unauthenticated(refreshErr)) throw err; // sesi sudah diakhiri di refreshAccess
        throw refreshErr; // luring atau pemeliharaan: sesi tetap, galatnya diteruskan
      }
    }
    return appApi.request(cfg);
  }
);
