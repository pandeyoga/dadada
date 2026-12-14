import React, { useEffect, useId, useRef, useState } from "react";
import { KeyRound, ShieldAlert } from "lucide-react";
import Sheet from "../../../components/Sheet";
import { issueLoginCode } from "../../../services/live/manager";
import { useActionKey, useOnline } from "../../../lib/useLive";
import { OfflineNote } from "../ui";
import { roleLabel } from "../memberRoles";
import { HINT, Input, ManagerError, describeError } from "./managerUi";

export const REASON_MIN = 10; // alasan `step_up` (R5)
const REASON_MAX = 200;
export const REPLAYED_TEXT = "Kode sudah dibuat untuk permintaan ini dan tidak bisa ditampilkan lagi. Buat kode baru.";

const pad = (n) => String(n).padStart(2, "0");

/** Hitung mundur dari `expires_at` server; habis -> `onExpire` (kode dibuang). */
function Countdown({ end, onExpire }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const left = Math.max(0, Math.ceil((end - now) / 1000));
  useEffect(() => {
    if (left === 0) onExpire();
  }, [left, onExpire]);
  return (
    <p role="timer" aria-live="off" className="m-0 text-center text-[14px] font-semibold">
      {`Berlaku ${pad(Math.floor(left / 60))}:${pad(left % 60)}`}
    </p>
  );
}

/**
 * Isi lembar. Kode hanya ada di state komponen ini (T15-b): tidak di cache react-query, state global,
 * storage, atau log. Lembar ditutup = komponen dilepas = kode dibuang. Satu Idempotency-Key per aksi;
 * dicoba lagi setelah galat sementara memakai kunci yang sama, dan server lalu menjawab `replayed`
 * tanpa kode (R16): tombol "Buat kode baru" memakai kunci baru.
 */
function LoginCodeBody({ household, member, onClose }) {
  const [purpose, setPurpose] = useState("login");
  const [reason, setReason] = useState("");
  const [result, setResult] = useState(null); // {code, end, loginWith} | {replayed} | {expired}
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const action = useActionKey();
  const online = useOnline();
  const alive = useRef(true);
  const inflight = useRef(false); // ketukan ganda: jawaban `replayed` kedua tidak boleh menimpa kode
  const offId = useId();
  const name = member.full_name || "Anggota tanpa nama";
  const text = reason.trim();
  const ready = purpose === "login" || text.length >= REASON_MIN;

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const issue = async () => {
    if (!ready || inflight.current || !online) return;
    inflight.current = true;
    const body = { purpose, ...(text ? { reason: text } : {}) };
    const key = action.keyFor({ hid: household.id, mid: member.id, body });
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const out = await issueLoginCode(household.id, member.id, body, key);
      action.settle(); // jawaban final: aksi berikutnya memakai kunci baru
      if (!alive.current) return; // lembar sudah ditutup: kode tidak disimpan di mana pun
      if (out.replayed || !out.code) {
        setResult({ replayed: true });
      } else {
        const end = Date.parse(out.expires_at);
        setResult({
          code: out.code,
          loginWith: out.login_with || "",
          end: Number.isFinite(end) ? end : Date.now() + (out.ttl_minutes || 10) * 60000,
        });
      }
    } catch (err) {
      action.settle(err);
      if (alive.current) setError(describeError(err));
    } finally {
      inflight.current = false;
      if (alive.current) setBusy(false);
    }
  };

  const expire = useRef(() => setResult({ expired: true })).current;

  if (result && result.code) {
    return (
      <div className="space-y-3">
        <p className="m-0 text-[14px]">{`Kode masuk untuk ${name}${result.loginWith ? `, masuk dengan nomor ${result.loginWith}` : ""}:`}</p>
        <p className="m-0 select-all text-center font-mono text-[34px] font-extrabold tracking-[0.18em]">{result.code}</p>
        <Countdown end={result.end} onExpire={expire} />
        <p role="note" className="m-0 flex items-start gap-2 rounded-xl bg-[color:var(--rdg-sos-soft,#fff1f0)] p-3 text-[13.5px] font-semibold text-[color:var(--rdg-sos-ink)]">
          <ShieldAlert size={18} aria-hidden="true" className="mt-0.5 flex-none" />
          <span>Bacakan langsung atau tunjukkan kepada warga yang bersangkutan; jangan kirim lewat kanal umum (grup WhatsApp, email, media sosial).</span>
        </p>
        <p className={HINT}>Kode hanya tampil sekali. Setelah lembar ini ditutup, kode tidak bisa dilihat lagi.</p>
        <button type="button" className="rdg-btn-primary w-full" onClick={onClose}>Selesai</button>
      </div>
    );
  }

  if (result) {
    return (
      <div className="space-y-3">
        <p role="status" className="m-0 text-[14px] font-semibold">
          {result.replayed ? REPLAYED_TEXT : "Kode sudah kedaluwarsa. Buat kode baru bila masih diperlukan."}
        </p>
        <ManagerError error={error} />
        <button type="button" className="rdg-btn-primary w-full" disabled={busy || !online} aria-describedby={online ? undefined : offId} onClick={issue}>
          <KeyRound size={17} aria-hidden="true" /> Buat kode baru
        </button>
        <OfflineNote id={offId} online={online} />
        <button type="button" className="rdg-btn-ghost w-full" onClick={onClose}>Tutup</button>
      </div>
    );
  }

  return (
    <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); issue(); }}>
      <p className="m-0 text-[14px]">{`${name} · ${roleLabel(member.role)} · rumah ${household.unit_code}`}</p>
      <fieldset className="m-0 border-0 p-0">
        <legend className="mb-1 text-[13.5px] font-semibold text-[color:var(--rdg-muted)]">Jenis kode</legend>
        {[["login", "Masuk (login)"], ["step_up", "Verifikasi ulang (step-up)"]].map(([value, label]) => (
          <label key={value} className="flex min-h-[44px] items-center gap-3 text-[14px]">
            <input type="radio" name={`${offId}-purpose`} value={value} checked={purpose === value} onChange={() => setPurpose(value)} />
            <span>{label}</span>
          </label>
        ))}
      </fieldset>
      <p className={HINT}>
        {purpose === "login"
          ? "Untuk masuk aplikasi bila kode WhatsApp tidak sampai. Berlaku 10 menit."
          : "Untuk verifikasi ulang perubahan penting. Semua pemilik rumah diberi tahu. Berlaku 10 menit."}
      </p>
      <Input
        as="textarea"
        rows={2}
        label="Alasan"
        hint={purpose === "step_up" ? `Wajib, minimal ${REASON_MIN} karakter. Dicatat di log akses.` : "Opsional. Dicatat di log akses."}
        value={reason}
        maxLength={REASON_MAX}
        onChange={setReason}
      />
      <ManagerError error={error} />
      <button type="submit" className="rdg-btn-primary w-full" disabled={!ready || busy || !online} aria-describedby={online ? undefined : offId}>
        <KeyRound size={17} aria-hidden="true" /> Buat kode
      </button>
      <OfflineNote id={offId} online={online} />
    </form>
  );
}

/** Lembar kode masuk anggota (`POST /households/{hid}/members/{mid}/login-code`). */
export default function LoginCodeSheet({ household, member, onClose }) {
  const open = Boolean(member);
  return (
    <Sheet open={open} onClose={onClose} title="Kode masuk anggota">
      {open && <LoginCodeBody household={household} member={member} onClose={onClose} />}
    </Sheet>
  );
}
