import { useCallback, useEffect, useRef, useState } from 'react';

export type RecorderError = 'denied' | 'unsupported' | 'empty' | null;

export interface UseRecorderResult {
  isRecording: boolean;
  elapsedMs: number;
  durationMs: number;
  blob: Blob | null;
  url: string | null;
  error: RecorderError;
  start: () => Promise<boolean>;
  stop: () => Promise<Blob | null>;
  reset: () => void;
  clearError: () => void;
}

const ACOUSTIC_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === 'undefined') return undefined;
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/ogg;codecs=opus',
    'audio/mp4',
  ];
  return candidates.find((type) => {
    try {
      return MediaRecorder.isTypeSupported(type);
    } catch {
      return false;
    }
  });
}

/**
 * MediaRecorder wrapper with acoustic constraints (echoCancellation, noise
 * suppression, auto gain). Used for persona reference audio, consent reading
 * and the Studio turn-mp4 fallback.
 */
export function useRecorder(options: { audioBitsPerSecond?: number } = {}): UseRecorderResult {
  const [isRecording, setIsRecording] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [durationMs, setDurationMs] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<RecorderError>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const startedAtRef = useRef(0);
  const urlRef = useRef<string | null>(null);
  const pendingStopRef = useRef<{
    resolve: (blob: Blob | null) => void;
    reject: (error: unknown) => void;
  } | null>(null);
  const mountedRef = useRef(true);

  const cleanupTimer = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const stopTracks = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, []);

  const revokeUrl = useCallback(() => {
    if (urlRef.current && typeof URL !== 'undefined' && typeof URL.revokeObjectURL === 'function') {
      URL.revokeObjectURL(urlRef.current);
    }
    urlRef.current = null;
  }, []);

  const reset = useCallback(() => {
    cleanupTimer();
    stopTracks();
    revokeUrl();
    recorderRef.current = null;
    chunksRef.current = [];
    if (pendingStopRef.current) {
      pendingStopRef.current.resolve(null);
      pendingStopRef.current = null;
    }
    setIsRecording(false);
    setElapsedMs(0);
    setDurationMs(0);
    setBlob(null);
    setUrl(null);
    setError(null);
  }, [cleanupTimer, stopTracks, revokeUrl]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      cleanupTimer();
      const recorder = recorderRef.current;
      if (recorder && recorder.state !== 'inactive') {
        try {
          recorder.onstop = null;
          recorder.stop();
        } catch {
          /* ignore */
        }
      }
      stopTracks();
      revokeUrl();
      if (pendingStopRef.current) {
        pendingStopRef.current.resolve(null);
        pendingStopRef.current = null;
      }
    };
  }, [cleanupTimer, stopTracks, revokeUrl]);

  const start = useCallback(async (): Promise<boolean> => {
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('unsupported');
      return false;
    }
    if (recorderRef.current && recorderRef.current.state !== 'inactive') return true;

    setError(null);
    revokeUrl();
    setBlob(null);
    setUrl(null);
    setDurationMs(0);
    setElapsedMs(0);

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: ACOUSTIC_CONSTRAINTS, video: false });
    } catch {
      if (mountedRef.current) setError('denied');
      return false;
    }
    if (!mountedRef.current) {
      stream.getTracks().forEach((track) => track.stop());
      return false;
    }
    streamRef.current = stream;

    const mimeType = pickMimeType();
    let recorder: MediaRecorder;
    try {
      recorder = new MediaRecorder(stream, {
        ...(mimeType ? { mimeType } : {}),
        audioBitsPerSecond: options.audioBitsPerSecond ?? 64000,
      });
    } catch {
      try {
        recorder = new MediaRecorder(stream);
      } catch {
        stopTracks();
        setError('unsupported');
        return false;
      }
    }
    recorderRef.current = recorder;
    chunksRef.current = [];

    recorder.ondataavailable = (event: BlobEvent) => {
      if (event.data && event.data.size > 0) chunksRef.current.push(event.data);
    };
    recorder.onerror = () => {
      if (mountedRef.current) setError('empty');
    };
    recorder.onstop = () => {
      cleanupTimer();
      stopTracks();
      const chunks = chunksRef.current;
      chunksRef.current = [];
      const totalBytes = chunks.reduce((sum, chunk) => sum + chunk.size, 0);
      const finalBlob = totalBytes > 0 ? new Blob(chunks, { type: recorder.mimeType || mimeType || 'audio/webm' }) : null;
      const measured = Date.now() - startedAtRef.current;
      if (mountedRef.current) {
        setIsRecording(false);
        const finalDuration = Math.max(0, measured);
        setDurationMs(finalDuration);
        setElapsedMs(finalDuration);
        if (!finalBlob) {
          setError('empty');
        } else {
          const objectUrl = URL.createObjectURL(finalBlob);
          urlRef.current = objectUrl;
          setBlob(finalBlob);
          setUrl(objectUrl);
        }
      }
      const pending = pendingStopRef.current;
      pendingStopRef.current = null;
      pending?.resolve(finalBlob);
    };

    startedAtRef.current = Date.now();
    recorder.start(250);
    setIsRecording(true);
    timerRef.current = setInterval(() => {
      if (mountedRef.current) setElapsedMs(Date.now() - startedAtRef.current);
    }, 100);
    return true;
  }, [cleanupTimer, options.audioBitsPerSecond, revokeUrl, stopTracks]);

  const stop = useCallback((): Promise<Blob | null> => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === 'inactive') {
      return Promise.resolve(null);
    }
    return new Promise<Blob | null>((resolve, reject) => {
      pendingStopRef.current = { resolve, reject };
      try {
        recorder.stop();
      } catch (err) {
        pendingStopRef.current = null;
        cleanupTimer();
        stopTracks();
        if (mountedRef.current) setIsRecording(false);
        reject(err);
      }
    });
  }, [cleanupTimer, stopTracks]);

  const clearError = useCallback(() => setError(null), []);

  return {
    isRecording,
    elapsedMs,
    durationMs,
    blob,
    url,
    error,
    start,
    stop,
    reset,
    clearError,
  };
}
