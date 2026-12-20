import "@testing-library/jest-dom";
import React from "react";
import { render, screen, fireEvent, act, waitFor } from "@testing-library/react";
import AiComposer from "../AiComposer";
import * as api from "../aiApi";
import { installMediaMocks } from "../voice/testMocks";

jest.mock("../aiApi", () => ({
  uploadAttachment: jest.fn(),
  friendlyError: () => "galat",
  transcribeVoice: jest.fn(),
}));

let media;
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
beforeEach(() => { media = installMediaMocks(); });
afterEach(() => { media(); jest.clearAllMocks(); });

const props = (extra = {}) => ({
  onSend: jest.fn(), onStop: jest.fn(), role: "copilot", onRole: jest.fn(), onWeb: jest.fn(), ...extra,
});

test("suara tidak tersedia: tombol mikrofon nonaktif dengan hint", () => {
  render(<AiComposer {...props({ voice: { available: false } })} />);
  const b = screen.getByLabelText("Rekam suara");
  expect(b).toBeDisabled();
  expect(b.getAttribute("title")).toBe("Aktif setelah fitur suara dan kuncinya dipasang di Pengaturan AI");
});

test("suara tersedia: teks transkrip ditambahkan ke kotak ketik dan tidak terkirim", async () => {
  api.transcribeVoice.mockResolvedValue("halo");
  const p = props({ voice: { available: true, max_seconds: 60 } });
  render(<AiComposer {...p} />);
  const ta = screen.getByLabelText("Pesan untuk Estora AI");
  fireEvent.change(ta, { target: { value: "Tanya stok" } });
  fireEvent.click(screen.getByLabelText("Rekam suara"));
  await flush();
  fireEvent.click(screen.getByText("Selesai"));
  await waitFor(() => expect(ta.value).toBe("Tanya stok halo"));
  expect(api.transcribeVoice).toHaveBeenCalledTimes(1);
  expect(p.onSend).not.toHaveBeenCalled();
});

test("kotak kosong: transkrip menjadi isi kotak", async () => {
  api.transcribeVoice.mockResolvedValue("halo");
  render(<AiComposer {...props({ voice: { available: true } })} />);
  fireEvent.click(screen.getByLabelText("Rekam suara"));
  await flush();
  fireEvent.click(screen.getByText("Selesai"));
  await waitFor(() => expect(screen.getByLabelText("Pesan untuk Estora AI").value).toBe("halo"));
});

test("galat transkripsi tampil di baris galat composer", async () => {
  api.transcribeVoice.mockRejectedValue({ response: { data: { detail: "Suara tidak terdengar" } } });
  render(<AiComposer {...props({ voice: { available: true } })} />);
  fireEvent.click(screen.getByLabelText("Rekam suara"));
  await flush();
  fireEvent.click(screen.getByText("Selesai"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Suara tidak terdengar");
});
