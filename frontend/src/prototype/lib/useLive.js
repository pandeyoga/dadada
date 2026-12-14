// Data live di layar (§8.4): kueri react-query per sumber daya, status daring, dan kunci idempotensi
// per aksi pengguna (§8.3). Tidak ada data live yang ditulis ke localStorage.
import { useCallback, useRef, useSyncExternalStore } from "react";
import { QueryClient, useQuery } from "@tanstack/react-query";
import { newIdempotencyKey } from "../services/live/http";
import { messageFor, problemOf } from "../services/live/errors";

export const STALE_MS = 30_000;

/** Galat tanpa respons atau 5xx: sementara (jaringan/pemeliharaan), bukan jawaban final server. */
const transient = (err) => !(err && err.response) || err.response.status >= 500;

/** `true` bila galat adalah problem+json berkode `code`. */
export function isProblem(err, code) {
  const p = problemOf(err);
  return Boolean(p && p.code === code);
}

/**
 * Cache khusus layar live, terpisah dari cache aplikasi lama; dibersihkan saat sesi berakhir (T14-a).
 * `offlineFirst`: kueri tetap dicoba saat luring lalu jatuh ke data cache, bukan berhenti diam.
 */
export function createLiveQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: STALE_MS,
        networkMode: "offlineFirst",
        retry: (count, err) => count < 1 && transient(err),
      },
    },
  });
}

/** Kueri live: `{data, error (pesan Indonesia), loading, updatedAt, refetch}`. */
export function useLive(queryKey, fn, options = {}) {
  const q = useQuery({ queryKey, queryFn: () => fn(), staleTime: STALE_MS, ...options });
  return {
    data: q.data,
    error: q.error ? messageFor(q.error) : "",
    loading: q.isPending,
    updatedAt: q.dataUpdatedAt,
    refetch: q.refetch,
  };
}

function subscribeOnline(fn) {
  window.addEventListener("online", fn);
  window.addEventListener("offline", fn);
  return () => {
    window.removeEventListener("online", fn);
    window.removeEventListener("offline", fn);
  };
}

const onlineNow = () => typeof navigator === "undefined" || navigator.onLine !== false;

/** `navigator.onLine` + peristiwa `online`/`offline`. Luring: tombol tulis nonaktif, tanpa antrean (§8.4). */
export function useOnline() {
  return useSyncExternalStore(subscribeOnline, onlineNow, () => true);
}

/** Galat yang belum jawaban final server: aksi yang sama dicoba lagi dengan kunci yang sama. */
export const awaitingAnswer = (err) =>
  Boolean(err && (err.cancelled || transient(err) || isProblem(err, "request_in_progress")));

/**
 * Idempotency-Key per aksi pengguna (§8.3). Percobaan ulang (otomatis atau manual) dengan isi yang sama
 * memakai kunci yang sama sampai ada respons final; isi lain atau respons final -> kunci baru.
 * Jaringan putus, 5xx, `request_in_progress`, atau verifikasi dibatalkan bukan respons final.
 */
export function useActionKey() {
  const ref = useRef(null);
  const keyFor = useCallback((payload) => {
    const sig = JSON.stringify(payload);
    if (!ref.current || ref.current.sig !== sig) ref.current = { sig, key: newIdempotencyKey() };
    return ref.current.key;
  }, []);
  const settle = useCallback((err) => {
    if (!awaitingAnswer(err)) ref.current = null;
  }, []);
  return { keyFor, settle };
}
