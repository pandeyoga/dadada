import React, { useState } from "react";
import { Building2, Rocket } from "lucide-react";
import StatusChip from "../../../components/StatusChip";
import { Msg } from "../../resident/security/ui";
import { tanggal } from "../../../lib/format";
import { activateEstate, createEstate, createScope, getSetupStatus, listScopes } from "../../../services/live/manager";
import {
  EstatePicker, HINT, Input, ManagerError, ManagerPage, QueryState, Step, SubmitButton,
  useChosenEstate, useManagerAction, useManagerQuery,
} from "./managerUi";
import OperatorStep from "./SetupOperator";
import { BookStep, TermStep } from "./SetupBooks";
import { ContactsStep, GoLiveStep } from "./SetupContacts";

/** Label butir `missing` dari `GET /estates/{eid}/setup-status` (urutan dari server). */
export const MISSING_LABELS = {
  term: "Ketentuan operator",
  book: "Buku keuangan",
  go_live_period: "Periode mulai tagihan",
  escalation_contact: "Daftar eskalasi",
};

const ESTATE_STATUS = { setup: ["warn", "Tahap setup"], active: ["ok", "Aktif"], archived: ["neutral", "Diarsipkan"] };
const KINDS = [["perumahan", "Perumahan"], ["apartemen", "Apartemen"], ["campuran", "Campuran"]];
const KIND_LABEL = Object.fromEntries(KINDS);
const ZONES = [["Asia/Jakarta", "WIB (Asia/Jakarta)"], ["Asia/Makassar", "WITA (Asia/Makassar)"], ["Asia/Jayapura", "WIT (Asia/Jayapura)"]];
const CODE_RE = /^[A-Z0-9-]{2,16}$/;
const NAME_MAX = 120;

const BLANK_ESTATE = { project_id: "", code: "", name: "", kind: "perumahan", timezone: "Asia/Jakarta" };

/** Langkah pertama bila org belum punya kawasan (T15-a): `POST /estates`. */
function CreateEstate() {
  const [v, setV] = useState(BLANK_ESTATE);
  const act = useManagerAction();
  const set = (patch) => setV((x) => ({ ...x, ...patch }));
  const body = { ...v, project_id: v.project_id.trim(), name: v.name.trim() };
  const ready = body.project_id && CODE_RE.test(body.code) && body.name && body.name.length <= NAME_MAX;

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    await act.run({ create: "estate", body }, (key) => createEstate(body, key));
  };

  return (
    <Step title="Buat kawasan" done={false}>
      <p className={HINT}>Organisasi ini belum punya kawasan. Satu kawasan mengikuti satu proyek.</p>
      <form onSubmit={submit} className="space-y-3" noValidate>
        <Input
          label="ID proyek"
          hint="Salin dari alamat halaman proyek di aplikasi staf (…/projects/ID)."
          value={v.project_id}
          autoComplete="off"
          onChange={(x) => set({ project_id: x })}
        />
        <Input
          label="Kode kawasan"
          hint="2–16 huruf besar, angka, atau tanda hubung. Mis. EST-1."
          value={v.code}
          maxLength={16}
          autoComplete="off"
          onChange={(x) => set({ code: x.toUpperCase() })}
        />
        <Input label="Nama kawasan" value={v.name} maxLength={NAME_MAX} onChange={(x) => set({ name: x })} />
        <Input as="select" label="Jenis" value={v.kind} onChange={(x) => set({ kind: x })}>
          {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </Input>
        <Input as="select" label="Zona waktu" value={v.timezone} onChange={(x) => set({ timezone: x })}>
          {ZONES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </Input>
        <ManagerError error={act.error} />
        <SubmitButton act={act} ready={Boolean(ready)}>
          <Building2 size={17} aria-hidden="true" /> Buat kawasan
        </SubmitButton>
      </form>
    </Step>
  );
}

/** Butir yang kurang untuk aktivasi, apa adanya dari `missing`. */
function Missing({ status }) {
  const items = status.missing || [];
  return (
    <div className="rdg-frost space-y-2 p-4" aria-live="polite">
      {items.length ? (
        <>
          <p className="m-0 text-[14px] font-bold">Belum lengkap untuk aktivasi:</p>
          <ul aria-label="Butir yang kurang" className="m-0 list-disc space-y-1 pl-5 text-[14px]">
            {items.map((m) => <li key={m}>{MISSING_LABELS[m] || m}</li>)}
          </ul>
        </>
      ) : (
        <p className="m-0 text-[14px] font-bold">Semua syarat aktivasi terpenuhi.</p>
      )}
    </div>
  );
}

function EstateStep({ estate }) {
  const [tone, label] = ESTATE_STATUS[estate.status] || ["neutral", estate.status];
  return (
    <Step title="Kawasan" done>
      <p className="m-0 text-[15px] font-semibold">{estate.name}</p>
      <p className={HINT}>{`${estate.code} · ${KIND_LABEL[estate.kind] || estate.kind} · ${estate.timezone}`}</p>
      <StatusChip tone={tone}>{label}</StatusChip>
    </Step>
  );
}

/** Cakupan kawasan (`estate_scopes`): proyek utuh atau satu cluster. */
function ScopeStep({ estate, done }) {
  const scopes = useManagerQuery(["scopes", estate.id], () => listScopes(estate.id));
  const [whole, setWhole] = useState(true);
  const [cluster, setCluster] = useState("");
  const act = useManagerAction();
  const items = (scopes.data && scopes.data.items) || [];
  const body = { cluster_id: whole ? null : cluster.trim() };
  const ready = whole || Boolean(body.cluster_id);

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    const out = await act.run({ eid: estate.id, body }, (key) => createScope(estate.id, body, key));
    if (out) setCluster("");
  };

  return (
    <Step title="Cakupan" done={done}>
      <p className={HINT}>BAST unit di dalam cakupan aktif membentuk rumah tangga di kawasan ini.</p>
      {!scopes.data && <QueryState query={scopes} />}
      {items.length > 0 && (
        <ul aria-label="Cakupan kawasan" className="m-0 list-none space-y-1 p-0 text-[14px]">
          {items.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-2">
              <span>{`${s.cluster_id ? `Cluster ${s.cluster_id}` : "Seluruh proyek"} · mulai ${tanggal(s.valid_from)}`}</span>
              <StatusChip tone={s.status === "active" ? "ok" : "neutral"}>{s.status === "active" ? "Aktif" : "Berakhir"}</StatusChip>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit} className="space-y-2" noValidate>
        <fieldset className="m-0 border-0 p-0">
          <legend className="mb-1 text-[13.5px] font-semibold text-[color:var(--rdg-muted)]">Cakupan baru</legend>
          <label className="flex min-h-[40px] items-center gap-3 text-[14px]">
            <input type="radio" name={`scope-${estate.id}`} checked={whole} onChange={() => setWhole(true)} />
            <span>Seluruh proyek</span>
          </label>
          <label className="flex min-h-[40px] items-center gap-3 text-[14px]">
            <input type="radio" name={`scope-${estate.id}`} checked={!whole} onChange={() => setWhole(false)} />
            <span>Cluster tertentu</span>
          </label>
        </fieldset>
        {!whole && <Input label="ID cluster" value={cluster} autoComplete="off" onChange={setCluster} />}
        <ManagerError error={act.error} />
        <SubmitButton act={act} ready={ready} className="rdg-btn-ghost w-full">Tambah cakupan</SubmitButton>
      </form>
    </Step>
  );
}

/** `POST /estates/{eid}/activate`: tombol hanya aktif saat `can_activate`. */
function ActivateStep({ estate, status }) {
  const act = useManagerAction();
  const active = estate.status === "active";
  const can = Boolean(status && status.can_activate) && estate.status === "setup";

  const activate = async () => {
    if (!can) return;
    await act.run({ eid: estate.id, activate: estate.version }, (key) =>
      activateEstate(estate.id, { version: estate.version }, key)
    );
  };

  return (
    <Step title="Aktifkan kawasan" done={active}>
      {active ? (
        <Msg ok="Kawasan sudah aktif." />
      ) : (
        <>
          <p className={HINT}>
            {can ? "Semua butir lengkap. Setelah aktif, rumah tangga dari BAST baru bisa diundang." : "Lengkapi butir yang kurang sebelum mengaktifkan."}
          </p>
          <ManagerError error={act.error} />
          <SubmitButton act={act} ready={can} type="button" onClick={activate}>
            <Rocket size={17} aria-hidden="true" /> Aktifkan
          </SubmitButton>
        </>
      )}
    </Step>
  );
}

/** Langkah berurutan dari status setup: kawasan → cakupan → operator → buku → ketentuan → go-live → eskalasi → aktifkan. */
function SetupSteps({ estate }) {
  const status = useManagerQuery(["setup", estate.id], () => getSetupStatus(estate.id));
  const s = status.data;
  const flag = (name) => (s ? Boolean(s[name]) : undefined);
  return (
    <>
      {!s && <QueryState query={status} />}
      {s && estate.status === "setup" && <Missing status={s} />}
      <ol className="m-0 list-none space-y-4 p-0">
        <li><EstateStep estate={estate} /></li>
        <li><ScopeStep estate={estate} done={flag("has_scope")} /></li>
        <li><OperatorStep /></li>
        <li><BookStep estate={estate} done={flag("has_book")} /></li>
        <li><TermStep estate={estate} done={flag("has_operator_term")} /></li>
        <li><GoLiveStep estate={estate} done={flag("has_go_live_period")} /></li>
        <li><ContactsStep estate={estate} done={flag("has_escalation_contact")} /></li>
        <li><ActivateStep estate={estate} status={s} /></li>
      </ol>
    </>
  );
}

/** `/app/pengelola/setup`: setup kawasan oleh pemilik org lewat sesi staf. */
export default function EstateSetup() {
  const { estates, items, estate, choose } = useChosenEstate();
  return (
    <ManagerPage id="live-manager-setup" title="Setup kawasan" estateId={estate && estate.id}>
      {!estates.data && <QueryState query={estates} />}
      {estates.data && items.length === 0 && <CreateEstate />}
      <EstatePicker items={items} estate={estate} onChoose={choose} />
      {estate && <SetupSteps key={estate.id} estate={estate} />}
    </ManagerPage>
  );
}
