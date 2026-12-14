import React from "react";
import MobileShell from "../../components/MobileShell";
import Screen from "../../components/Screen";
import Hero from "../../components/Hero";
import BrandMark from "../../components/BrandMark";
import { FrostCard } from "../../components/GlassCard";

/** `app-config.estate_enabled = false` (§8.2): semua rute warga live berhenti di sini, tanpa memanggil server. */
export default function LiveUnavailable() {
  return (
    <MobileShell>
      <Screen id="live-unavailable">
        <Hero height={220}>
          <BrandMark variant="dark" />
          <h1 className="mt-8 mb-1 text-[24px] font-extrabold leading-tight tracking-[-0.02em]">
            Aplikasi penghuni belum aktif di kawasan ini
          </h1>
        </Hero>
        <div className="px-5 pb-10 pt-5">
          <FrostCard className="p-5">
            <p className="m-0 text-[14px]">
              Pengelola kawasan belum menyalakan aplikasi penghuni. Hubungi pengelola untuk informasi lebih lanjut.
            </p>
          </FrostCard>
        </div>
      </Screen>
    </MobileShell>
  );
}
