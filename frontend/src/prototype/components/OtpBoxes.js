import React, { useEffect, useRef, useState } from "react";

const digitsOf = (s) => String(s || "").replace(/\D/g, "");

/**
 * `length` kotak tampilan di atas satu input asli (isi otomatis SMS dan pembaca layar tetap jalan).
 * OTP 6 angka; kode dari pengelola 8 angka (M-08).
 * - `maxLength` menolak ketukan pada kotak penuh. Ketukan yang tetap lolos (beberapa keyboard
 *   mengabaikan `maxLength`) diabaikan: kode tidak bergeser dan tidak dikirim ulang. Setiap verifikasi
 *   gagal memakan jatah percobaan OTP.
 * - Tempel ditangani sendiri: selain angka dibuang lalu dipotong `length`, jadi "1234-5678" utuh.
 * - `onComplete` hanya saat isi berubah menjadi kode lengkap yang belum dikirim; kode yang sama baru
 *   dikirim lagi setelah diubah (mis. dihapus satu angka lalu diketik ulang) atau lewat tombol.
 */
export default function OtpBoxes({ value, onChange, onComplete, disabled, length = 6, label, autoFocus = true }) {
  const [focused, setFocused] = useState(autoFocus);
  // Kode lengkap terakhir yang diserahkan ke `onComplete`; dilepas setelah isi tidak lengkap lagi
  // (diketik ulang atau dikosongkan induk), bukan di tengah peristiwa yang berdekatan.
  const fired = useRef(null);
  useEffect(() => {
    if (value.length < length) fired.current = null;
  }, [value, length]);
  const wide = length > 6;
  const commit = (v) => {
    if (v === value) return;
    onChange(v);
    if (v.length === length && v !== fired.current) {
      fired.current = v;
      onComplete(v);
    }
  };
  const change = (e) => {
    const v = digitsOf(e.target.value);
    if (v.length > length) return;
    commit(v);
  };
  const paste = (e) => {
    if (!e.clipboardData) return;
    e.preventDefault();
    const v = digitsOf(e.clipboardData.getData("text")).slice(0, length);
    if (v) commit(v);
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
        maxLength={length}
        autoFocus={autoFocus}
        value={value}
        disabled={disabled}
        aria-label={label || `Kode OTP ${length} angka`}
        onChange={change}
        onPaste={paste}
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
