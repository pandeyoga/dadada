import "@testing-library/jest-dom";
import React from "react";
import { render, screen } from "@testing-library/react";
import AutonomyTable from "../settings/AutonomyTable";
import ApiKeyCard from "../settings/ApiKeyCard";
import CopilotCard from "../settings/CopilotCard";
import VoiceCard from "../settings/VoiceCard";
import PrivacyCard from "../settings/PrivacyCard";
import { saveSettings, saveSttKey, testStt } from "../aiApi";
import { fireEvent, waitFor } from "@testing-library/react";

jest.mock("../aiApi", () => ({
  setCategoryMode: jest.fn(), saveApiKey: jest.fn(), testConnection: jest.fn(), saveSettings: jest.fn(), saveSttKey: jest.fn(), testStt: jest.fn(),
  friendlyError: () => "galat",
}));

test("Otomatis nonaktif dan alasan tampil bila can_enable_auto false", () => {
  const cats = [{
    key: "kpr", label: "Simulasi KPR", accuracy: 0.931, samples: 40, mode: "draft",
    canAuto: false, reason: "sampel kurang (40 dari 50)", locked: false,
  }];
  render(<AutonomyTable categories={cats} threshold={0.95} onThreshold={() => {}} />);
  const row = screen.getByTestId("cat-kpr");
  expect(row.querySelector('input[value="auto"]')).toBeDisabled();
  expect(row.querySelector('input[value="draft"]')).not.toBeDisabled();
  expect(screen.getByTestId("reason-kpr")).toHaveTextContent("sampel kurang (40 dari 50)");
});

test("kunci API tidak pernah tampil utuh", () => {
  const { container } = render(<ApiKeyCard settings={{ has_key: true, key_last4: "9XyZ", key: "sk-ant-RAHASIA-9XyZ", effective_mode: "live" }} />);
  expect(container.textContent).toContain("9XyZ");
  expect(container.textContent).not.toContain("sk-ant-RAHASIA");
  expect(container.innerHTML).not.toContain("sk-ant-RAHASIA");
});

test("kartu Copilot menyimpan effort dan batas langkah, menolak di luar 2-12", async () => {
  saveSettings.mockResolvedValue({});
  render(<CopilotCard settings={{ effort_copilot: "medium", copilot_max_tool_rounds: 6 }} />);
  fireEvent.change(screen.getByLabelText(/Effort Copilot/), { target: { value: "high" } });
  fireEvent.change(screen.getByLabelText(/Batas langkah alat Copilot/), { target: { value: "13" } });
  fireEvent.click(screen.getByText("Simpan pengaturan Copilot"));
  expect(await screen.findByRole("alert")).toHaveTextContent("2 sampai 12");
  expect(saveSettings).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText(/Batas langkah alat Copilot/), { target: { value: "9" } });
  fireEvent.click(screen.getByText("Simpan pengaturan Copilot"));
  await waitFor(() => expect(saveSettings).toHaveBeenCalledWith({ effort_copilot: "high", copilot_max_tool_rounds: 9 }));
});

const VOICE = { live: false, provider: "openai", has_key: true, key_provider: "openai", key_last4: "4321", last_error: null };
const vs = (o = {}) => ({ voice_enabled: true, stt_provider: "openai", stt_model: "gpt-transcribe", voice_daily_limit: 30,
  voice_wa_daily_limit: 10, voice_max_seconds: 60, voice_wa_max_seconds: 300, voice: VOICE, ...o });

describe("VoiceCard", () => {
  beforeEach(() => jest.clearAllMocks());

  test("ganti penyedia ke Groq mengisi model bawaan dan menyimpan semua kunci", async () => {
    saveSettings.mockResolvedValue({});
    const onSaved = jest.fn();
    render(<VoiceCard settings={vs()} onSaved={onSaved} />);
    fireEvent.change(screen.getByLabelText("Penyedia suara"), { target: { value: "groq" } });
    expect(screen.getByLabelText("Model suara")).toHaveValue("whisper-large-v3-turbo");
    fireEvent.change(screen.getByLabelText("Penyedia suara"), { target: { value: "openai" } });
    expect(screen.getByLabelText("Model suara")).toHaveValue("gpt-transcribe");
    fireEvent.change(screen.getByLabelText("Penyedia suara"), { target: { value: "groq" } });
    fireEvent.click(screen.getByText("Simpan"));
    await waitFor(() => expect(saveSettings).toHaveBeenCalledWith({
      voice_enabled: true, stt_provider: "groq", stt_model: "whisper-large-v3-turbo", voice_daily_limit: 30,
      voice_wa_daily_limit: 10, voice_max_seconds: 60, voice_wa_max_seconds: 300 }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });

  test("Simpan kunci memanggil saveSttKey dengan penyedia terpilih; isian password dan kosong", async () => {
    saveSttKey.mockResolvedValue({});
    render(<VoiceCard settings={vs({ stt_provider: "groq" })} />);
    const input = screen.getByLabelText(/kunci API suara/);
    expect(input).toHaveAttribute("type", "password");
    expect(input).toHaveValue("");
    expect(screen.getByTestId("stt-key-status")).toHaveTextContent("•••• 4321 (OpenAI)");
    fireEvent.change(input, { target: { value: "sk-x" } });
    fireEvent.click(screen.getByText("Simpan kunci"));
    await waitFor(() => expect(saveSttKey).toHaveBeenCalledWith("sk-x", "groq"));
    await waitFor(() => expect(input).toHaveValue(""));
  });

  test("pilih Groq lalu Simpan kunci: setelah muat ulang, Groq tetap terpilih tanpa peringatan", async () => {
    saveSttKey.mockResolvedValue({});
    const after = vs({ stt_provider: "groq", stt_model: "whisper-large-v3-turbo",
      voice: { ...VOICE, live: true, provider: "groq", key_provider: "groq", key_last4: "9999" } });
    function Host() {
      const [settings, setSettings] = React.useState(vs());
      return <VoiceCard settings={settings} onSaved={() => setSettings(after)} />;
    }
    render(<Host />);
    fireEvent.change(screen.getByLabelText("Penyedia suara"), { target: { value: "groq" } });
    fireEvent.change(screen.getByLabelText(/kunci API suara/), { target: { value: "gsk-x" } });
    fireEvent.click(screen.getByText("Simpan kunci"));
    await waitFor(() => expect(screen.getByTestId("stt-key-status")).toHaveTextContent("•••• 9999 (Groq)"));
    expect(saveSttKey).toHaveBeenCalledWith("gsk-x", "groq");
    expect(screen.getByLabelText("Penyedia suara")).toHaveValue("groq");
    expect(screen.getByLabelText("Model suara")).toHaveValue("whisper-large-v3-turbo");
    expect(screen.queryByText(/Kunci tersimpan untuk/)).toBeNull();
  });

  test("peringatan bila penyedia kunci berbeda dari penyedia terpilih", () => {
    render(<VoiceCard settings={vs({ stt_provider: "groq" })} />);
    expect(screen.getByText("Kunci tersimpan untuk OpenAI; simpan kunci Groq untuk mengaktifkan.")).toBeInTheDocument();
  });

  test("tidak ada peringatan bila penyedia sama", () => {
    render(<VoiceCard settings={vs()} />);
    expect(screen.queryByText(/Kunci tersimpan untuk/)).toBeNull();
  });

  test("Uji menampilkan pesan dari server", async () => {
    testStt.mockResolvedValue({ ok: true, message: "Koneksi suara berhasil." });
    render(<VoiceCard settings={vs()} />);
    fireEvent.click(screen.getByText("Uji"));
    expect(await screen.findByText("Koneksi suara berhasil.")).toBeInTheDocument();
  });

  test("galat terakhir tampil dengan waktu WIB, dan catatan privasi ada", () => {
    render(<VoiceCard settings={vs({ voice: { ...VOICE, last_error: "Kunci ditolak", last_error_at: "2026-12-20T03:00:00+00:00" } })} />);
    expect(screen.getByTestId("stt-last-error")).toHaveTextContent(/Kunci ditolak/);
    expect(screen.getByTestId("stt-last-error")).toHaveTextContent(/WIB/);
    expect(screen.getByText(/pesan suara diubah menjadi teks oleh penyedia layanan suara/)).toBeInTheDocument();
  });
});

test("PrivacyCard menampilkan penyedia layanan suara", () => {
  const { rerender } = render(<PrivacyCard settings={{ voice: { provider: "groq", live: true } }} />);
  expect(screen.getByText("Penyedia layanan suara: Groq (aktif)")).toBeInTheDocument();
  rerender(<PrivacyCard settings={{ voice: { provider: "openai", live: false } }} />);
  expect(screen.getByText("Penyedia layanan suara: OpenAI (nonaktif)")).toBeInTheDocument();
});
