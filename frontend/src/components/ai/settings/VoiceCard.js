import React, { useEffect, useState } from "react";
import { Mic } from "lucide-react";
import { saveSettings, saveSttKey, testStt, friendlyError } from "../aiApi";
import { formatDateTimeWIB } from "@/utils/formatters";

const PROVIDERS = { openai: "OpenAI", groq: "Groq" };
const DEFAULT_MODEL = { openai: "gpt-4o-mini-transcribe", groq: "whisper-large-v3-turbo" };
const LIMITS = [
  ["voice_daily_limit", "Batas mikrofon per orang per hari", 30],
  ["voice_wa_daily_limit", "Batas pesan suara WhatsApp per kontak per hari", 10],
  ["voice_max_seconds", "Durasi maksimal rekaman mikrofon (detik)", 60],
  ["voice_wa_max_seconds", "Durasi maksimal pesan suara WhatsApp (detik)", 300],
];
const BTN = "min-h-[44px] rounded-[10px] px-4 text-sm font-semibold disabled:opacity-60";
const FIELD = "min-h-[44px] rounded-[10px] border border-[#C9D8D3] px-3 text-sm text-[#12312F]";

/** Kartu "Suara". Kunci tersimpan TIDAK PERNAH ditampilkan utuh: hanya `key_last4` dari server. */
export default function VoiceCard({ settings, onSaved }) {
  const [enabled, setEnabled] = useState(false);
  const [provider, setProvider] = useState("openai");
  const [model, setModel] = useState(DEFAULT_MODEL.openai);
  const [limits, setLimits] = useState({});
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState(null);
  const voice = settings?.voice || {};

  useEffect(() => {
    if (!settings) return;
    setEnabled(!!settings.voice_enabled);
    const p = PROVIDERS[settings.stt_provider] ? settings.stt_provider : "openai";
    setProvider(p);
    setModel(settings.stt_model || DEFAULT_MODEL[p]);
    setLimits(Object.fromEntries(LIMITS.map(([k, , d]) => [k, String(settings[k] ?? d)])));
  }, [settings]);

  const run = async (name, fn, okText) => {
    setBusy(name); setMsg(null);
    try { const r = await fn(); setMsg({ ok: r?.ok !== false, text: r?.message || okText }); return r || {}; }
    catch (e) { setMsg({ ok: false, text: friendlyError(e, "Gagal diproses.") }); return null; }
    finally { setBusy(""); }
  };

  const changeProvider = (p) => { setProvider(p); setModel(DEFAULT_MODEL[p]); };

  const save = async () => {
    const patch = { voice_enabled: enabled, stt_provider: provider, stt_model: model.trim() };
    for (const [k, label] of LIMITS) {
      const n = Number(String(limits[k] ?? "").replace(/\D/g, ""));
      if (!n) { setMsg({ ok: false, text: `Isi "${label}" dengan angka.` }); return; }
      patch[k] = n;
    }
    if (!patch.stt_model) { setMsg({ ok: false, text: "Isi model suara." }); return; }
    if (await run("save", () => saveSettings(patch), "Pengaturan suara disimpan.")) onSaved?.();
  };

  const saveKey = async () => {
    const k = key.trim();
    if (!k) return;
    const r = await run("key", () => saveSttKey(k, provider), "Kunci suara tersimpan.");
    if (r) { setKey(""); onSaved?.(); }
  };

  const keyProv = voice.key_provider;
  return (
    <section id="suara" aria-labelledby="h-suara" data-testid="voice-card" className="rounded-2xl border border-[#D5E0DC] bg-white p-5">
      <h2 id="h-suara" className="m-0 flex items-center gap-2 font-['Space_Grotesk',Inter,sans-serif] text-xl">
        <Mic className="h-5 w-5 text-[#006284]" aria-hidden="true" /> Suara
      </h2>
      <label className="mt-3 flex min-h-[44px] items-center gap-2 text-sm">
        <input type="checkbox" role="switch" checked={enabled} onChange={(e) => setEnabled(e.target.checked)}
          aria-label="Aktifkan fitur suara" className="h-5 w-5" />
        Aktifkan fitur suara
      </label>
      <div className="mt-2 flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-[13px] text-[#2B4744]">
          Penyedia suara
          <select value={provider} onChange={(e) => changeProvider(e.target.value)} className={`${FIELD} bg-white`}>
            {Object.entries(PROVIDERS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label className="flex min-w-[220px] flex-col gap-1 text-[13px] text-[#2B4744]">
          Model suara
          <input value={model} onChange={(e) => setModel(e.target.value)} className={FIELD} />
        </label>
      </div>
      <div className="mt-3 flex flex-wrap gap-3">
        {LIMITS.map(([k, label]) => (
          <label key={k} className="flex flex-col gap-1 text-[13px] text-[#2B4744]">
            {label}
            <input inputMode="numeric" value={limits[k] ?? ""} onChange={(e) => setLimits((l) => ({ ...l, [k]: e.target.value }))}
              className={`${FIELD} w-40`} />
          </label>
        ))}
      </div>
      <div className="mt-3">
        <button type="button" onClick={save} disabled={!!busy} className={`${BTN} bg-[#006284] text-white hover:bg-[#00454D]`}>Simpan</button>
      </div>
      <p className="mt-4 text-sm text-[#2B4744]" data-testid="stt-key-status">
        {voice.has_key ? `•••• ${String(voice.key_last4 || "").slice(-4)} (${PROVIDERS[keyProv] || keyProv || "—"})` : "Belum ada kunci suara."}
      </p>
      {keyProv && keyProv !== provider ? (
        <p role="status" className="mt-1 text-[13px] text-[#7A3E00]">
          {`Kunci tersimpan untuk ${PROVIDERS[keyProv] || keyProv}; simpan kunci ${PROVIDERS[provider]} untuk mengaktifkan.`}
        </p>
      ) : null}
      <div className="mt-2 flex flex-wrap items-end gap-2">
        <label className="flex min-w-[240px] flex-1 flex-col gap-1 text-[13px] text-[#2B4744]">
          {voice.has_key ? "Ganti kunci API suara" : "Tempel kunci API suara"}
          <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} className={FIELD} />
        </label>
        <button type="button" onClick={saveKey} disabled={!key.trim() || !!busy} className={`${BTN} bg-[#006284] text-white hover:bg-[#00454D]`}>Simpan kunci</button>
        <button type="button" onClick={() => run("test", testStt, "Koneksi suara berhasil.")} disabled={!!busy}
          className={`${BTN} border border-[#B9CFC8] bg-white text-[#12312F]`}>Uji</button>
      </div>
      <p className="mt-1 text-xs text-[#3E5653]">
        Simpan kunci juga memilih penyedia kunci itu. Perubahan lain di kartu ini perlu tombol Simpan dulu.
      </p>
      {voice.last_error ? (
        <p data-testid="stt-last-error" className="mt-2 text-[13px] text-[#9B1C1C]">
          Galat terakhir: {voice.last_error}{voice.last_error_at ? ` (${formatDateTimeWIB(voice.last_error_at)})` : ""}
        </p>
      ) : null}
      {msg ? <p role={msg.ok ? "status" : "alert"} className={`mt-2 text-[13px] ${msg.ok ? "text-[#14532D]" : "text-[#9B1C1C]"}`}>{msg.text}</p> : null}
      <p className="mt-3 text-xs text-[#3E5653]">
        Bila teks pemberitahuan privasi sudah Anda ubah, tambahkan kalimat bahwa pesan suara diubah menjadi teks oleh penyedia layanan suara.
      </p>
    </section>
  );
}
