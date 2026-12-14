import React, { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { KeyRound, UserRound } from "lucide-react";
import { FrostCard } from "../../../components/GlassCard";
import StatusChip from "../../../components/StatusChip";
import EmptyState from "../../../components/EmptyState";
import Sheet from "../../../components/Sheet";
import { Msg } from "../../resident/security/ui";
import { tanggal } from "../../../lib/format";
import { getHousehold, reinstateHousehold, suspendHousehold } from "../../../services/live/manager";
import { roleLabel } from "../memberRoles";
import { HOUSEHOLD_STATUS, MEMBER_STATUS, statusOf } from "../ui";
import {
  HINT, HOUSEHOLDS_PATH, Input, ManagerError, ManagerPage, QueryState, Step, SubmitButton,
  useManagerAction, useManagerQuery,
} from "./managerUi";
import LoginCodeSheet from "./LoginCodeSheet";

export const SOURCE_LABELS = { bast_live: "BAST baru", bast_backfill: "Data lama (backfill)", manual: "Manual" };
const REASON_MIN = 10;
const REASON_MAX = 200;
const OPEN_HOUSEHOLD = new Set(["pending_activation", "active"]);
const OPEN_MEMBER = new Set(["invited", "active"]);

const MODES = {
  suspend: { title: "Tangguhkan rumah tangga", button: "Tangguhkan", call: suspendHousehold, done: "Rumah tangga ditangguhkan.",
    body: "Anggota tidak bisa memakai aplikasi untuk rumah ini sampai diaktifkan lagi." },
  reinstate: { title: "Aktifkan lagi rumah tangga", button: "Aktifkan lagi", call: reinstateHousehold, done: "Rumah tangga aktif lagi.",
    body: "Hanya bisa bila kepemilikan unit masih berlaku dan ada anggota pemilik yang aktif." },
};

/** Tangguhkan / aktifkan lagi dengan alasan 10–200 karakter dan `version` rumah tangga. */
function StatusSheet({ household, mode, onClose, onDone }) {
  const m = MODES[mode];
  const [reason, setReason] = useState("");
  const act = useManagerAction();
  const text = reason.trim();
  const ready = text.length >= REASON_MIN && text.length <= REASON_MAX;

  const submit = async (e) => {
    e.preventDefault();
    if (!ready) return;
    const body = { reason: text, version: household.version };
    const out = await act.run({ hid: household.id, mode, reason: text }, body, (b, key) => m.call(household.id, b, key));
    if (out) onDone(m.done);
  };

  return (
    <Sheet open onClose={onClose} title={m.title}>
      <form onSubmit={submit} className="space-y-3" noValidate>
        <p className="m-0 text-[14px]">{`Rumah ${household.unit_code}. ${m.body}`}</p>
        <Input
          as="textarea"
          rows={3}
          label="Alasan"
          hint={`Wajib, ${REASON_MIN}–${REASON_MAX} karakter. Dicatat bersama perubahan status.`}
          value={reason}
          maxLength={REASON_MAX}
          onChange={setReason}
        />
        <ManagerError error={act.error} />
        <SubmitButton act={act} ready={ready} className={mode === "suspend" ? "rdg-btn-sos w-full" : "rdg-btn-primary w-full"}>
          {m.button}
        </SubmitButton>
        <button type="button" className="rdg-btn-ghost w-full" onClick={onClose}>Batal</button>
      </form>
    </Sheet>
  );
}

function MemberRow({ member: m, canIssue, onCode }) {
  const [tone, label] = statusOf(MEMBER_STATUS, m.status);
  const name = m.full_name || "Anggota tanpa nama";
  return (
    <li className="flex items-start gap-3 p-3">
      <span className="rdg-row-icon"><UserRound size={20} aria-hidden="true" /></span>
      <div className="min-w-0 flex-1">
        <p className="m-0 text-[15px] font-semibold leading-snug">{name}</p>
        <p className="m-0 text-[13px] text-[color:var(--rdg-muted)]">{roleLabel(m.role)}</p>
        {m.phone_masked && <p className="m-0 text-[13px] text-[color:var(--rdg-muted)]">{m.phone_masked}</p>}
        {m.status === "invited" && m.invite_expires_at && (
          <p className="m-0 text-[13px] text-[color:var(--rdg-muted)]">{`Undangan berlaku sampai ${tanggal(m.invite_expires_at)}`}</p>
        )}
        <div className="mt-1.5"><StatusChip tone={tone}>{label}</StatusChip></div>
      </div>
      {canIssue && OPEN_MEMBER.has(m.status) && (
        <button type="button" className="rdg-icon-btn rdg-icon-btn--light flex-none" aria-label={`Buat kode masuk untuk ${name}`} onClick={() => onCode(m)}>
          <KeyRound size={18} aria-hidden="true" />
        </button>
      )}
    </li>
  );
}

/** Detail rumah tangga untuk pengelola: anggota (nomor masked), status, dan kode masuk. */
export default function HouseholdDetail({ hid }) {
  const [params] = useSearchParams();
  const detail = useManagerQuery(["household", hid], () => getHousehold(hid));
  const [mode, setMode] = useState(null);
  const [coding, setCoding] = useState(null);
  const [notice, setNotice] = useState("");
  const h = detail.data;
  const eid = (h && h.estate_id) || params.get("kawasan") || "";
  const back = `${HOUSEHOLDS_PATH}${eid ? `?kawasan=${encodeURIComponent(eid)}` : ""}`;
  const open = h && OPEN_HOUSEHOLD.has(h.status);
  // Hanya dari `active` (I-2): rumah tangga yang menunggu aktivasi tidak bisa dihidupkan lagi bila ditangguhkan.
  const canSuspend = h && h.status === "active";

  return (
    <ManagerPage id="live-manager-household" title="Detail rumah tangga" back={back} estateId={eid}>
      {!h && <QueryState query={detail} />}
      {h && (
        <>
          <FrostCard className="space-y-1.5">
            <p className="m-0 text-[20px] font-extrabold">{h.unit_code}</p>
            <StatusChip tone={statusOf(HOUSEHOLD_STATUS, h.status)[0]}>{statusOf(HOUSEHOLD_STATUS, h.status)[1]}</StatusChip>
            {h.status_reason && <p className="m-0 text-[14px]">{`Alasan: ${h.status_reason}`}</p>}
            <p className={HINT}>{`${SOURCE_LABELS[h.onboarding.source] || h.onboarding.source} · IPL mulai ${h.ipl_start_period} · sejak ${tanggal(h.started_on)}`}</p>
          </FrostCard>
          <Msg ok={notice} />
          {canSuspend && (
            <button type="button" className="rdg-btn-ghost w-full" onClick={() => { setNotice(""); setMode("suspend"); }}>Tangguhkan</button>
          )}
          {h.status === "suspended" && (
            <button type="button" className="rdg-btn-primary w-full" onClick={() => { setNotice(""); setMode("reinstate"); }}>Aktifkan lagi</button>
          )}
          <Step title="Anggota">
            {h.members.length ? (
              <ul className="m-0 list-none divide-y divide-[color:var(--rdg-line)] p-0">
                {h.members.map((m) => <MemberRow key={m.id} member={m} canIssue={open} onCode={setCoding} />)}
              </ul>
            ) : (
              <EmptyState title="Belum ada anggota" />
            )}
          </Step>
          {mode && (
            <StatusSheet
              household={h}
              mode={mode}
              onClose={() => setMode(null)}
              onDone={(text) => { setMode(null); setNotice(text); }}
            />
          )}
          <LoginCodeSheet household={h} member={coding} onClose={() => setCoding(null)} />
        </>
      )}
    </ManagerPage>
  );
}
