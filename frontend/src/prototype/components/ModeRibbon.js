import React from "react";

const LOOK = {
  demo: { label: "Mode demo", background: "#FFF1C7", color: "var(--rdg-ink900)" },
  live: { label: "Data asli", background: "var(--rdg-forest)", color: "#FFFFFF" },
};

/** Pita di atas layar saat demo diizinkan (§8.2): menandai pilihan tab ini, data contoh atau data asli. */
export default function ModeRibbon({ mode }) {
  const look = LOOK[mode];
  if (!look) return null;
  return (
    <div
      data-testid="mode-ribbon"
      data-mode={mode}
      className="py-1 text-center text-[12px] font-bold tracking-[0.02em]"
      style={{ background: look.background, color: look.color }}
    >
      {look.label}
    </div>
  );
}
