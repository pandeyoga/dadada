import React, { useRef, useState } from "react";
import { KeyRound } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import api from "@/services/apiClient";
import { useAuth } from "@/context/AuthContext";
import { CUSTPROFILE } from "@/constants/testIds";

// Kode masuk portal sekali-pakai dari staf. Kode hanya hidup di state dialog ini: ditutup = hilang.
export default function PortalLoginCodeButton({ customerId }) {
  const { can } = useAuth();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const inflight = useRef(false);

  if (!can("portal_access", "create")) return null;

  const create = async () => {
    if (inflight.current) return;
    inflight.current = true;
    setBusy(true);
    try {
      const res = await api.post(`/customers/${customerId}/portal-login-code`);
      setResult(res.data.data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Gagal membuat kode masuk.");
    } finally {
      inflight.current = false;
      setBusy(false);
    }
  };

  return (
    <>
      <Button data-testid={CUSTPROFILE.portalCodeBtn} size="sm" variant="outline" onClick={create} disabled={busy}>
        <KeyRound className="mr-1.5 h-4 w-4" /> Kode masuk portal
      </Button>
      <Dialog open={!!result} onOpenChange={(o) => { if (!o) setResult(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Kode masuk portal</DialogTitle>
            <DialogDescription>
              Berlaku 10 menit, sekali pakai. Kirim ke pembeli lewat WA atau telepon Anda sendiri.
              Pembeli memasukkan {result?.login_with} lalu kode ini di layar masuk portal. Kode tidak ditampilkan lagi.
            </DialogDescription>
          </DialogHeader>
          <p data-testid={CUSTPROFILE.portalCodeValue}
            className="py-4 text-center text-3xl font-semibold tabular-nums tracking-widest">
            {result?.code}
          </p>
        </DialogContent>
      </Dialog>
    </>
  );
}
