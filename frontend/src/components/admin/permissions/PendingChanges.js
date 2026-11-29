import React from "react";
import { ADMIN } from "@/constants/testIds";

/** Daftar perubahan matriks yang belum disimpan. */
export default function PendingChanges({ changes, labelOf, roleLabel, listActions }) {
  return (
  <div data-testid={ADMIN.permsPending}
    className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
    <p className="font-medium">{changes.length} perubahan belum disimpan</p>
    <ul className="mt-1 space-y-0.5 text-[12px]">
      {changes.slice(0, 8).map((c) => (
        <li key={`${c.resource}-${c.role}`} data-testid={ADMIN.permsPendingRow}>
          <b>{labelOf(c.resource)}</b> <span className="font-mono text-[10px] text-muted-foreground">{c.resource}</span> · {roleLabel(c.role)}:{" "}
          {c.from === null ? "mengikuti bawaan" : (c.from.length ? listActions(c.from) : "tidak boleh")}
          {" → "}
          <b>{c.to === null ? "mengikuti bawaan" : (c.to.length ? listActions(c.to) : "tidak boleh")}</b>
        </li>
      ))}
      {changes.length > 8 ? <li>…dan {changes.length - 8} lainnya</li> : null}
    </ul>
  </div>
  );
}
