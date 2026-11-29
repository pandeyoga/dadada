import React from "react";
import { WEIGHT_CLS } from "@/components/admin/permissionsMeta";
import { ADMIN } from "@/constants/testIds";

/** Legenda arti setiap aksi (dari `actionMeta`). */
export default function ActionLegend({ actionMeta }) {
  return (
  <details data-testid={ADMIN.permsActionLegend} className="rounded-lg border bg-card px-3 py-2 text-sm shadow-[var(--shadow-card)]">
    <summary className="cursor-pointer font-medium">Arti setiap aksi ({Object.keys(actionMeta).length}) — apa yang sebenarnya diizinkan</summary>
    <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
      {Object.entries(actionMeta).sort((a, b) => a[1].weight - b[1].weight).map(([code, m]) => (
        <div key={code} data-testid={ADMIN.permsActionLegendRow} data-action={code} className="flex items-start gap-2 text-xs">
          <span className={`mt-0.5 shrink-0 rounded border px-1.5 py-0.5 text-[10px] ${WEIGHT_CLS[m.weight] || ""}`}>{m.label}</span>
          <span className="text-muted-foreground">{m.help} <span className="font-mono text-[9px]">({code})</span></span>
        </div>
      ))}
    </div>
    <p className="mt-2 text-[11px] text-muted-foreground">Warna merah = keputusan wewenang (uang, kontrak, hak orang lain). Biru = mengubah data. Abu = hanya membaca.</p>
  </details>
  );
}
