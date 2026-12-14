// Fasad sesi (§8.1): nama sama dengan sebelum F2. Mode live -> `live/auth`; selain itu demo.
// Layar (mis. U2 Masuk) tidak tahu sumbernya; galat live menjadi Error berpesan Indonesia.
import * as demo from "../demo/session";
import * as live from "../live/auth";
import { messageFor } from "../live/errors";
import { getMode } from "../mode";

// Hanya memori: nomor dari requestOtp untuk verifyOtp(code), dan profil terakhir untuk homePathFor.
let pendingPhone = null;
let me = null;

const isLive = () => getMode() === "live";

function userError(err) {
  return Object.assign(new Error(messageFor(err)), { cause: err });
}

async function liveCall(fn) {
  try {
    return await fn();
  } catch (err) {
    throw userError(err);
  }
}

function demoOnly(name) {
  return (...args) => {
    if (isLive()) throw new Error("Hanya untuk demo");
    return demo[name](...args);
  };
}

export async function requestOtp(phone) {
  if (!isLive()) return demo.requestOtp(phone);
  const res = await liveCall(() => live.requestOtp(phone));
  pendingPhone = phone;
  return { ...res, sentTo: res.masked };
}

/** Live: kode OTP 6 digit atau kode pengelola 8 digit untuk nomor dari requestOtp. */
export async function verifyOtp(code) {
  if (!isLive()) return demo.verifyOtp(code);
  if (!pendingPhone) throw new Error("Minta kode masuk dulu.");
  const phone = pendingPhone;
  await liveCall(() => live.verifyOtp(phone, code));
  pendingPhone = null;
  me = await liveCall(() => live.getMe());
  return me;
}

/** Demo tetap sinkron seperti sebelumnya; live mengembalikan Promise. */
export function logout() {
  if (!isLive()) return demo.logout();
  pendingPhone = null;
  me = null;
  return liveCall(() => live.logout());
}

export const setPersona = demoOnly("setPersona");
export const simulateBast = demoOnly("simulateBast");
export const setLocation = demoOnly("setLocation");

/** Live: tanpa membaca store demo; `state` diabaikan. */
export function homePathFor(state) {
  if (!isLive()) return demo.homePathFor(state);
  if (!me) return "/app/masuk";
  return me.households && me.households.length ? "/app/warga" : "/app/undangan";
}
