import React, { useId, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { UserPlus, UserRound, UserX } from "lucide-react";
import { FrostCard } from "../../components/GlassCard";
import StatusChip from "../../components/StatusChip";
import EmptyState from "../../components/EmptyState";
import Sheet from "../../components/Sheet";
import { Msg } from "../resident/security/ui";
import { tanggal } from "../../lib/format";
import { getMe } from "../../services/live/auth";
import { listMembers, revokeMember } from "../../services/live/household";
import { messageFor } from "../../services/live/errors";
import { isProblem, useActionKey, useLive, useOnline } from "../../lib/useLive";
import { useStepUp } from "./StepUpSheet";
import InviteForm from "./InviteForm";
import { PERMISSIONS, canManage, invitableBy, roleLabel } from "./memberRoles";
import { LivePage, LoadState, MEMBER_STATUS, OfflineNote, statusOf } from "./ui";

const PERM_LABEL = Object.fromEntries(PERMISSIONS);
const memberName = (m) => m.name || "Anggota tanpa nama";

/** Konfirmasi cabut (`DELETE …/members/{mid}?version=`), lewat *step-up*. `state_conflict` -> muat ulang. */
function RevokeSheet({ household, member, onClose, onDone }) {
  const stepUp = useStepUp();
  const action = useActionKey();
  const online = useOnline();
  const qc = useQueryClient();
  const offId = useId();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const membersKey = ["members", household.id];

  const revoke = async () => {
    if (busy || !online) return;
    const key = action.keyFor({ hid: household.id, mid: member.id, version: member.version });
    setBusy(true);
    setError("");
    try {
      await stepUp(() => revokeMember(household.id, member.id, member.version, key));
      action.settle();
      qc.invalidateQueries({ queryKey: membersKey });
      onDone(`Akses ${memberName(member)} dicabut.`);
    } catch (err) {
      action.settle(err);
      setBusy(false);
      if (isProblem(err, "state_conflict")) qc.invalidateQueries({ queryKey: membersKey });
      if (!err.cancelled) setError(messageFor(err));
    }
  };

  return (
    <Sheet open onClose={onClose} title="Cabut akses">
      <div className="space-y-3">
        <p className="m-0 text-[14px]">
          {`${memberName(member)} tidak bisa lagi membuka rumah ${household.unit_code} di aplikasi. Untuk memberi akses lagi, kirim undangan baru.`}
        </p>
        <Msg error={error} />
        <button type="button" className="rdg-btn-sos w-full" disabled={busy || !online} aria-describedby={online ? undefined : offId} onClick={revoke}>
          Cabut akses
        </button>
        <OfflineNote id={offId} online={online} />
        <button type="button" className="rdg-btn-ghost w-full" onClick={onClose}>Batal</button>
      </div>
    </Sheet>
  );
}

function MemberRow({ member: m, manageable, online, offId, onRevoke }) {
  const [tone, label] = statusOf(MEMBER_STATUS, m.status);
  const perms = (m.permissions || []).map((p) => PERM_LABEL[p] || p);
  return (
    <li className="flex items-start gap-3 p-3">
      <span className="rdg-row-icon"><UserRound size={20} aria-hidden="true" /></span>
      <div className="min-w-0 flex-1">
        <p className="m-0 text-[15px] font-semibold leading-snug">{memberName(m)}</p>
        <p className="m-0 text-[13px] text-[color:var(--rdg-muted)]">{[roleLabel(m.role), m.phone_masked].filter(Boolean).join(" · ")}</p>
        {m.valid_until && <p className="m-0 text-[13px] text-[color:var(--rdg-muted)]">{`Berlaku sampai ${tanggal(m.valid_until)}`}</p>}
        {perms.length > 0 && <p className="m-0 text-[12.5px] text-[color:var(--rdg-muted)]">{`Izin: ${perms.join(", ")}`}</p>}
        <div className="mt-1.5"><StatusChip tone={tone}>{label}</StatusChip></div>
      </div>
      {manageable && (
        <button
          type="button"
          className="rdg-icon-btn rdg-icon-btn--light flex-none"
          aria-label={`Cabut akses ${memberName(m)}`}
          disabled={!online}
          aria-describedby={online ? undefined : offId}
          onClick={() => onRevoke(m)}
        >
          <UserX size={18} aria-hidden="true" />
        </button>
      )}
    </li>
  );
}

function Members({ household }) {
  const members = useLive(["members", household.id], () => listMembers(household.id));
  const online = useOnline();
  const offId = useId();
  const [inviting, setInviting] = useState(false);
  const [revoking, setRevoking] = useState(null);
  const [notice, setNotice] = useState("");
  const writable = household.status === "active";
  const mayInvite = writable && invitableBy(household.role).length > 0;
  const items = (members.data && members.data.items) || [];
  const done = (text) => {
    setInviting(false);
    setRevoking(null);
    setNotice(text);
  };

  return (
    <>
      <p className="m-0 text-[14px] text-[color:var(--rdg-muted)]">{`${household.unit_code} · ${household.estate_name}`}</p>
      {!writable && <p className="m-0 text-[13.5px] font-semibold">Rumah tangga sedang tidak aktif; anggota hanya bisa dilihat.</p>}
      <Msg ok={notice} />
      {!members.data && <LoadState query={members} />}
      {members.data && (
        <FrostCard className="!p-1">
          {items.length ? (
            <ul className="m-0 list-none divide-y divide-[color:var(--rdg-line)] p-0">
              {items.map((m) => (
                <MemberRow
                  key={m.id}
                  member={m}
                  manageable={writable && canManage(household.role, m.role)}
                  online={online}
                  offId={offId}
                  onRevoke={(x) => { setNotice(""); setRevoking(x); }}
                />
              ))}
            </ul>
          ) : (
            <EmptyState title="Belum ada anggota" />
          )}
        </FrostCard>
      )}
      {mayInvite && (
        <button
          type="button"
          className="rdg-btn-primary w-full"
          disabled={!online}
          aria-describedby={online ? undefined : offId}
          onClick={() => { setNotice(""); setInviting(true); }}
        >
          <UserPlus size={17} aria-hidden="true" /> Undang anggota
        </button>
      )}
      <OfflineNote id={offId} online={online} />
      <Sheet open={inviting} onClose={() => setInviting(false)} title="Undang anggota">
        {inviting && <InviteForm household={household} onDone={done} />}
      </Sheet>
      {revoking && <RevokeSheet household={household} member={revoking} onClose={() => setRevoking(null)} onDone={done} />}
    </>
  );
}

/** Anggota rumah tangga `?rumah={hid}` (bawaan: rumah pertama di `GET /me`). Tulis lewat *step-up*. */
export default function LiveMembers() {
  const [params] = useSearchParams();
  const me = useLive(["me"], getMe);
  const households = (me.data && me.data.households) || [];
  const hid = params.get("rumah") || (households[0] && households[0].id);
  const household = households.find((h) => h.id === hid);
  return (
    <LivePage id="live-members" title="Anggota rumah" back="/app/warga">
      {!me.data && <LoadState query={me} />}
      {me.data && !household && (
        <FrostCard>
          <EmptyState title="Rumah tidak ditemukan" body="Rumah ini tidak ada di akun Anda.">
            <Link to="/app/warga" className="rdg-btn-ghost">Ke beranda</Link>
          </EmptyState>
        </FrostCard>
      )}
      {household && <Members key={household.id} household={household} />}
    </LivePage>
  );
}
