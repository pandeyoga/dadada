import React from "react";
import { render, screen } from "@testing-library/react";
import AiMessage, { formatCostIdr } from "../AiMessage";
import { applyEvent } from "../aiStream";

const base = { role: "assistant", id: "m1", text: "Halo", steps: [], actions: [], artifacts: [] };

test("format rupiah dengan pemisah ribuan Indonesia", () => {
  expect(formatCostIdr(2900)).toBe("≈ Rp2.900");
  expect(formatCostIdr(1234567)).toBe("≈ Rp1.234.567");
  expect(formatCostIdr(0)).toBe("≈ Rp0");
});

test("biaya tampil hanya bila pesan membawa ringkasan biaya", () => {
  const { rerender } = render(<AiMessage message={{ ...base, usage_summary: { cost_idr: 2900 } }} />);
  expect(screen.getByTestId("ai-turn-cost").textContent).toBe("≈ Rp2.900");
  rerender(<AiMessage message={base} />);
  expect(screen.queryByTestId("ai-turn-cost")).toBeNull();
});

test("event done membawa ringkasan ke pesan; tanpa usage tidak ada biaya", () => {
  expect(applyEvent(base, { type: "done", message_id: "m2", usage: { cost_idr: 500, calls: 1 } }).usage_summary.cost_idr).toBe(500);
  expect(applyEvent(base, { type: "done", message_id: "m2" }).usage_summary).toBeUndefined();
});

describe("Bacakan", () => {
  const { installSpeechMocks } = require("../voice/testMocks");
  let restore;
  beforeEach(() => { restore = installSpeechMocks([{ lang: "id-ID", name: "Indo" }]); });
  afterEach(() => restore());

  test("jawaban asisten selesai punya tombol Bacakan", () => {
    render(<AiMessage message={base} />);
    expect(screen.getByText("Bacakan")).toBeTruthy();
  });
  test("jawaban streaming tidak punya tombol Bacakan", () => {
    render(<AiMessage message={{ ...base, streaming: true }} />);
    expect(screen.queryByText("Bacakan")).toBeNull();
  });
});
