import React from "react";
import { GitBranch, Ban } from "lucide-react";
import { WEIGHT_CLS, SOURCE_BADGE } from "@/components/admin/permissionsMeta";
import { ADMIN } from "@/constants/testIds";

/** Tabel matriks penuh resource x peran dengan editor sel. Murni presentasional:
 *  semua data turunan & mutator datang dari AdminPermissions. */
export default function PermissionsMatrix({
  server, roles, grouped, editable, openCell, setOpenCell,
  roleLabel, labelOf, actionLabel, actionHelp, actionWeight, listActions,
  effective, written, toggle, resetCell, restoreDefault,
}) {
  return (
      <div data-testid={ADMIN.permsMatrix} className="overflow-x-auto rounded-xl border bg-card shadow-[var(--shadow-card)]">
        <table className="w-full min-w-[1100px] text-sm">
          <thead className="bg-secondary/60 text-left text-xs uppercase text-muted-foreground">
            <tr>
              <th className="sticky left-0 z-10 bg-secondary/60 px-4 py-2.5 font-medium">Resource</th>
              {roles.map((r) => (
                <th key={r} className="whitespace-nowrap px-3 py-2.5 font-medium">
                  {roleLabel(r)}
                  {server?.role_meta?.[r]?.custom ? (
                    <span data-testid="admin-permissions-role-custom-badge" data-role={r}
                      className="ml-1.5 rounded-full border border-primary/40 bg-primary/10 px-1.5 py-px text-[9px] font-semibold normal-case text-primary">kustom</span>
                  ) : null}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {grouped.map(([group, list]) => (
              <React.Fragment key={group}>
                <tr data-testid={ADMIN.permsGroupRow} data-group={group} className="bg-secondary/40">
                  <td colSpan={roles.length + 1} className="sticky left-0 px-4 py-1.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-muted-foreground">
                    {group} · {list.length} resource
                  </td>
                </tr>
            {list.map((res) => (
              <tr key={res} data-testid={ADMIN.permsRow} data-resource={res} className="align-top hover:bg-secondary/20">
                <td className="sticky left-0 z-10 bg-card px-4 py-2.5">
                  <p data-testid={ADMIN.permsResourceLabel} className="text-xs font-semibold">{labelOf(res)}</p>
                  <p className="font-mono text-[10px] text-muted-foreground">{res}</p>
                </td>
                {roles.map((role) => {
                  const key = `${res}::${role}`;
                  const eff = effective(res, role);
                  const isOpen = openCell === key;
                  return (
                    <td key={role} className="px-3 py-2.5">
                      <button type="button" data-testid={ADMIN.permsCell}
                        data-resource={res} data-role={role}
                        onClick={() => setOpenCell(isOpen ? null : key)}
                        className={`w-full rounded-md border px-2 py-1.5 text-left transition ${
                          isOpen ? "border-primary bg-primary/5" : "border-transparent hover:border-slate-200 hover:bg-secondary/40"}`}>
                        {eff.perms.length ? (
                          <div className="flex flex-wrap gap-1">
                            {eff.perms.map((p) => (
                              <span key={p} title={actionHelp(p)} data-action={p}
                                className={`rounded border px-1.5 py-0.5 text-[10px] ${WEIGHT_CLS[actionWeight(p)] || ""}`}>
                                {actionLabel(p)}
                              </span>
                            ))}
                          </div>
                        ) : (
                          <span data-testid={ADMIN.permsCellNone}
                            className="text-[11px] text-muted-foreground">
                            {eff.sources.includes("revoked") ? "dicabut admin" : "tidak boleh"}
                          </span>
                        )}
                        {eff.sources.length ? (
                          <div className="mt-1 flex flex-wrap items-center gap-1">
                            {eff.sources.map((s) => (
                              <span key={s} data-testid={ADMIN.permsSource}
                                className={`inline-flex items-center gap-1 rounded border px-1 py-0.5 text-[9px] uppercase ${SOURCE_BADGE[s]?.cls || ""}`}>
                                {s === "inherited" ? <GitBranch className="h-2.5 w-2.5" /> : null}
                                {s === "revoked" ? <Ban className="h-2.5 w-2.5" /> : null}
                                {SOURCE_BADGE[s]?.text || s}
                                {s === "inherited" && eff.inheritedFrom
                                  ? `: ${roleLabel(eff.inheritedFrom)}` : ""}
                              </span>
                            ))}
                          </div>
                        ) : null}
                        {eff.deniedByCode.length ? (
                          <p className="mt-1 text-[9px] uppercase text-rose-600">
                            dilarang kode: {listActions(eff.deniedByCode)}
                          </p>
                        ) : null}
                      </button>

                      {isOpen ? (
                        <div data-testid={ADMIN.permsEditor}
                          className="mt-2 min-w-[260px] rounded-lg border bg-background p-2 shadow-sm">
                          <p className="mb-1.5 text-[11px] font-medium">
                            {roleLabel(role)} · {labelOf(res)} <span className="font-mono text-muted-foreground">({res})</span>
                          </p>
                          {!editable ? (
                            <p className="text-[11px] text-muted-foreground">
                              Hanya bisa dilihat — Anda tidak punya izin mengubah hak akses.
                            </p>
                          ) : (
                            <>
                              <div className="grid grid-cols-2 gap-x-2 gap-y-1">
                                {[...(server?.actions || [])].sort((x, y) => actionWeight(x) - actionWeight(y)).map((a) => {
                                  const w = written(res, role);
                                  const checkedList = w === null ? eff.perms : w;
                                  const fromCode = ((server.code_grants?.[role] || {})[res] || []).includes(a);
                                  const blocked = (server.denied_actions?.[role] || []).includes(a);
                                  return (
                                    <label key={a}
                                      className={`flex items-center gap-1.5 text-[11px] ${blocked ? "opacity-50" : ""}`}>
                                      <input type="checkbox" data-testid={ADMIN.permsAction}
                                        data-action={a}
                                        disabled={blocked}
                                        checked={checkedList.includes(a)}
                                        onChange={() => toggle(res, role, a)} />
                                      <span className="whitespace-nowrap" title={actionHelp(a)}>{actionLabel(a)}</span>
                                      {actionWeight(a) === 3 ? <span className="rounded bg-rose-50 px-1 text-[8px] uppercase text-rose-700" title="Keputusan wewenang — beri dengan hati-hati">berat</span> : null}
                                      {fromCode ? (
                                        <span className="rounded border border-sky-300 bg-sky-50 px-1 text-[8px] uppercase text-sky-700">
                                          kode
                                        </span>
                                      ) : null}
                                    </label>
                                  );
                                })}
                              </div>
                              {((server.code_grants?.[role] || {})[res] || []).length ? (
                                <p className="mt-1.5 text-[10px] text-sky-700">
                                  Aksi bertanda “kode” dipasang di{" "}
                                  <span className="font-mono">rbac.ROLE_GRANTS</span> dan akan
                                  tetap berlaku kecuali seluruh aksi peran ini dikosongkan
                                  (pencabutan penuh).
                                </p>
                              ) : null}
                              <div className="mt-2 flex items-center justify-between gap-2">
                                <div className="flex items-center gap-2.5">
                                  <button type="button" data-testid={ADMIN.permsCellReset}
                                    onClick={() => resetCell(res, role)}
                                    title="Buang suntingan yang belum disimpan pada sel ini"
                                    className="text-[11px] font-medium text-primary hover:underline">
                                    Batalkan suntingan
                                  </button>
                                  <button type="button" data-testid={ADMIN.permsCellDefault}
                                    onClick={() => restoreDefault(res, role)}
                                    title="Kembalikan sel ini ke izin bawaan kode (termasuk membatalkan pencabutan yang sudah tersimpan)"
                                    className="text-[11px] font-medium text-primary hover:underline">
                                    Kembalikan ke bawaan
                                  </button>
                                </div>
                                <button type="button" data-testid={ADMIN.permsCellClose}
                                  onClick={() => setOpenCell(null)}
                                  className="text-[11px] text-muted-foreground hover:underline">
                                  Tutup
                                </button>
                              </div>
                            </>
                          )}
                        </div>
                      ) : null}
                    </td>
                  );
                })}
              </tr>
            ))}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      </div>
  );
}
