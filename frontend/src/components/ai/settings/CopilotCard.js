import React, { useEffect, useState } from "react";
import { saveSettings, friendlyError } from "../aiApi";

const EFFORTS = ["low", "medium", "high", "xhigh", "max"];

export default function CopilotCard({ settings, onChanged }) {
  const [effort, setEffort] = useState("medium");
  const [rounds, setRounds] = useState("6");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  useEffect(() => {
    setEffort(settings?.effort_copilot || "medium");
    setRounds(String(settings?.copilot_max_tool_rounds ?? 6));
  }, [settings?.effort_copilot, settings?.copilot_max_tool_rounds]);

  const save = async () => {
    const n = Number(rounds);
    if (!Number.isInteger(n) || n < 2 || n > 12) { setMsg({ ok: false, text: "Batas langkah harus bilangan bulat 2 sampai 12." }); return; }
    setBusy(true); setMsg(null);
    try {
      await saveSettings({ effort_copilot: effort, copilot_max_tool_rounds: n });
      setMsg({ ok: true, text: "Pengaturan Copilot disimpan." }); onChanged?.();
    } catch (e) { setMsg({ ok: false, text: friendlyError(e, "Pengaturan Copilot gagal disimpan.") }); }
    finally { setBusy(false); }
  };

  return (
    <section id="copilot" aria-labelledby="h-copilot" data-testid="ai-copilot-settings" className="rounded-2xl border border-[#D5E0DC] bg-white p-5">
      <h2 id="h-copilot" className="m-0 font-['Space_Grotesk',Inter,sans-serif] text-xl">Copilot</h2>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-[13px] text-[#2B4744]">Effort Copilot
          <select value={effort} onChange={(e) => setEffort(e.target.value)}
            className="min-h-[44px] rounded-[10px] border border-[#C9D8D3] px-3 text-sm text-[#12312F]">
            {EFFORTS.map((x) => <option key={x} value={x}>{x}</option>)}
          </select>
          <span className="text-xs text-[#3E5653]">Makin tinggi, jawaban makin dalam tetapi makin mahal. Bawaan: medium.</span>
        </label>
        <label className="flex flex-col gap-1 text-[13px] text-[#2B4744]">Batas langkah alat Copilot
          <input type="number" min={2} max={12} step={1} value={rounds} onChange={(e) => setRounds(e.target.value)}
            className="min-h-[44px] rounded-[10px] border border-[#C9D8D3] px-3 text-sm text-[#12312F]" />
          <span className="text-xs text-[#3E5653]">Jumlah putaran alat per pertanyaan (2 sampai 12, bawaan 6); setelah itu AI menjawab dengan data yang ada.</span>
        </label>
      </div>
      <button type="button" onClick={save} disabled={busy}
        className="mt-4 min-h-[44px] rounded-[10px] bg-[#006284] px-4 text-sm font-semibold text-white hover:bg-[#00454D] disabled:opacity-60">Simpan pengaturan Copilot</button>
      {msg ? <p role={msg.ok ? "status" : "alert"} className={`mt-2 text-[13px] ${msg.ok ? "text-[#14532D]" : "text-[#9B1C1C]"}`}>{msg.text}</p> : null}
    </section>
  );
}
