// Pemalsu API browser untuk uji suara. Sengaja di luar __tests__ (CRA menjalankan
// setiap berkas di sana sebagai suite). Dipakai uji komponen suara.

export function installMediaMocks() {
  const orig = {
    MediaRecorder: window.MediaRecorder,
    mediaDevices: navigator.mediaDevices,
  };
  const uninstall = () => {
    if (orig.MediaRecorder === undefined) delete window.MediaRecorder;
    else window.MediaRecorder = orig.MediaRecorder;
    Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: orig.mediaDevices });
  };
  const h = uninstall; // handel hidup: tes membaca/menulis properti langsung
  Object.assign(h, { recorders: [], tracks: [], streams: [], pending: null });

  class FakeMediaRecorder {
    constructor(stream, opts = {}) {
      if (h.constructError) { const e = h.constructError; h.constructError = null; throw e; }
      this.stream = stream;
      this.opts = opts;
      this.mimeType = opts.mimeType || "";
      this.state = "inactive";
      this.ondataavailable = null;
      this.onstop = null;
      h.recorders.push(this);
    }
    start() { this.state = "recording"; }
    stop() {
      if (this.state === "inactive") return;
      this.state = "inactive";
      this.ondataavailable?.({ data: new Blob(["audio"], { type: this.mimeType || "audio/webm" }) });
      this.onstop?.();
    }
    static isTypeSupported(t) { return h.supportedTypes.includes(t); }
  }
  h.supportedTypes = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"];
  h.rejectNext = null;
  h.holdNext = false;
  h.getUserMedia = jest.fn(() => {
    if (h.rejectNext) {
      const e = h.rejectNext; h.rejectNext = null;
      return Promise.reject(e);
    }
    const track = { stop: jest.fn() };
    const stream = { getTracks: () => [track] };
    h.tracks.push(track); h.streams.push(stream);
    if (h.holdNext) {
      h.holdNext = false;
      return new Promise((resolve) => { h.pending = () => resolve(stream); });
    }
    return Promise.resolve(stream);
  });
  h.failNextConstruct = () => {
    const e = new Error("unsupported"); e.name = "NotSupportedError"; h.constructError = e;
  };
  h.denyNext = () => {
    const e = new Error("denied"); e.name = "NotAllowedError"; h.rejectNext = e;
  };

  window.MediaRecorder = FakeMediaRecorder;
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true, value: { getUserMedia: h.getUserMedia },
  });

  return h;
}

export function installSpeechMocks(voices = []) {
  const orig = {
    speechSynthesis: window.speechSynthesis,
    Utterance: window.SpeechSynthesisUtterance,
  };
  const listeners = {};
  const h = { voices, spoken: [] };
  class FakeUtterance {
    constructor(text) { this.text = text; this.lang = ""; this.voice = null; this.onend = null; this.onerror = null; }
  }
  const synth = {
    getVoices: jest.fn(() => h.voices),
    speak: jest.fn((u) => { h.spoken.push(u); }),
    cancel: jest.fn(),
    addEventListener: jest.fn((n, fn) => { (listeners[n] = listeners[n] || new Set()).add(fn); }),
    removeEventListener: jest.fn((n, fn) => { listeners[n]?.delete(fn); }),
  };
  h.synth = synth;
  h.setVoices = (v) => { h.voices = v; (listeners.voiceschanged || []).forEach((fn) => fn()); };
  Object.defineProperty(window, "speechSynthesis", { configurable: true, writable: true, value: synth });
  window.SpeechSynthesisUtterance = FakeUtterance;
  const uninstall = () => {
    if (orig.speechSynthesis === undefined) delete window.speechSynthesis;
    else window.speechSynthesis = orig.speechSynthesis;
    if (orig.Utterance === undefined) delete window.SpeechSynthesisUtterance;
    else window.SpeechSynthesisUtterance = orig.Utterance;
  };
  return Object.assign(uninstall, h);
}
