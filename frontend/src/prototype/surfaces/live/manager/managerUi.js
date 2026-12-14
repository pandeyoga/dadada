// Bagian bersama layar pengelola live (Task 15): sesi staf (`apiClient`), pilihan kawasan (T15-a),
// pesan galat, dan aksi tulis dengan Idempotency-Key per aksi pengguna (T15-c).
import React, { useCallback, useId, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LogIn } from "lucide-react";
import { FrostCard } from "../../../components/GlassCard";
import StatusChip from "../../../components/StatusChip";
import Loading from "../../../components/Loading";
import { rememberReturnTo } from "@/services/sessionBus";
import { listEstates } from "../../../services/live/manager";
import { messageFor, problemOf } from "../../../services/live/errors";
import { newIdempotencyKey } from "../../../services/live/http";
import { STALE_MS, awaitingAnswer, isProblem, useOnline } from "../../../lib/useLive";
import { LivePage, OfflineNote } from "../ui";

export const MGR = "mgr"; // awalan kunci cache layar pengelola (cache live bersama layar warga)
export const STAFF_LOGIN = "/login";
export const SETUP_PATH = "/app/pengelola/setup";
export const HOUSEHOLDS_PATH = "/app/pengelola/rumah-tangga";

// Jawaban final yang berarti data di layar sudah usang: tampilkan pesan lalu muat ulang (T15-I2).
const REFETCH_ON = ["state_conflict", "idempotency_key_reused"];

/** Sesi staf tidak ada atau berakhir. `apiClient` sudah mencoba memperpanjang sebelum 401 sampai sini. */
export const staffUnauthenticated = (err) => Boolean(err && err.response && err.response.status === 401);
/** Staf masuk tetapi tidak berhak (403): mencoba lagi tidak mengubah jawaban. */
const staffForbidden = (err) => Boolean(err && err.response && err.response.status === 403);

const STAFF_MESSAGES = {
  forbidden: "Akun staf ini tidak punya akses untuk tindakan ini.",
  not_found: "Data tidak ditemukan.",
  duplicate: "Data dengan kode yang sama sudah ada.",
  illegal_transition: "Perubahan status ini tidak diizinkan.",
  scope_conflict: "Cakupan bertabrakan dengan cakupan aktif lain.",
  estate_disabled: "Fitur kawasan belum dinyalakan untuk instance ini.",
  request_in_progress: "Permintaan yang sama masih diproses. Tunggu sebentar lalu coba lagi.",
};

/** Pesan Indonesia untuk galat rute pengelola. Kode lain mengikuti `messageFor` (T13-b). */
export function managerMessage(err) {
  if (staffUnauthenticated(err)) return "Anda belum masuk sebagai staf, atau sesi staf sudah berakhir.";
  const p = problemOf(err);
  const code = p && p.code;
  if (code === "invalid_request" && typeof p.detail === "string" && p.detail) return p.detail;
  return STAFF_MESSAGES[code] || messageFor(err);
}

/**
 * Tautan ke halaman masuk aplikasi staf. Tidak pernah dialihkan otomatis (tanpa putaran); halaman
 * ini diingat supaya aplikasi staf mengembalikan ke sini sesudah masuk.
 */
export function StaffLogin() {
  const { pathname, search } = useLocation();
  return (
    <a href={STAFF_LOGIN} className="rdg-btn-primary w-full no-underline" onClick={() => rememberReturnTo(`${pathname}${search}`)}>
      <LogIn size={17} aria-hidden="true" /> Masuk ke aplikasi staf
    </a>
  );
}

/**
 * Ringkasan galat untuk disimpan di state: hanya pesan dan tanda sesi staf. Galat axios mentah membawa
 * `config.data` (badan permintaan, mis. nomor rekening polos), jadi tidak disimpan (T15-b).
 */
export function describeError(err) {
  return { described: true, text: managerMessage(err), login: staffUnauthenticated(err) };
}

/** Galat aksi (ringkasan) atau kueri (mentah): pesan, plus tautan masuk staf bila sesinya berakhir. */
export function ManagerError({ error }) {
  if (!error) return null;
  const d = error.described ? error : describeError(error);
  return (
    <div className="space-y-2">
      <p role="alert" className="m-0 text-[13.5px] font-semibold text-[color:var(--rdg-sos-ink)]">{d.text}</p>
      {d.login && <StaffLogin />}
    </div>
  );
}

/** Kueri pengelola: galat mentah disimpan agar 401 bisa dibedakan. Tanpa percobaan ulang untuk 4xx. */
export function useManagerQuery(key, fn, options = {}) {
  const q = useQuery({ queryKey: [MGR, ...key], queryFn: () => fn(), staleTime: STALE_MS, ...options });
  return { data: q.data, error: q.error, loading: q.isPending, refetch: q.refetch };
}

/** Memuat, atau galat kueri dengan "Coba lagi" (401: tautan masuk staf; 403: tanpa coba lagi). */
export function QueryState({ query }) {
  if (!query.error) return <Loading />;
  return (
    <div className="space-y-2">
      <ManagerError error={query.error} />
      {!staffUnauthenticated(query.error) && !staffForbidden(query.error) && (
        <button type="button" className="rdg-btn-ghost w-full" onClick={() => query.refetch()}>Coba lagi</button>
      )}
    </div>
  );
}

/**
 * Aksi tulis pengelola (T15-c, T15-I2). `run(sig, body, send)`: `sig` = isian pengguna tanpa `version`.
 * Aksi baru memotret `{key, body}` sekali, dengan `version` yang tampil saat diketuk. Selama belum ada
 * jawaban final (jaringan putus, 5xx, `request_in_progress`), ketukan berikutnya dengan `sig` yang sama
 * mengirim potret itu apa adanya: badan identik, kunci sama, walau data sudah dimuat ulang (versi baru).
 * Jawaban final menghapus potret: berhasil -> cache pengelola dimuat ulang, hasilnya badan respons;
 * gagal -> `null` dan ringkasan galat di `error`. `state_conflict`/`idempotency_key_reused` juga memuat
 * ulang data; kirim berikutnya aksi baru dari data itu, tidak pernah dicoba ulang diam-diam.
 * `sig` tidak boleh memuat nilai sensitif (nomor rekening): formulir seperti itu memakai penghitung ubah.
 * Potret badan hanya hidup di ref komponen ini sampai jawaban final (T15-b).
 * Satu permintaan pada satu waktu: ketukan ganda sebelum tombol sempat nonaktif tidak mengirim dua kali.
 */
export function useManagerAction() {
  const online = useOnline();
  const qc = useQueryClient();
  const inflight = useRef(false);
  const snapshot = useRef(null); // {sig, key, body} aksi yang belum dijawab final
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = useCallback(
    async (sig, body, send) => {
      if (inflight.current || !online) return null;
      inflight.current = true;
      const s = JSON.stringify(sig);
      if (!snapshot.current || snapshot.current.sig !== s) snapshot.current = { sig: s, key: newIdempotencyKey(), body };
      const { key, body: frozen } = snapshot.current;
      setBusy(true);
      setError(null);
      try {
        const out = await send(frozen, key);
        snapshot.current = null;
        qc.invalidateQueries({ queryKey: [MGR] });
        return out;
      } catch (err) {
        if (!awaitingAnswer(err)) snapshot.current = null;
        if (REFETCH_ON.some((code) => isProblem(err, code))) qc.invalidateQueries({ queryKey: [MGR] });
        setError(describeError(err));
        return null;
      } finally {
        inflight.current = false;
        setBusy(false);
      }
    },
    [online, qc]
  );
  return { run, busy, error, online };
}

/** Tombol kirim formulir: nonaktif saat belum siap, sibuk, atau luring ("Sedang luring"). */
export function SubmitButton({ act, ready = true, children, className = "rdg-btn-primary w-full", type = "submit", onClick }) {
  const offId = useId();
  return (
    <>
      <button
        type={type}
        className={className}
        disabled={!ready || act.busy || !act.online}
        aria-describedby={act.online ? undefined : offId}
        onClick={onClick}
      >
        {children}
      </button>
      <OfflineNote id={offId} online={act.online} />
    </>
  );
}

/** Satu langkah setup / bagian layar: `<section>` berlabel judulnya (peran region). */
export function Step({ title, done, children }) {
  const id = useId();
  return (
    <section aria-labelledby={id}>
      <FrostCard className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 id={id} className="m-0 text-[16px] font-extrabold">{title}</h2>
          {done !== undefined && <StatusChip tone={done ? "ok" : "warn"}>{done ? "Selesai" : "Belum"}</StatusChip>}
        </div>
        {children}
      </FrostCard>
    </section>
  );
}

/** Tautan antarlayar pengelola; kawasan terpilih ikut dibawa. */
function ManagerNav({ estateId }) {
  const q = estateId ? `?kawasan=${encodeURIComponent(estateId)}` : "";
  return (
    <nav aria-label="Menu pengelola" className="flex gap-2">
      <Link to={`${SETUP_PATH}${q}`} className="rdg-btn-ghost flex-1 no-underline">Setup kawasan</Link>
      <Link to={`${HOUSEHOLDS_PATH}${q}`} className="rdg-btn-ghost flex-1 no-underline">Rumah tangga</Link>
    </nav>
  );
}

export function ManagerPage({ id, title, back, estateId, children }) {
  return (
    <LivePage id={id} title={title} back={back}>
      <ManagerNav estateId={estateId} />
      {children}
    </LivePage>
  );
}

/**
 * Kawasan dari `GET /manager/v1/estates` (T15-a): tidak ada -> `estate` null dan `items` kosong;
 * satu -> itu; beberapa -> sesuai `?kawasan=` (belum dipilih -> null). `restricted`: daftar itu ditolak
 * (403, staf bukan pemilik org); layar yang mendukungnya memakai `wanted` (`?kawasan=`) saja (T15-I3).
 */
export function useChosenEstate() {
  const [params, setParams] = useSearchParams();
  const estates = useManagerQuery(["estates"], listEstates);
  const items = (estates.data && estates.data.items) || [];
  const wanted = params.get("kawasan");
  const estate = items.length === 1 ? items[0] : items.find((e) => e.id === wanted) || null;
  const restricted = staffForbidden(estates.error);
  const choose = (eid) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (eid) next.set("kawasan", eid);
      else next.delete("kawasan");
      return next;
    });
  return { estates, items, estate, choose, wanted, restricted };
}

/** Pemilih kawasan saat org punya lebih dari satu kawasan. */
export function EstatePicker({ items, estate, onChoose }) {
  const id = useId();
  if (items.length < 2) return null;
  return (
    <div>
      <label htmlFor={id} className="block text-[13.5px] font-semibold text-[color:var(--rdg-muted)]">Kawasan</label>
      <select id={id} className={FIELD} value={estate ? estate.id : ""} onChange={(e) => onChoose(e.target.value)}>
        <option value="">Pilih kawasan</option>
        {items.map((e) => <option key={e.id} value={e.id}>{`${e.name} (${e.code})`}</option>)}
      </select>
    </div>
  );
}

export const FIELD = "mt-1 block min-h-[46px] w-full rounded-xl border border-[color:var(--rdg-line)] bg-white px-3 text-[15px] text-rdg-ink900";
export const HINT = "m-0 text-[13px] text-[color:var(--rdg-muted)]";

/** Kolom berlabel; `hint` (opsional) dirujuk lewat `aria-describedby`. */
export function Input({ label, hint, value, onChange, as = "input", children, ...rest }) {
  const id = useId();
  const Tag = as;
  return (
    <div>
      <label htmlFor={id} className="block text-[13.5px] font-semibold text-[color:var(--rdg-muted)]">{label}</label>
      <Tag
        id={id}
        className={as === "textarea" ? `${FIELD} py-2` : FIELD}
        value={value}
        aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(e) => onChange(e.target.value)}
        {...rest}
      >
        {children}
      </Tag>
      {hint && <p id={`${id}-hint`} className={`${HINT} mt-1`}>{hint}</p>}
    </div>
  );
}

/** Kotak centang berlabel. */
export function Check({ label, checked, onChange, disabled }) {
  return (
    <label className="flex min-h-[44px] items-center gap-3 text-[14px] font-semibold">
      <input type="checkbox" className="h-5 w-5 accent-[color:var(--rdg-forest)]" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}
