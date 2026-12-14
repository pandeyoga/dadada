import React, { useState } from "react";

/**
 * `length` kotak tampilan di atas satu input asli (tempel, isi otomatis SMS, dan pembaca layar tetap
 * jalan). Selain angka dibuang, jadi kode yang ditempel dengan pemisah ("1234-5678") tetap utuh.
 * OTP 6 angka; kode dari pengelola 8 angka (M-08).
 */
export default function OtpBoxes({ value, onChange, onComplete, disabled, length = 6, label, autoFocus = true }) {
  const [focused, setFocused] = useState(autoFocus);
  const wide = length > 6;
  const set = (raw) => {
    const v = raw.replace(/\D/g, "").slice(0, length);
    onChange(v);
    if (v.length === length) onComplete(v);
  };
  return (
    <div className={`relative flex justify-between ${wide ? "gap-1.5" : "gap-2"}`}>
      {Array.from({ length }, (_, i) => {
        const active = focused && i === Math.min(value.length, length - 1);
        return (
          <div
            key={i}
            data-testid="otp-slot"
            aria-hidden="true"
            className={`grid place-items-center rounded-2xl bg-white font-extrabold ${wide ? "h-12 w-9 text-[19px]" : "h-14 w-12 text-[22px]"}`}
            style={{ border: `2px solid ${active ? "var(--rdg-teal)" : "rgba(0,103,71,0.22)"}`, color: "var(--rdg-ink900)" }}
          >
            {value[i] || ""}
          </div>
        );
      })}
      <input
        type="text"
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="[0-9]*"
        autoFocus={autoFocus}
        value={value}
        disabled={disabled}
        aria-label={label || `Kode OTP ${length} angka`}
        onChange={(e) => set(e.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        className="absolute inset-0 h-full w-full cursor-text opacity-0"
        style={{ caretColor: "transparent" }}
      />
    </div>
  );
}

/** Kode uji dari server (`dev_code`, hanya mode pengembangan). Tidak pernah ada di produksi. */
export function DevCode({ code }) {
  if (!code) return null;
  return (
    <p data-testid="dev-code" className="m-0 rounded-xl bg-[#FFF1C7] px-3 py-2 text-[13px]" style={{ color: "var(--rdg-ink900)" }}>
      Kode uji (hanya mode pengembangan): <strong className="tracking-[0.12em]">{code}</strong>
    </p>
  );
}
