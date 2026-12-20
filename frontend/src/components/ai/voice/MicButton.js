import React, { useEffect, useRef, useState } from "react";
import { Mic, Square, X } from "lucide-react";
import useVoiceRecorder from "./useVoiceRecorder";

const PERM_MSG = "Izin mikrofon ditolak. Aktifkan mikrofon untuk situs ini di pengaturan browser.";

export function voiceError(e) {
  if (!e?.response) return "Tidak bisa terhubung ke server.";
  const d = e.response?.data?.detail;
  return typeof d === "string" ? d : "Suara gagal diproses. Coba lagi.";
}

const mmss = (sec) => {
  const s = Math.max(0, Math.floor(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

const BTN = "flex h-10 w-10 items-center justify-center rounded-[10px] border border-[#DDE7E3] bg-white text-[#2B4744]";

export default function MicButton({
  available, unavailableHint, maxSeconds = 60, transcribe, onText, onError, disabled,
}) {
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const rec = useVoiceRecorder({
    maxSeconds,
    onRecorded: async (blob, ms) => {
      setBusy(true);
      try {
        const r = await transcribe(blob, ms);
        const t = String((typeof r === "string" ? r : r?.text) ?? "").trim();
        if (alive.current && t) onText?.(t);
      } catch (e) {
        if (alive.current) onError?.(voiceError(e));
      } finally {
        if (alive.current) setBusy(false);
      }
    },
  });

  if (!rec.supported) return null;
  if (!available && !unavailableHint) return null;
  if (!available) {
    return (
      <button type="button" aria-label="Rekam suara" title={unavailableHint} disabled
        className={`${BTN} opacity-60`}>
        <Mic className="h-[18px] w-[18px]" aria-hidden="true" />
      </button>
    );
  }
  if (busy) {
    return (
      <span role="status" className="inline-flex min-h-[40px] items-center text-[13px] text-[#2B4744]">
        Mengubah suara jadi teks…
      </span>
    );
  }
  if (rec.recording) {
    return (
      <span className="inline-flex min-h-[40px] items-center gap-2 text-[13px] text-[#2B4744]">
        <span>{`● ${mmss(rec.elapsedMs / 1000)} / ${mmss(maxSeconds)}`}</span>
        <button type="button" onClick={rec.stop}
          className="inline-flex h-10 items-center gap-1 rounded-[10px] bg-[#00454D] px-2.5 text-white">
          <Square className="h-3.5 w-3.5" aria-hidden="true" />Selesai
        </button>
        <button type="button" onClick={rec.cancel}
          className="inline-flex h-10 items-center gap-1 rounded-[10px] border border-[#DDE7E3] bg-white px-2.5">
          <X className="h-3.5 w-3.5" aria-hidden="true" />Batal
        </button>
      </span>
    );
  }
  const begin = async () => {
    try { await rec.start(); } catch (e) {
      onError?.(e?.name === "NotAllowedError" || e?.name === "SecurityError"
        ? PERM_MSG : "Mikrofon tidak bisa dipakai di perangkat ini.");
    }
  };
  return (
    <button type="button" aria-label="Rekam suara" onClick={begin} disabled={disabled} className={BTN}>
      <Mic className="h-[18px] w-[18px]" aria-hidden="true" />
    </button>
  );
}
