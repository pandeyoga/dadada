import React from "react";
import { KeyRound, Wand2 } from "lucide-react";
import MobileShell from "../components/MobileShell";
import Hero from "../components/Hero";
import BrandMark from "../components/BrandMark";
import { FrostCard } from "../components/GlassCard";
import { chooseMode } from "../services/mode";

/** Host demo dengan demo diizinkan: pilih "Masuk" (data asli) atau "Demo" (data contoh). Berlaku per tab. */
export default function ModeChooser() {
  return (
    <MobileShell>
      <div data-testid="mode-chooser" className="min-h-screen">
        <Hero height={200}>
          <BrandMark variant="dark" />
          <h1 className="mt-8 mb-1 text-[26px] font-extrabold leading-tight tracking-[-0.02em]">Selamat datang</h1>
          <p className="m-0 text-[14px] text-white/90">Pilih cara membuka aplikasi. Pilihan berlaku di tab ini.</p>
        </Hero>
        <div className="px-5 pb-10 pt-5">
          <FrostCard className="space-y-2 p-5">
            <button type="button" className="rdg-btn-primary w-full" aria-describedby="mode-live-note" onClick={() => chooseMode("live")}>
              <KeyRound size={18} aria-hidden="true" /> Masuk
            </button>
            <p id="mode-live-note" className="m-0 pb-2 text-[13px]" style={{ color: "var(--rdg-muted)" }}>
              Data asli rumah Anda. Masuk dengan nomor WhatsApp.
            </p>
            <button type="button" className="rdg-btn-ghost w-full" aria-describedby="mode-demo-note" onClick={() => chooseMode("demo")}>
              <Wand2 size={18} aria-hidden="true" /> Demo
            </button>
            <p id="mode-demo-note" className="m-0 text-[13px]" style={{ color: "var(--rdg-muted)" }}>
              Data contoh untuk presentasi. Tidak menyentuh data asli.
            </p>
          </FrostCard>
        </div>
      </div>
    </MobileShell>
  );
}
