import React from "react";
import { render, screen, fireEvent, act, waitFor } from "@testing-library/react";
import MicButton from "../MicButton";
import ReadAloudButton from "../ReadAloudButton";
import { stripMarkdown, pickIndonesianVoice } from "../speech";
import { installMediaMocks, installSpeechMocks } from "../testMocks";

let media;
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

describe("MicButton", () => {
  beforeEach(() => { media = installMediaMocks(); });
  afterEach(() => { media(); jest.useRealTimers(); });

  const setup = (props = {}) => {
    const p = {
      available: true, maxSeconds: 60,
      transcribe: jest.fn().mockResolvedValue({ text: "halo" }),
      onText: jest.fn(), onError: jest.fn(), ...props,
    };
    const utils = render(<MicButton {...p} />);
    return { ...utils, p };
  };

  test("tidak dirender bila browser tidak mendukung", () => {
    delete window.MediaRecorder;
    const { container } = setup();
    expect(container.innerHTML).toBe("");
  });

  test("nonaktif dengan title bila tidak tersedia + hint", () => {
    setup({ available: false, unavailableHint: "Suara belum aktif" });
    const b = screen.getByLabelText("Rekam suara");
    expect(b.disabled).toBe(true);
    expect(b.getAttribute("title")).toBe("Suara belum aktif");
  });

  test("tidak dirender bila tidak tersedia tanpa hint", () => {
    const { container } = setup({ available: false });
    expect(container.innerHTML).toBe("");
  });

  test("rekam → Selesai → transcribe(Blob, durasi) → onText", async () => {
    const { p } = setup();
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    expect(screen.getByText(/● 0:00 \/ 1:00/)).toBeTruthy();
    fireEvent.click(screen.getByText("Selesai"));
    await waitFor(() => expect(p.onText).toHaveBeenCalledWith("halo"));
    const [blob, ms] = p.transcribe.mock.calls[0];
    expect(blob).toBeInstanceOf(Blob);
    expect(typeof ms).toBe("number");
    expect(media.recorders[0].mimeType).toBe("audio/webm;codecs=opus");
  });

  test("perekam meminta bitrate 32 kbps (dengan dan tanpa mimeType)", async () => {
    setup();
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    expect(media.recorders[0].opts).toEqual({ mimeType: "audio/webm;codecs=opus", audioBitsPerSecond: 32000 });
    fireEvent.click(screen.getByText("Batal"));
    await flush();
    media.supportedTypes = [];
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    expect(media.recorders[1].opts).toEqual({ audioBitsPerSecond: 32000 });
  });

  test("status memproses tampil selama transcribe", async () => {
    let resolve;
    const { p } = setup({ transcribe: jest.fn(() => new Promise((r) => { resolve = r; })) });
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    fireEvent.click(screen.getByText("Selesai"));
    expect((await screen.findByRole("status")).textContent).toBe("Mengubah suara jadi teks…");
    await act(async () => { resolve({ text: "  hai " }); });
    await waitFor(() => expect(p.onText).toHaveBeenCalledWith("hai"));
  });

  test("Batal: tanpa transcribe, track berhenti", async () => {
    const { p } = setup();
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    fireEvent.click(screen.getByText("Batal"));
    await flush();
    expect(p.transcribe).not.toHaveBeenCalled();
    expect(media.tracks[0].stop).toHaveBeenCalled();
    expect(screen.getByLabelText("Rekam suara")).toBeTruthy();
  });

  test("berhenti otomatis di maxSeconds", async () => {
    jest.useFakeTimers();
    const { p } = setup({ maxSeconds: 5 });
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    await act(async () => { jest.advanceTimersByTime(5100); });
    await flush();
    expect(p.transcribe).toHaveBeenCalledTimes(1);
  });

  test("unmount saat merekam: track berhenti, tanpa transcribe", async () => {
    const { p, unmount } = setup();
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    unmount();
    expect(media.tracks[0].stop).toHaveBeenCalled();
    await flush();
    expect(p.transcribe).not.toHaveBeenCalled();
  });

  test("unmount saat izin masih menunggu: track dimatikan begitu tiba", async () => {
    media.holdNext = true;
    const { unmount } = setup();
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    unmount();
    await act(async () => { media.pending(); });
    expect(media.tracks[0].stop).toHaveBeenCalled();
    expect(media.recorders).toHaveLength(0);
  });

  test("dua klik cepat: getUserMedia sekali", async () => {
    media.holdNext = true;
    setup();
    const b = screen.getByLabelText("Rekam suara");
    fireEvent.click(b);
    fireEvent.click(b);
    await act(async () => { media.pending(); });
    expect(media.getUserMedia).toHaveBeenCalledTimes(1);
    expect(media.recorders).toHaveLength(1);
  });

  test("konstruktor MediaRecorder gagal: track dimatikan, pesan galat, kembali idle", async () => {
    media.failNextConstruct();
    const { p } = setup();
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await waitFor(() => expect(p.onError).toHaveBeenCalledWith("Mikrofon tidak bisa dipakai di perangkat ini."));
    expect(media.tracks.length).toBeGreaterThan(0);
    media.tracks.forEach((t) => expect(t.stop).toHaveBeenCalled());
    expect(screen.getByLabelText("Rekam suara")).toBeTruthy();
  });

  test("izin ditolak → pesan izin", async () => {
    media.denyNext();
    const { p } = setup();
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await waitFor(() => expect(p.onError).toHaveBeenCalledWith(
      "Izin mikrofon ditolak. Aktifkan mikrofon untuk situs ini di pengaturan browser."));
    expect(screen.getByLabelText("Rekam suara")).toBeTruthy();
  });

  test("galat transcribe → detail server, onText tidak dipanggil", async () => {
    const msg = "Suara tidak terdengar. Coba bicara lebih dekat ke mikrofon.";
    const { p } = setup({ transcribe: jest.fn().mockRejectedValue({ response: { data: { detail: msg } } }) });
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    fireEvent.click(screen.getByText("Selesai"));
    await waitFor(() => expect(p.onError).toHaveBeenCalledWith(msg));
    expect(p.onText).not.toHaveBeenCalled();
  });

  test("teks kosong tidak memanggil onText", async () => {
    const { p } = setup({ transcribe: jest.fn().mockResolvedValue({ text: "  " }) });
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    fireEvent.click(screen.getByText("Selesai"));
    await waitFor(() => expect(p.transcribe).toHaveBeenCalled());
    await flush();
    expect(p.onText).not.toHaveBeenCalled();
  });

  test("tanpa response → tidak bisa terhubung", async () => {
    const { p } = setup({ transcribe: jest.fn().mockRejectedValue(new Error("net")) });
    fireEvent.click(screen.getByLabelText("Rekam suara"));
    await flush();
    fireEvent.click(screen.getByText("Selesai"));
    await waitFor(() => expect(p.onError).toHaveBeenCalledWith("Tidak bisa terhubung ke server."));
  });
});

describe("speech", () => {
  test("stripMarkdown", () => {
    const out = stripMarkdown("**Halo** [tautan](http://x) `kode`\n- satu\n| a | b |");
    for (const bad of ["*", "[", "](", "`", "|"]) expect(out).not.toContain(bad);
    for (const ok of ["Halo", "tautan", "kode", "satu"]) expect(out).toContain(ok);
  });
  test("pickIndonesianVoice", () => {
    expect(pickIndonesianVoice([{ lang: "en-US" }, { lang: "id-ID" }]).lang).toBe("id-ID");
    expect(pickIndonesianVoice([{ lang: "ID_id" }]).lang).toBe("ID_id");
    expect(pickIndonesianVoice([{ lang: "en-US" }])).toBeNull();
  });
});

describe("ReadAloudButton", () => {
  let sp;
  afterEach(() => { sp?.(); sp = null; });

  test("tersembunyi tanpa suara Indonesia", () => {
    sp = installSpeechMocks([{ lang: "en-US" }]);
    const { container } = render(<ReadAloudButton text="Halo" />);
    expect(container.innerHTML).toBe("");
  });

  test("muncul saat voiceschanged membawa suara Indonesia", () => {
    sp = installSpeechMocks([]);
    render(<ReadAloudButton text="Halo" />);
    expect(screen.queryByText("Bacakan")).toBeNull();
    act(() => sp.setVoices([{ lang: "id-ID" }]));
    expect(screen.getByText("Bacakan")).toBeTruthy();
  });

  test("tersembunyi bila teks kosong", () => {
    sp = installSpeechMocks([{ lang: "id-ID" }]);
    const { container } = render(<ReadAloudButton text="" />);
    expect(container.innerHTML).toBe("");
  });

  test("klik → speak lang id-ID, label Berhenti, klik lagi → cancel", () => {
    sp = installSpeechMocks([{ lang: "id-ID" }]);
    render(<ReadAloudButton text="**Halo** dunia" />);
    fireEvent.click(screen.getByText("Bacakan"));
    expect(sp.synth.speak).toHaveBeenCalledTimes(1);
    const u = sp.spoken[0];
    expect(u.lang).toBe("id-ID");
    expect(u.text).toBe("Halo dunia");
    expect(screen.getByText("Berhenti")).toBeTruthy();
    sp.synth.cancel.mockClear();
    fireEvent.click(screen.getByText("Berhenti"));
    expect(sp.synth.cancel).toHaveBeenCalled();
    expect(screen.getByText("Bacakan")).toBeTruthy();
  });

  test("selesai bicara → label kembali; event tts-start dari tombol lain menghentikan", () => {
    sp = installSpeechMocks([{ lang: "id-ID" }]);
    render(<ReadAloudButton text="Halo" />);
    fireEvent.click(screen.getByText("Bacakan"));
    act(() => { sp.spoken[0].onend(); });
    expect(screen.getByText("Bacakan")).toBeTruthy();
    fireEvent.click(screen.getByText("Bacakan"));
    expect(screen.getByText("Berhenti")).toBeTruthy();
    act(() => { window.dispatchEvent(new Event("estora-tts-start")); });
    expect(screen.getByText("Bacakan")).toBeTruthy();
  });

  test("unmount saat bicara memanggil cancel", () => {
    sp = installSpeechMocks([{ lang: "id-ID" }]);
    const { unmount } = render(<ReadAloudButton text="Halo" />);
    fireEvent.click(screen.getByText("Bacakan"));
    sp.synth.cancel.mockClear();
    unmount();
    expect(sp.synth.cancel).toHaveBeenCalled();
  });
});
