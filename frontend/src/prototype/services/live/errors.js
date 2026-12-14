// problem+json -> pesan Indonesia untuk pengguna (§8.4). Kode lain jatuh ke pesan umum (T13-b).
const MAINTENANCE = "Layanan sedang pemeliharaan";

export const GENERIC_MESSAGE = "Terjadi kesalahan. Coba lagi.";
export const OFFLINE_MESSAGE = "Tidak ada koneksi. Coba lagi.";

const MESSAGES = {
  state_conflict: "Data sudah berubah, muat ulang",
  replica_set_required: MAINTENANCE,
  estate_not_ready: MAINTENANCE,
  estate_disabled: MAINTENANCE,
  config_missing: MAINTENANCE,
  step_up_required: "Verifikasi ulang diperlukan",
  invalid_code: "Kode salah atau sudah tidak berlaku.",
  rate_limited: "Terlalu sering. Coba lagi nanti.",
};

// Kode yang `detail`-nya sudah ditulis server untuk pengguna.
const SERVER_DETAIL = new Set(["limit_reached", "invalid_request"]);

/** Problem dari galat axios (`response.data`) atau objek problem itu sendiri. */
export function problemOf(input) {
  if (!input || typeof input !== "object") return null;
  if (input.isAxiosError || "response" in input) {
    const data = input.response && input.response.data;
    return data && typeof data === "object" ? data : null;
  }
  return input;
}

/** Menerima galat axios atau objek problem+json. Tanpa respons = galat jaringan. */
export function messageFor(input) {
  if (input && input.isAxiosError && !input.response) return OFFLINE_MESSAGE;
  const problem = problemOf(input);
  const code = problem && problem.code;
  if (SERVER_DETAIL.has(code)) {
    return typeof problem.detail === "string" && problem.detail ? problem.detail : GENERIC_MESSAGE;
  }
  return MESSAGES[code] || GENERIC_MESSAGE;
}
