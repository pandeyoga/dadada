// Auth warga (Task 10): OTP/kode staf, refresh, keluar, step-up, profil. Badan respons apa adanya.
import { v4 as uuidv4 } from "uuid";
import { appApi, refreshAccess, setAccessToken } from "./http";

// Pengenal perangkat (R15), bukan data live. Satu-satunya kunci localStorage milik klien live.
export const DEVICE_KEY = "rdg_device_id";
const DEVICE_ID = /^[A-Za-z0-9_-]{8,64}$/;

let memoryDeviceId = null;

function deviceId() {
  let saved = null;
  try {
    saved = window.localStorage.getItem(DEVICE_KEY);
  } catch (e) {
    /* storage diblokir */
  }
  if (saved && DEVICE_ID.test(saved)) {
    memoryDeviceId = saved;
    return saved;
  }
  const id = memoryDeviceId || uuidv4().replace(/-/g, "");
  memoryDeviceId = id;
  try {
    window.localStorage.setItem(DEVICE_KEY, id);
  } catch (e) {
    /* tetap di memori selama halaman terbuka */
  }
  return id;
}

/** Nama perangkat untuk daftar "perangkat saya", mis. "Chrome di Android". */
function deviceName() {
  const ua = (typeof navigator !== "undefined" && navigator.userAgent) || "";
  const pick = (pairs) => (pairs.find(([re]) => re.test(ua)) || [null, ""])[1];
  const browser = pick([[/Edg\//, "Edge"], [/Firefox\//, "Firefox"], [/Chrome\/|CriOS\//, "Chrome"], [/Safari\//, "Safari"]]);
  const os = pick([[/Android/, "Android"], [/iPhone|iPad|iPod/, "iOS"], [/Windows/, "Windows"], [/Mac OS X/, "macOS"], [/Linux/, "Linux"]]);
  const name = [browser || "Peramban", os].filter(Boolean).join(" di ");
  return name.slice(0, 60);
}

export function deviceInfo() {
  return { device_id: deviceId(), platform: "web", name: deviceName() };
}

const body = (res) => res.data;

export function requestOtp(phone) {
  return appApi.post("/auth/otp/request", { phone }).then(body);
}

/** OTP 6 digit atau kode dari pengelola 8 digit. Token akses disimpan di memori. */
export async function verifyOtp(phone, code) {
  const data = await appApi.post("/auth/otp/verify", { phone, code, device: deviceInfo() }).then(body);
  setAccessToken(data.access_token);
  return data;
}

export function refreshSession() {
  return refreshAccess();
}

/**
 * Keluar. 204: perangkat dicabut di server. 401: cookie refresh sudah tidak ada atau tidak berlaku,
 * jadi sesi memang sudah berakhir. Keduanya membuang token memori. Galat lain (luring, 5xx): perangkat
 * belum dicabut dan cookie masih berlaku, jadi token dipertahankan dan galatnya diteruskan; pengguna
 * tetap masuk, bukan tampak keluar lalu dipulihkan diam-diam saat halaman dimuat ulang.
 */
export async function logout() {
  try {
    await appApi.post("/auth/logout");
  } catch (err) {
    if (!(err && err.response && err.response.status === 401)) throw err;
  }
  setAccessToken(null);
}

export function stepUpRequest() {
  return appApi.post("/auth/step-up/request").then(body);
}

export function stepUpVerify(code) {
  return appApi.post("/auth/step-up/verify", { code }).then(body);
}

export function getMe() {
  return appApi.get("/me").then(body);
}
