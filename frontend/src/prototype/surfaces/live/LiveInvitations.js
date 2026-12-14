import React, { useId, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { MailOpen, ShieldCheck } from "lucide-react";
import { FrostCard } from "../../components/GlassCard";
import StatusChip from "../../components/StatusChip";
import EmptyState from "../../components/EmptyState";
import { Msg } from "../resident/security/ui";
import { jam, tanggal } from "../../lib/format";
import { CONSENT_TEXT_VERSION, acceptInvitation, listInvitations } from "../../services/live/household";
import { messageFor } from "../../services/live/errors";
import { useActionKey, useLive, useOnline } from "../../lib/useLive";
import { roleLabel } from "./memberRoles";
import { LivePage, LoadState, OfflineNote } from "./ui";

/** Teks persetujuan PDP yang diterima dengan menekan "Terima"; versinya dikirim sebagai `consent.text_version`. */
function Consent() {
  return (
    <FrostCard>
      <h2 className="m-0 flex items-center gap-2 text-[15px] font-extrabold">
        <ShieldCheck size={18} aria-hidden="true" /> Persetujuan data pribadi
      </h2>
      <p className="mt-2 mb-0 text-[13.5px] leading-relaxed">
        Dengan menekan "Terima", Anda setuju nama, nomor HP, dan peran Anda di rumah ini diproses oleh pengelola
        kawasan untuk layanan aplikasi penghuni (tagihan, keamanan, dan pemberitahuan), sesuai Undang-Undang
        Pelindungan Data Pribadi. Data Anda terlihat oleh anggota rumah ini dan pengelola kawasan. Anda bisa meminta
        akses, perbaikan, atau penghapusan data lewat pengelola kawasan.
      </p>
      <p className="mt-2 mb-0 text-[12.5px] text-[color:var(--rdg-muted)]">{`Versi persetujuan: ${CONSENT_TEXT_VERSION}`}</p>
    </FrostCard>
  );
}

/** Undangan untuk nomor login ini (`GET /me/invitations`); "Terima" -> beranda (R11, N-24). */
export default function LiveInvitations() {
  const invitations = useLive(["invitations"], listInvitations);
  const online = useOnline();
  const offId = useId();
  const action = useActionKey();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState("");
  const items = (invitations.data && invitations.data.items) || [];

  const accept = async (item) => {
    if (busy || !online) return;
    const key = action.keyFor({ iid: item.id });
    setBusy(item.id);
    setError("");
    try {
      await acceptInvitation(item.id, key);
      action.settle();
      qc.invalidateQueries({ queryKey: ["me"] });
      qc.invalidateQueries({ queryKey: ["invitations"] });
      navigate("/app/warga", { replace: true });
    } catch (err) {
      action.settle(err);
      setBusy(null);
      setError(messageFor(err));
    }
  };

  return (
    <LivePage id="live-invitations" title="Undangan" back="/app/warga">
      {!invitations.data && <LoadState query={invitations} />}
      {invitations.data && !items.length && (
        <FrostCard>
          <EmptyState icon={MailOpen} title="Belum ada undangan" body="Minta pemilik rumah mengundang nomor Anda, atau hubungi pengelola kawasan.">
            <Link to="/app/warga" className="rdg-btn-ghost">Ke beranda</Link>
          </EmptyState>
        </FrostCard>
      )}
      {items.length > 0 && (
        <>
          <Consent />
          <Msg error={error} />
          <OfflineNote id={offId} online={online} />
          <ul className="m-0 list-none space-y-3 p-0">
            {items.map((it) => (
              <li key={it.id}>
                <FrostCard>
                  <p className="m-0 text-[20px] font-extrabold leading-tight">{it.unit_code}</p>
                  <p className="m-0 text-[13.5px] text-[color:var(--rdg-muted)]">{it.estate_name}</p>
                  <div className="mt-2"><StatusChip tone="info" icon={null}>{roleLabel(it.role)}</StatusChip></div>
                  <p className="mt-2 mb-0 text-[13px] text-[color:var(--rdg-muted)]">
                    {`Berlaku sampai ${tanggal(it.expires_at)}, ${jam(it.expires_at)} WIB`}
                  </p>
                  <button
                    type="button"
                    className="rdg-btn-primary mt-3 w-full"
                    aria-label={`Terima undangan rumah ${it.unit_code}`}
                    disabled={Boolean(busy) || !online}
                    aria-describedby={online ? undefined : offId}
                    onClick={() => accept(it)}
                  >
                    Terima
                  </button>
                </FrostCard>
              </li>
            ))}
          </ul>
        </>
      )}
    </LivePage>
  );
}
