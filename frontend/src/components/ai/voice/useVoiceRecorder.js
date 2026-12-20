import { useCallback, useEffect, useRef, useState } from "react";

const MIME_ORDER = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"];
// Bitrate tetap: server memperkirakan durasi/biaya dari ukuran berkas bila tidak ada durasi lain.
const AUDIO_BPS = 32000;

export function isRecorderSupported() {
  return typeof window !== "undefined" && !!window.MediaRecorder
    && !!(typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia);
}

function pickMime() {
  const MR = window.MediaRecorder;
  if (!MR || typeof MR.isTypeSupported !== "function") return "";
  return MIME_ORDER.find((t) => MR.isTypeSupported(t)) || "";
}

export default function useVoiceRecorder({ maxSeconds = 60, onRecorded } = {}) {
  const [recording, setRecording] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const s = useRef({
    starting: false, recorder: null, stream: null, chunks: [],
    cancelled: false, mounted: true, t0: 0, tick: null, limit: null,
  });
  const cb = useRef(onRecorded);
  cb.current = onRecorded;
  const supported = isRecorderSupported();

  const releaseStream = (stream) => {
    try { stream?.getTracks().forEach((t) => t.stop()); } catch (e) { /* abaikan */ }
  };

  const clearTimers = () => {
    const r = s.current;
    if (r.tick) clearInterval(r.tick);
    if (r.limit) clearTimeout(r.limit);
    r.tick = null; r.limit = null;
  };

  const cancel = useCallback(() => {
    const r = s.current;
    r.cancelled = true;
    clearTimers();
    const rec = r.recorder;
    r.recorder = null;
    if (rec && rec.state !== "inactive") { try { rec.stop(); } catch (e) { /* abaikan */ } }
    releaseStream(r.stream);
    r.stream = null;
    if (r.mounted) { setRecording(false); setElapsedMs(0); }
  }, []);

  const stop = useCallback(() => {
    const rec = s.current.recorder;
    clearTimers();
    if (rec && rec.state !== "inactive") rec.stop();
  }, []);

  const start = useCallback(async () => {
    const r = s.current;
    if (r.starting || r.recorder) return;
    r.starting = true;
    r.cancelled = false;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!r.mounted || r.cancelled) { releaseStream(stream); return; }
      const mimeType = pickMime();
      let rec;
      try {
        const opts = mimeType ? { mimeType, audioBitsPerSecond: AUDIO_BPS } : { audioBitsPerSecond: AUDIO_BPS };
        rec = new window.MediaRecorder(stream, opts);
      } catch (err) {
        releaseStream(stream);
        throw err;
      }
      r.stream = stream; r.recorder = rec; r.chunks = [];
      rec.ondataavailable = (e) => { if (e.data && e.data.size) r.chunks.push(e.data); };
      rec.onstop = () => {
        const dur = Date.now() - r.t0;
        const wasCancelled = r.cancelled;
        const chunks = r.chunks;
        clearTimers();
        releaseStream(r.stream);
        r.stream = null; r.recorder = null; r.chunks = [];
        if (r.mounted) { setRecording(false); setElapsedMs(0); }
        if (wasCancelled || !r.mounted) return;
        cb.current?.(new Blob(chunks, { type: rec.mimeType || mimeType || "audio/webm" }), dur);
      };
      r.t0 = Date.now();
      rec.start();
      setRecording(true); setElapsedMs(0);
      r.tick = setInterval(() => setElapsedMs(Date.now() - r.t0), 250);
      r.limit = setTimeout(() => stop(), maxSeconds * 1000);
    } finally {
      r.starting = false;
    }
  }, [maxSeconds, stop]);

  useEffect(() => {
    const r = s.current;
    r.mounted = true;
    return () => { r.mounted = false; cancel(); };
  }, [cancel]);

  return { supported, recording, elapsedMs, start, stop, cancel };
}
