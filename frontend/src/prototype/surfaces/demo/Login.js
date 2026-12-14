import React, { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, KeyRound, MessageCircle } from "lucide-react";
import Screen from "../../components/Screen";
import MobileShell from "../../components/MobileShell";
import Hero from "../../components/Hero";
import BrandMark from "../../components/BrandMark";
import { FrostCard } from "../../components/GlassCard";
import OtpBoxes, { DevCode } from "../../components/OtpBoxes";
import { getState } from "../../services/store";
import { getMode } from "../../services/mode";
import { requestOtp, verifyOtp, homePathFor } from "../../services/api/session";

const OTP_DIGITS = 6;
const STAFF_DIGITS = 8; // kode masuk dari pengelola (M-08), lewat verifikasi yang sama

export default function Login() {
  const navigate = useNavigate();
  // Mode live: store demo tidak dibaca sama sekali; tujuan dari fasad (profil `GET /me`).
  const live = getMode() === "live";
  const [step, setStep] = useState("phone");
  const [phone, setPhone] = useState("");
  // `message`/`dev_code` hanya ada di respons live; demo cukup `sentTo`.
  const [sent, setSent] = useState({ to: "", message: "", devCode: "" });
  const [staff, setStaff] = useState(false);
  const [code, setCode] = useState("");
  const digits = staff ? STAFF_DIGITS : OTP_DIGITS;
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true; // StrictMode memasang ulang efek
    return () => { alive.current = false; };
  }, []);

  const send = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const r = await requestOtp(phone);
      if (!alive.current) return;
      setSent({ to: r.sentTo, message: r.message || "", devCode: r.dev_code || "" });
      setStaff(false);
      setCode("");
      setStep("otp");
    } catch (err) {
      if (alive.current) setError(err.message);
    } finally {
      if (alive.current) setBusy(false);
    }
  };

  const verify = async (value) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await verifyOtp(value);
      if (alive.current) navigate(homePathFor(live ? undefined : getState()), { replace: true });
    } catch (err) {
      if (alive.current) { setError(err.message); setBusy(false); }
    }
  };

  return (
    <MobileShell>
      <Screen id="U2">
        <Hero height={220}>
          <BrandMark variant="dark" />
          <h1 className="mt-8 mb-1 text-[26px] font-extrabold leading-tight tracking-[-0.02em]">Masuk ke rumah Anda</h1>
          <p className="m-0 text-[14px] text-white/90">Kami kirim kode lewat WhatsApp.</p>
        </Hero>
        <div className="px-5 pb-10 pt-5">
          <FrostCard className="p-5">
            {step === "phone" ? (
              <form onSubmit={send} noValidate>
                <label htmlFor="rdg-phone" className="mb-2 block text-[14px] font-bold">Nomor WhatsApp</label>
                <input
                  id="rdg-phone"
                  type="tel"
                  inputMode="tel"
                  autoComplete="tel"
                  placeholder="0812-3456-7890"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  aria-describedby={error ? "rdg-login-err" : undefined}
                  aria-invalid={error ? "true" : undefined}
                  className="min-h-[52px] w-full rounded-2xl bg-white px-4 text-[17px] font-semibold"
                  style={{ border: "2px solid rgba(0,103,71,0.22)", color: "var(--rdg-ink900)" }}
                />
                {error && <p id="rdg-login-err" role="alert" className="mt-2 mb-0 text-[13px] font-semibold" style={{ color: "var(--rdg-sos-ink)" }}>{error}</p>}
                <button type="submit" disabled={busy} className="rdg-btn-primary mt-4 w-full">
                  <MessageCircle size={18} aria-hidden="true" /> Kirim kode
                </button>
              </form>
            ) : (
              <div>
                {staff ? (
                  <p className="m-0 mb-4 text-[14px]">Masukkan 8 angka kode masuk dari pengelola kawasan untuk <strong>{sent.to}</strong>.</p>
                ) : (
                  <p className="m-0 mb-4 text-[14px]">
                    Masukkan 6 angka yang dikirim ke <strong>{sent.to}</strong>.{live ? "" : " Kode apa pun diterima di demo ini."}
                  </p>
                )}
                {live && !staff && sent.message && <p className="m-0 mb-3 text-[13px]" style={{ color: "var(--rdg-muted)" }}>{sent.message}</p>}
                {!staff && sent.devCode && <div className="mb-3"><DevCode code={sent.devCode} /></div>}
                <OtpBoxes
                  key={digits}
                  length={digits}
                  label={staff ? "Kode dari pengelola 8 angka" : "Kode OTP 6 angka"}
                  value={code}
                  onChange={setCode}
                  onComplete={verify}
                  disabled={busy}
                />
                {error && <p role="alert" className="mt-3 mb-0 text-[13px] font-semibold" style={{ color: "var(--rdg-sos-ink)" }}>{error}</p>}
                <button type="button" disabled={busy || code.length < digits} className="rdg-btn-primary mt-4 w-full" onClick={() => verify(code)}>
                  Masuk
                </button>
                {live && (
                  <button type="button" className="rdg-btn-ghost mt-2 w-full" onClick={() => { setStaff(!staff); setCode(""); setError(""); }}>
                    <KeyRound size={17} aria-hidden="true" /> {staff ? "Pakai kode WhatsApp" : "Pakai kode dari pengelola"}
                  </button>
                )}
                <button type="button" className="rdg-btn-ghost mt-2 w-full" onClick={() => { setStep("phone"); setCode(""); setError(""); }}>
                  <ArrowLeft size={17} aria-hidden="true" /> Ganti nomor
                </button>
              </div>
            )}
          </FrostCard>
        </div>
      </Screen>
    </MobileShell>
  );
}
