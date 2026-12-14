import React, { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import { KeyRound, RotateCw } from "lucide-react";
import Sheet from "../../components/Sheet";
import OtpBoxes, { DevCode } from "../../components/OtpBoxes";
import { Msg } from "../resident/security/ui";
import { stepUpRequest, stepUpVerify } from "../../services/live/auth";
import { messageFor } from "../../services/live/errors";
import { isProblem, useOnline } from "../../lib/useLive";
import { OfflineNote } from "./ui";

const OTP_DIGITS = 6;
const STAFF_DIGITS = 8;

/** Galat saat pengguna menutup lembar verifikasi: aksi tidak diulang dan tidak perlu pesan galat. */
export function stepUpCancelled() {
  return Object.assign(new Error("Verifikasi ulang dibatalkan."), { cancelled: true });
}

/**
 * Jalankan `action`; bila server menjawab `step_up_required`, minta verifikasi lewat `ask()` lalu ulangi
 * `action` SEKALI (§8.3). `action` menutup kunci idempotensi yang dibuat sekali per aksi pengguna, jadi
 * pengulangan memakai kunci yang sama. Galat lain, atau `ask` ditolak (dibatalkan), diteruskan.
 */
export async function withStepUp(action, ask) {
  try {
    return await action();
  } catch (err) {
    if (!isProblem(err, "step_up_required")) throw err;
    await ask();
    return action();
  }
}

/** Isi lembar: dipasang baru setiap kali lembar dibuka, jadi tidak ada state lama yang perlu direset. */
function StepUpBody({ onVerified }) {
  const online = useOnline();
  const offId = useId();
  const [staff, setStaff] = useState(false);
  const [code, setCode] = useState("");
  const [info, setInfo] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const alive = useRef(false);
  const requested = useRef(false);
  const digits = staff ? STAFF_DIGITS : OTP_DIGITS;

  const send = useCallback(async () => {
    setError("");
    try {
      const r = await stepUpRequest();
      if (alive.current) setInfo(r);
    } catch (err) {
      if (alive.current) setError(messageFor(err));
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    // Kode dikirim sekali per pembukaan lembar (StrictMode memasang efek dua kali).
    if (!requested.current) {
      requested.current = true;
      send();
    }
    return () => {
      alive.current = false;
    };
  }, [send]);

  const verify = async (value) => {
    if (busy || !online) return;
    setBusy(true);
    setError("");
    try {
      const r = await stepUpVerify(value);
      if (alive.current) onVerified(r);
    } catch (err) {
      if (alive.current) {
        setError(messageFor(err));
        setBusy(false);
      }
    }
  };

  const toggle = () => {
    setStaff((x) => !x);
    setCode("");
    setError("");
  };

  return (
    <div className="space-y-3">
      <p className="m-0 text-[14px]">
        {staff
          ? "Masukkan 8 angka kode verifikasi dari pengelola kawasan."
          : "Demi keamanan, masukkan kode verifikasi untuk melanjutkan perubahan ini."}
      </p>
      {!staff && info && info.message && (
        <p className="m-0 text-[13px] text-[color:var(--rdg-muted)]">{info.message}</p>
      )}
      {!staff && info && <DevCode code={info.dev_code} />}
      <OtpBoxes
        key={digits}
        length={digits}
        label={staff ? "Kode dari pengelola 8 angka" : "Kode OTP 6 angka"}
        value={code}
        onChange={setCode}
        onComplete={verify}
        disabled={busy || !online}
        autoFocus={false}
      />
      <Msg error={error} />
      <button
        type="button"
        className="rdg-btn-primary w-full"
        disabled={busy || !online || code.length < digits}
        aria-describedby={online ? undefined : offId}
        onClick={() => verify(code)}
      >
        Verifikasi
      </button>
      <OfflineNote id={offId} online={online} />
      <button type="button" className="rdg-btn-ghost w-full" onClick={toggle}>
        <KeyRound size={17} aria-hidden="true" /> {staff ? "Pakai kode WhatsApp" : "Pakai kode dari pengelola"}
      </button>
      {!staff && (
        <button type="button" className="rdg-btn-ghost w-full" disabled={!online} onClick={send}>
          <RotateCw size={17} aria-hidden="true" /> Kirim ulang kode
        </button>
      )}
    </div>
  );
}

/**
 * Lembar *step-up*: kode OTP `purpose=step_up` (dikirim saat lembar dibuka) atau kode dari pengelola
 * 8 angka. Keduanya lewat `POST /auth/step-up/verify` yang sama. `dev_code` ditampilkan bila ada.
 */
export default function StepUpSheet({ open, onVerified, onClose }) {
  return (
    <Sheet open={open} onClose={onClose} title="Verifikasi ulang">
      {open && <StepUpBody onVerified={onVerified} />}
    </Sheet>
  );
}

const StepUpContext = createContext(null);

/**
 * Satu lembar *step-up* untuk semua layar live. `ask()` membuka lembar dan selesai saat verifikasi
 * berhasil, atau ditolak `stepUpCancelled()` saat lembar ditutup. Beberapa aksi yang menunggu
 * berbarengan berbagi satu verifikasi.
 */
export function StepUpProvider({ children }) {
  const [open, setOpen] = useState(false);
  const waiters = useRef([]);
  const ask = useCallback(
    () =>
      new Promise((resolve, reject) => {
        waiters.current.push({ resolve, reject });
        setOpen(true);
      }),
    []
  );
  const settle = (ok, value) => {
    const ws = waiters.current;
    waiters.current = [];
    setOpen(false);
    ws.forEach((w) => (ok ? w.resolve(value) : w.reject(stepUpCancelled())));
  };
  useEffect(
    () => () => {
      const ws = waiters.current;
      waiters.current = [];
      ws.forEach((w) => w.reject(stepUpCancelled()));
    },
    []
  );
  return (
    <StepUpContext.Provider value={ask}>
      {children}
      <StepUpSheet open={open} onVerified={(r) => settle(true, r)} onClose={() => settle(false)} />
    </StepUpContext.Provider>
  );
}

/** `withStepUp` yang terikat ke lembar milik `StepUpProvider`. */
export function useStepUp() {
  const ask = useContext(StepUpContext);
  if (!ask) throw new Error("useStepUp harus di dalam StepUpProvider");
  return useCallback((action) => withStepUp(action, ask), [ask]);
}
