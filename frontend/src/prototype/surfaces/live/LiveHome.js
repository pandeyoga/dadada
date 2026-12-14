import React, { useId, useState } from "react";
import { Link } from "react-router-dom";
import { Home, LogOut, MailOpen, Users } from "lucide-react";
import { FrostCard } from "../../components/GlassCard";
import StatusChip from "../../components/StatusChip";
import EmptyState from "../../components/EmptyState";
import { getMe } from "../../services/live/auth";
import { listInvitations } from "../../services/live/household";
import { useLive, useOnline } from "../../lib/useLive";
import { Msg } from "../resident/security/ui";
import { useLiveSession } from "./LiveShell";
import { roleLabel } from "./memberRoles";
import { HOUSEHOLD_STATUS, LivePage, LoadState, OfflineNote, statusOf } from "./ui";

function HouseholdCard({ household: h }) {
  const [tone, label] = statusOf(HOUSEHOLD_STATUS, h.status);
  return (
    <FrostCard>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="m-0 text-[20px] font-extrabold leading-tight">{h.unit_code}</p>
          <p className="m-0 text-[13.5px] text-[color:var(--rdg-muted)]">{h.estate_name}</p>
        </div>
        <StatusChip tone={tone}>{label}</StatusChip>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[13px] text-[color:var(--rdg-muted)]">
        <span>Peran Anda:</span>
        <StatusChip tone="info" icon={null}>{roleLabel(h.role)}</StatusChip>
      </div>
      <Link to={`/app/warga/anggota?rumah=${encodeURIComponent(h.id)}`} className="rdg-btn-ghost mt-3 w-full">
        <Users size={17} aria-hidden="true" /> Anggota rumah
      </Link>
    </FrostCard>
  );
}

/** Beranda live: rumah tangga dari `GET /me`, undangan tertunda, keluar. Tanpa data demo. */
export default function LiveHome() {
  const me = useLive(["me"], getMe);
  const invitations = useLive(["invitations"], listInvitations);
  const { signOut } = useLiveSession();
  const online = useOnline();
  const offId = useId();
  const [leaving, setLeaving] = useState(false);
  const [leaveError, setLeaveError] = useState("");
  const households = (me.data && me.data.households) || [];
  const pending = (invitations.data && invitations.data.items) || [];
  const name = me.data && me.data.profile && me.data.profile.name;

  // Keluar butuh server untuk mencabut perangkat: luring dinonaktifkan; gagal -> tetap masuk + pesan.
  const leave = async () => {
    if (leaving || !online) return;
    setLeaving(true);
    setLeaveError("");
    const error = await signOut();
    if (error) {
      setLeaveError(error);
      setLeaving(false);
    }
  };

  return (
    <LivePage id="live-home" title="Rumah saya">
      {!me.data && <LoadState query={me} />}
      {me.data && (
        <>
          {name && <p className="m-0 text-[15px] font-semibold">{`Halo, ${name}`}</p>}
          {households.length ? (
            <ul className="m-0 list-none space-y-3 p-0">
              {households.map((h) => (
                <li key={h.id}><HouseholdCard household={h} /></li>
              ))}
            </ul>
          ) : (
            <FrostCard>
              <EmptyState
                icon={Home}
                title="Belum ada rumah"
                body="Terima undangan dari pemilik rumah, atau minta pengelola kawasan mengundang nomor Anda."
              />
            </FrostCard>
          )}
        </>
      )}
      {pending.length > 0 && (
        <FrostCard className="flex items-center gap-3">
          <span className="rdg-row-icon"><MailOpen size={20} aria-hidden="true" /></span>
          <p className="m-0 min-w-0 flex-1 text-[15px] font-semibold">{`${pending.length} undangan menunggu`}</p>
          <Link to="/app/undangan" className="rdg-btn-primary !min-h-[44px] !px-4">Lihat undangan</Link>
        </FrostCard>
      )}
      <Msg error={leaveError} />
      <button
        type="button"
        className="rdg-btn-ghost w-full"
        disabled={leaving || !online}
        aria-describedby={online ? undefined : offId}
        onClick={leave}
      >
        <LogOut size={17} aria-hidden="true" /> Keluar
      </button>
      <OfflineNote id={offId} online={online} />
    </LivePage>
  );
}
