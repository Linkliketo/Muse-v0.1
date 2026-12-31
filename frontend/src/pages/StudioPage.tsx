import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type ReactNode } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  AudioLines,
  Captions,
  CaptionsOff,
  Check,
  Download,
  Hand,
  History,
  Mic,
  Plus,
  Settings2,
  ShieldAlert,
  Square,
  UserRound,
  Video,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { HelpTip } from '../components/ui/HelpTip';
import { Spinner } from '../components/ui/Spinner';
import { MoodOrb } from '../components/MoodOrb';
import { SeriesChip } from '../components/ModelBadges';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { withMediaToken } from '../lib/api/client';
import { ApiError, isAbortError, isApiError } from '../lib/api/errors';
import { errorText } from '../lib/api/errorText';
import type { AccountSummary, ModelVersion, PersonaProfile, TurnMp4Result } from '../lib/api/types';
import { SERIES, isSeriesSlug, type DeliveryType } from '../lib/constants/series';
import { localizedModelName } from '../lib/models';
import { isStudioSeriesPending } from '../lib/platform';
import { enUS, zhCN, type TranslationKey } from '../lib/i18n/translations';
import { useI18n } from '../lib/i18n/I18nContext';
import { useAuth } from '../lib/auth/AuthContext';
import { useRecorder } from '../lib/hooks/useRecorder';
import { RealtimeMicCapture } from '../lib/media/realtimeMic';
import { pcmRms } from '../lib/media/pcmStream';
import { RealtimePlayback } from '../lib/media/realtimePlayback';
import { useObjectUrl } from '../lib/hooks/useObjectUrl';
import { useViewportHeight } from '../lib/hooks/useViewportHeight';
import { VoiceSocket } from '../lib/ws/VoiceSocket';
import { FRAME_TYPE_SERVER_AUDIO, FRAME_TYPE_SERVER_VIDEO, type ServerMessage } from '../lib/ws/protocol';
import { cn } from '../lib/cn';

type StudioStatus = 'idle' | 'ready' | 'connecting' | 'listening' | 'thinking' | 'speaking' | 'interrupted' | 'reconnecting' | 'error';
type ReplyLocalePref = 'auto' | 'zh-CN' | 'en-US';
type ConnectionState = 'idle' | 'connecting' | 'ready' | 'reconnecting' | 'error';

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  createdAt: number;
  streaming?: boolean;
  interrupted?: boolean;
  audioDurationMs?: number;
}

const STATUS_KEY: Record<StudioStatus, TranslationKey> = {
  idle: 'studio.statusIdle',
  ready: 'studio.statusReady',
  connecting: 'studio.statusConnecting',
  listening: 'studio.statusListening',
  thinking: 'studio.statusThinking',
  speaking: 'studio.statusSpeaking',
  interrupted: 'studio.statusInterrupted',
  reconnecting: 'studio.statusReconnecting',
  error: 'studio.statusError',
};

function uid(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return `${prefix}-${crypto.randomUUID()}`;
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

const DARK_STAGE_BG = 'radial-gradient(120% 120% at 20% 10%, #1c2238 0%, #12152a 46%, #0b0e1a 100%)';

export function StudioPage() {
  useViewportHeight();
  const { t, locale } = useI18n();
  const { token } = useAuth();
  const [searchParams] = useSearchParams();
  const { series: seriesParam } = useParams<{ series: string }>();
  const normalizedSeries = (seriesParam ?? 'muse').toLowerCase();
  const validSeries = isSeriesSlug(normalizedSeries);
  const seriesSlug = validSeries ? normalizedSeries : 'muse';
  const seriesDef = validSeries ? SERIES[seriesSlug] : null;
  const recorder = useRecorder({ audioBitsPerSecond: 64000 });

  const [personas, setPersonas] = useState<PersonaProfile[]>([]);
  const [personasLoading, setPersonasLoading] = useState(true);
  const [personaId, setPersonaId] = useState('');
  const [summary, setSummary] = useState<AccountSummary | null>(null);
  const [downloadAllowed, setDownloadAllowed] = useState(false);
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [modelsLoaded, setModelsLoaded] = useState(false);

  const [mode, setMode] = useState<DeliveryType>('realtime_stream');
  const [connection, setConnection] = useState<ConnectionState>('idle');
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState<StudioStatus>('idle');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [subtitle, setSubtitle] = useState('');
  const [subtitlesOn, setSubtitlesOn] = useState(true);
  const [replyLocale, setReplyLocale] = useState<ReplyLocalePref>('auto');
  const [autoScroll, setAutoScroll] = useState(true);

  const [consentBlocked, setConsentBlocked] = useState<string | null>(null);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  // Live mode starts as unknown (not offline): only a real model/network failure marks the service unavailable.
  const [modelServiceFailed, setModelServiceFailed] = useState(false);
  const isModelUnavailableError = (err: unknown) =>
    isApiError(err) &&
    (err.status === 0 ||
      err.status >= 500 ||
      ['MODEL_UNAVAILABLE', 'QUEUE_BUSY', 'QUEUE_FULL', 'NETWORK_ERROR', 'WS_ERROR'].includes(err.code));
  const [dockNotice, setDockNotice] = useState<string | null>(null);
  const [realtimeUnavailable, setRealtimeUnavailable] = useState(false);
  const [realtimeMicActive, setRealtimeMicActive] = useState(false);

  const [turnFile, setTurnFile] = useState<File | null>(null);
  const [generating, setGenerating] = useState(false);
  const [turnError, setTurnError] = useState<string | null>(null);
  const [turnNotice, setTurnNotice] = useState<string | null>(null);
  const [turnResult, setTurnResult] = useState<TurnMp4Result | null>(null);

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);

  const replyTimerRef = useRef<number | null>(null);
  const replyStartTimerRef = useRef<number | null>(null);
  const activeReplyIdRef = useRef<string | null>(null);
  const mockReplyCountRef = useRef(0);
  const wsRef = useRef<VoiceSocket | null>(null);
  const turnAbortRef = useRef<AbortController | null>(null);
  const turnCancelledRef = useRef(false);
  const chatScrollRef = useRef<HTMLDivElement>(null);
  const stageCanvasRef = useRef<HTMLCanvasElement>(null);
  const turnFileInputRef = useRef<HTMLInputElement>(null);
  const playbackRef = useRef<RealtimePlayback | null>(null);
  const realtimeMicRef = useRef<RealtimeMicCapture | null>(null);
  const realtimeReadyRef = useRef(false);
  const readyWaiterRef = useRef<{ resolve: () => void; reject: (error: Error) => void; timer: number } | null>(null);
  const manualCloseRef = useRef(false);
  const connectingRef = useRef(false);
  const realtimeThinkingRef = useRef(false);
  const replyMediaStartedRef = useRef(false);
  const replyWaitTimerRef = useRef<number | null>(null);
  // Half-duplex uplink gate: stop sending 0x01 from silence/reply.start until reply.done/interrupted (+ tail guard).
  const halfDuplexGatedRef = useRef(false);
  const silenceMsRef = useRef(0);
  const clientSpeechSeenRef = useRef(false);
  const clientSpeechMsRef = useRef(0);
  const replyResumeTokenRef = useRef(0);
  const replyResumeTimerRef = useRef<number | null>(null);

  const turnAudioPreviewUrl = useObjectUrl(turnFile);
  const selectedPersona = useMemo(() => personas.find((item) => item.id === personaId) ?? null, [personas, personaId]);
  const selectedModel = useMemo(() => {
    const candidates = models.filter((item) => item.series_slug === seriesSlug);
    return candidates.find((item) => !isStudioSeriesPending(item)) ?? candidates[0] ?? null;
  }, [models, seriesSlug]);
  const seriesPending = modelsLoaded && isStudioSeriesPending(selectedModel);
  const seriesTitle = seriesDef ? t('studio.seriesTitle', { series: seriesDef.name }) : t('studio.title');
  const realtimeCapturing = USE_MOCK ? recorder.isRecording : realtimeMicActive;

  const stopRealtimeMic = () => {
    realtimeMicRef.current?.stop();
    realtimeMicRef.current = null;
    halfDuplexGatedRef.current = false;
    silenceMsRef.current = 0;
    clientSpeechSeenRef.current = false;
    clientSpeechMsRef.current = 0;
    setRealtimeMicActive(false);
  };

  const clearReplyResume = () => {
    replyResumeTokenRef.current += 1;
    if (replyResumeTimerRef.current) {
      window.clearTimeout(replyResumeTimerRef.current);
      replyResumeTimerRef.current = null;
    }
  };

  const clearRealtimeThinking = () => {
    realtimeThinkingRef.current = false;
    if (replyWaitTimerRef.current) {
      window.clearTimeout(replyWaitTimerRef.current);
      replyWaitTimerRef.current = null;
    }
  };

  const markRealtimeThinking = () => {
    if (realtimeThinkingRef.current) return;
    realtimeThinkingRef.current = true;
    setStatus('thinking');
    setDockNotice(t('studio.realtimeWaitingHint'));
    if (replyWaitTimerRef.current) window.clearTimeout(replyWaitTimerRef.current);
    replyWaitTimerRef.current = window.setTimeout(() => {
      replyWaitTimerRef.current = null;
      if (realtimeThinkingRef.current && !activeReplyIdRef.current) {
        realtimeThinkingRef.current = false;
        halfDuplexGatedRef.current = false;
        clientSpeechSeenRef.current = false;
        clientSpeechMsRef.current = 0;
        silenceMsRef.current = 0;
        setStatus(realtimeReadyRef.current ? 'ready' : 'idle');
        setDockNotice(t('studio.readyToTalk'));
      }
    }, 35_000);
  };

  const failReadyWaiter = (error: Error) => {
    const waiter = readyWaiterRef.current;
    if (!waiter) return;
    window.clearTimeout(waiter.timer);
    readyWaiterRef.current = null;
    waiter.reject(error);
  };

  const getPlayback = () => {
    if (!playbackRef.current) {
      const playback = new RealtimePlayback({
        getCanvas: () => stageCanvasRef.current,
        onError: (code) => {
          if (code === 'AUDIO_CONTEXT_FAILED') setWorkspaceError(t('studio.realtimeAudioError'));
          else setDockNotice(t('studio.realtimeFallbackHint'));
        },
      });
      playbackRef.current = playback;
      if (typeof window !== 'undefined') {
        (window as unknown as { __sentilunaPlayback?: RealtimePlayback }).__sentilunaPlayback = playback;
      }
    }
    return playbackRef.current;
  };
  const replyLocaleResolved: 'zh-CN' | 'en-US' = replyLocale === 'auto' ? locale : replyLocale;
  const personaBlocked = !!selectedPersona && !selectedPersona.is_voice_consent_verified;

  /* ------------------------------- initial load ------------------------------ */

  const loadPersonas = useCallback(async () => {
    setPersonasLoading(true);
    try {
      const list = await api.personas.list();
      setPersonas(list);
      setPersonaId((current) => {
        if (current && list.some((item) => item.id === current)) return current;
        const fromQuery = searchParams.get('persona');
        const preferred =
          list.find((item) => item.id === fromQuery) ??
          list.find((item) => item.is_voice_consent_verified) ??
          list[0];
        return preferred?.id ?? '';
      });
    } catch {
      setWorkspaceError(t('errors.network'));
    } finally {
      setPersonasLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [t]);

  useEffect(() => {
    let cancelled = false;
    setModelsLoaded(false);
    api.models
      .list()
      .then((list) => {
        if (cancelled) return;
        setModels(list);
        const candidates = list.filter((model) => model.series_slug === seriesSlug);
        const target = candidates.find((model) => !isStudioSeriesPending(model)) ?? candidates[0];
        setDownloadAllowed(!!target?.is_download_allowed && !isStudioSeriesPending(target));
      })
      .catch(() => {
        if (!cancelled) {
          setModels([]);
          setDownloadAllowed(false);
        }
      })
      .finally(() => {
        if (!cancelled) setModelsLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, [seriesSlug]);

  useEffect(() => {
    if (!modelsLoaded || seriesPending) return;
    void loadPersonas();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modelsLoaded, seriesPending, loadPersonas]);

  useEffect(() => {
    if (!USE_MOCK) return;
    let cancelled = false;
    api.account
      .summary()
      .then((data) => {
        if (!cancelled) setSummary(data);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (recorder.error === 'denied') setWorkspaceError(t('studio.permissionDenied'));
    else if (recorder.error === 'unsupported') setWorkspaceError(t('studio.micUnsupported'));
  }, [recorder.error, t]);

  useEffect(() => {
    if (!sidebarOpen && !settingsOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setSidebarOpen(false);
        setSettingsOpen(false);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [sidebarOpen, settingsOpen]);

  useEffect(() => {
    if (!autoScroll || !chatScrollRef.current || messages.length === 0) return;
    const element = chatScrollRef.current;
    element.scrollTo({ top: element.scrollHeight, behavior: 'smooth' });
  }, [messages, subtitle, autoScroll, turnResult, generating]);

  useEffect(() => {
    return () => {
      if (replyTimerRef.current) window.clearInterval(replyTimerRef.current);
      if (replyStartTimerRef.current) window.clearTimeout(replyStartTimerRef.current);
      turnAbortRef.current?.abort();
      manualCloseRef.current = true;
      wsRef.current?.close();
      manualCloseRef.current = false;
      wsRef.current = null;
      realtimeReadyRef.current = false;
      const waiter = readyWaiterRef.current;
      if (waiter) {
        window.clearTimeout(waiter.timer);
        readyWaiterRef.current = null;
      }
      realtimeMicRef.current?.stop();
      realtimeMicRef.current = null;
      if (replyResumeTimerRef.current) {
        window.clearTimeout(replyResumeTimerRef.current);
        replyResumeTimerRef.current = null;
      }
      replyResumeTokenRef.current += 1;
      halfDuplexGatedRef.current = false;
      silenceMsRef.current = 0;
      clientSpeechSeenRef.current = false;
      clientSpeechMsRef.current = 0;
      if (replyWaitTimerRef.current) window.clearTimeout(replyWaitTimerRef.current);
      replyWaitTimerRef.current = null;
      playbackRef.current?.dispose();
      playbackRef.current = null;
    };
  }, []);

  /* -------------------------------- realtime -------------------------------- */

  const liveDict = (lang: 'zh-CN' | 'en-US') => (lang === 'zh-CN' ? zhCN : enUS);

  const startMockReply = useCallback(() => {
    if (replyTimerRef.current) {
      window.clearInterval(replyTimerRef.current);
      replyTimerRef.current = null;
    }
    const dict = liveDict(replyLocaleResolved);
    const variantKeys: TranslationKey[] = ['studio.mockReply1', 'studio.mockReply2', 'studio.mockReply3'];
    const text = dict[variantKeys[mockReplyCountRef.current % variantKeys.length]];
    mockReplyCountRef.current += 1;

    const replyId = uid('mock-reply');
    activeReplyIdRef.current = replyId;
    setMessages((current) => [
      ...current,
      { id: replyId, role: 'assistant', text: '', createdAt: Date.now(), streaming: true },
    ]);
    setSubtitle('');
    setStatus('speaking');

    const chars = Array.from(text);
    let index = 0;
    replyTimerRef.current = window.setInterval(() => {
      index = Math.min(chars.length, index + 3);
      const partial = chars.slice(0, index).join('');
      setMessages((current) => current.map((item) => (item.id === replyId ? { ...item, text: partial } : item)));
      setSubtitle(partial);
      if (index >= chars.length) {
        if (replyTimerRef.current) {
          window.clearInterval(replyTimerRef.current);
          replyTimerRef.current = null;
        }
        if (activeReplyIdRef.current === replyId) activeReplyIdRef.current = null;
        setMessages((current) => current.map((item) => (item.id === replyId ? { ...item, streaming: false } : item)));
        setStatus('ready');
      }
    }, 85);
  }, [replyLocaleResolved]);

  const handleInterrupt = useCallback(
    (silent = false) => {
      if (replyStartTimerRef.current) {
        window.clearTimeout(replyStartTimerRef.current);
        replyStartTimerRef.current = null;
      }
      if (replyTimerRef.current) {
        window.clearInterval(replyTimerRef.current);
        replyTimerRef.current = null;
      }
      const activeId = activeReplyIdRef.current;
      if (activeId) {
        activeReplyIdRef.current = null;
        setMessages((current) =>
          current.map((item) => (item.id === activeId ? { ...item, interrupted: true, streaming: false } : item)),
        );
      }
      // Barge-in: silence local audio + clear video queue immediately (<=1s contract), then notify server.
      clearRealtimeThinking();
      clearReplyResume();
      halfDuplexGatedRef.current = true;
      silenceMsRef.current = 0;
      clientSpeechSeenRef.current = false;
      clientSpeechMsRef.current = 0;
      replyMediaStartedRef.current = false;
      if (!USE_MOCK) playbackRef.current?.interrupt();
      wsRef.current?.interrupt('user_barge_in');
      setStatus('interrupted');
      if (!silent) setDockNotice(t('studio.interruptedNotice'));
    },
    [t],
  );

  const handleServerMessage = useCallback(
    (message: ServerMessage) => {
      switch (message.type) {
        case 'session.ready': {
          realtimeReadyRef.current = true;
          replyMediaStartedRef.current = false;
          clearRealtimeThinking();
          clearReplyResume();
          halfDuplexGatedRef.current = false;
          silenceMsRef.current = 0;
          clientSpeechSeenRef.current = false;
          clientSpeechMsRef.current = 0;
          setRealtimeUnavailable(false);
          const waiter = readyWaiterRef.current;
          if (waiter) {
            window.clearTimeout(waiter.timer);
            readyWaiterRef.current = null;
            waiter.resolve();
          }
          setConnected(true);
          setConnection('ready');
          setStatus('ready');
          setModelServiceFailed(false);
          setWorkspaceError(null);
          setDockNotice(t('studio.readyToTalk'));
          break;
        }
        case 'reply.start': {
          const id = message.reply_id;
          // reply.start may arrive ~10s before the first media frame: stay in the Generating wait state
          // until the first 0x02 audio / 0x03 JPEG frame arrives.
          replyMediaStartedRef.current = false;
          clearReplyResume();
          halfDuplexGatedRef.current = true;
          silenceMsRef.current = 0;
          clientSpeechSeenRef.current = false;
          clientSpeechMsRef.current = 0;
          playbackRef.current?.startReply();
          setModelServiceFailed(false);
          setRealtimeUnavailable(false);
          activeReplyIdRef.current = id;
          clearRealtimeThinking();
          markRealtimeThinking();
          setSubtitle('');
          setMessages((current) => {
            if (current.some((item) => item.id === id)) return current;
            return [...current, { id, role: 'assistant', text: '', createdAt: Date.now(), streaming: true }];
          });
          break;
        }
        case 'reply.text_delta':
          setMessages((current) =>
            current.map((item) =>
              item.id === message.reply_id ? { ...item, text: item.text + message.delta } : item,
            ),
          );
          setSubtitle((current) => current + message.delta);
          break;
        case 'reply.interrupted':
          clearRealtimeThinking();
          clearReplyResume();
          replyMediaStartedRef.current = false;
          playbackRef.current?.interrupt();
          halfDuplexGatedRef.current = false;
          silenceMsRef.current = 0;
          clientSpeechSeenRef.current = false;
          clientSpeechMsRef.current = 0;
          activeReplyIdRef.current = null;
          setMessages((current) =>
            current.map((item) =>
              item.id === message.reply_id ? { ...item, interrupted: true, streaming: false } : item,
            ),
          );
          setStatus('interrupted');
          setDockNotice(t('studio.interruptedNotice'));
          break;
        case 'reply.done':
          clearRealtimeThinking();
          replyMediaStartedRef.current = false;
          activeReplyIdRef.current = null;
          setMessages((current) =>
            current.map((item) => (item.id === message.reply_id ? { ...item, streaming: false } : item)),
          );
          // Keep the uplink gated until buffered playback drains, then wait a short echo guard before re-listening.
          clearReplyResume();
          halfDuplexGatedRef.current = true;
          silenceMsRef.current = 0;
          clientSpeechSeenRef.current = false;
          clientSpeechMsRef.current = 0;
          setStatus(realtimeReadyRef.current ? 'ready' : 'idle');
          {
            const token = replyResumeTokenRef.current;
            const resumeUplink = () => {
              if (replyResumeTokenRef.current !== token) return;
              replyResumeTimerRef.current = null;
              halfDuplexGatedRef.current = false;
              silenceMsRef.current = 0;
              clientSpeechSeenRef.current = false;
              clientSpeechMsRef.current = 0;
              if (realtimeReadyRef.current && realtimeMicRef.current?.isActive) {
                setStatus('listening');
              }
            };
            const playback = playbackRef.current;
            if (playback) {
              playback.markReplyDone();
              void playback.waitForDrained(2500).then(() => {
                if (replyResumeTokenRef.current !== token) return;
                replyResumeTimerRef.current = window.setTimeout(resumeUplink, 350);
              });
            } else {
              replyResumeTimerRef.current = window.setTimeout(resumeUplink, 350);
            }
          }
          break;
        case 'error': {
          clearRealtimeThinking();
          clearReplyResume();
          halfDuplexGatedRef.current = false;
          silenceMsRef.current = 0;
          clientSpeechSeenRef.current = false;
          clientSpeechMsRef.current = 0;
          replyMediaStartedRef.current = false;
          playbackRef.current?.interrupt();
          stopRealtimeMic();
          const err = new ApiError(0, message.code, message.message);
          const unavailable =
            ['MODEL_UNAVAILABLE', 'QUEUE_BUSY', 'QUEUE_FULL'].includes(message.code) || message.code.startsWith('WS_');
          if (message.code === 'CONSENT_NOT_VERIFIED') {
            setConsentBlocked(personaId || '');
            setWorkspaceError(null);
          } else {
            setWorkspaceError(errorText(err, t) || message.message || t('errors.generic'));
          }
          if (unavailable) {
            if (isModelUnavailableError(err)) setModelServiceFailed(true);
            setRealtimeUnavailable(true);
            setDockNotice(t('studio.realtimeFallbackHint'));
            realtimeReadyRef.current = false;
            wsRef.current?.close();
            wsRef.current = null;
            setConnected(false);
            setConnection('error');
            failReadyWaiter(err);
          } else if (message.code === 'QUOTA_EXCEEDED' || message.code === 'PASS_REQUIRED' || message.code === 'ENTITLEMENT_REQUIRED' || message.code === 'ENTITLEMENT_EXPIRED') {
            setDockNotice(t('studio.realtimeFallbackHint'));
          }
          setStatus('error');
          break;
        }
        case 'session.pong':
          break;
      }
    },
    [personaId, t],
  );

  const resetRealtimeConnection = useCallback(() => {
    manualCloseRef.current = true;
    wsRef.current?.close();
    manualCloseRef.current = false;
    wsRef.current = null;
    realtimeReadyRef.current = false;
    replyMediaStartedRef.current = false;
    clearReplyResume();
    halfDuplexGatedRef.current = false;
    silenceMsRef.current = 0;
    clientSpeechSeenRef.current = false;
    clientSpeechMsRef.current = 0;
    clearRealtimeThinking();
    failReadyWaiter(new ApiError(0, 'WS_CLOSED', 'realtime reset'));
    stopRealtimeMic();
    playbackRef.current?.interrupt();
    playbackRef.current?.dispose();
    playbackRef.current = null;
    setConnected(false);
    setConnection('idle');
    setStatus('idle');
    setSubtitle('');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const connectRealtime = useCallback(async (): Promise<boolean> => {
    if (!selectedPersona) {
      setWorkspaceError(t('studio.personaRequired'));
      return false;
    }
    if (!selectedModel || seriesPending) {
      setWorkspaceError(t('studio.modelOfflineTitle'));
      return false;
    }
    if (connected && wsRef.current) return true;
    // Mutex prevents a rapid double-click / concurrent call from creating two sessions.
    if (connectingRef.current) return false;
    connectingRef.current = true;
    setWorkspaceError(null);
    setConsentBlocked(null);
    setDockNotice('');
    setConnection('connecting');
    setStatus('connecting');
    try {
      const session = await api.sessions.create({
        persona_profile_id: selectedPersona.id,
        model_version_id: selectedModel.id,
        interaction_mode: 'voice_direct',
        delivery_type: 'realtime_stream',
        locale: replyLocaleResolved,
      });

      if (USE_MOCK) {
        setConnected(true);
        setConnection('ready');
        setStatus('ready');
        setDockNotice(t('studio.readyToTalk'));
        return true;
      }

      if (!token) {
        setWorkspaceError(t('errors.unauthorized'));
        setConnection('error');
        setStatus('error');
        return false;
      }
      const playback = getPlayback();
      playback.prime();
      realtimeReadyRef.current = false;
      const stale = readyWaiterRef.current;
      if (stale) {
        window.clearTimeout(stale.timer);
        readyWaiterRef.current = null;
      }
      const readyPromise = new Promise<void>((resolve, reject) => {
        const timer = window.setTimeout(() => {
          readyWaiterRef.current = null;
          reject(new ApiError(503, 'MODEL_UNAVAILABLE', 'Realtime session ready timed out'));
        }, 10_000);
        readyWaiterRef.current = { resolve, reject, timer };
      });
      const socket = new VoiceSocket({
        sessionId: session.id,
        token,
        personaProfileId: selectedPersona.id,
        onMessage: handleServerMessage,
        onBinary: (frame) => {
          if (frame.frameType === FRAME_TYPE_SERVER_AUDIO || frame.frameType === FRAME_TYPE_SERVER_VIDEO) {
            if (activeReplyIdRef.current && !replyMediaStartedRef.current) {
              replyMediaStartedRef.current = true;
              clearRealtimeThinking();
              setStatus('speaking');
            }
          }
          if (frame.frameType === FRAME_TYPE_SERVER_AUDIO) {
            void playbackRef.current?.handleAudioFrame(frame.payload, frame.timestampMs);
          } else if (frame.frameType === FRAME_TYPE_SERVER_VIDEO) {
            void playbackRef.current?.handleVideoFrame(frame.payload, frame.timestampMs);
          }
        },
        onStateChange: (state) => {
          if (state === 'connecting') {
            setConnection('connecting');
          } else if (state === 'reconnecting') {
            setConnection('reconnecting');
            setConnected(false);
            setStatus('reconnecting');
            realtimeReadyRef.current = false;
            stopRealtimeMic();
            playbackRef.current?.interrupt();
            failReadyWaiter(new ApiError(503, 'MODEL_UNAVAILABLE', 'realtime reconnecting'));
          } else if (state === 'closed') {
            if (manualCloseRef.current) return;
            wsRef.current = null;
            setConnection('error');
            setConnected(false);
            realtimeReadyRef.current = false;
            stopRealtimeMic();
            playbackRef.current?.interrupt();
            failReadyWaiter(new ApiError(503, 'MODEL_UNAVAILABLE', 'realtime closed'));
            setRealtimeUnavailable(true);
            setDockNotice(t('studio.realtimeFallbackHint'));
            setStatus('error');
          }
        },
        onError: (code) => {
          if (code === 'AUTH_TOKEN_INVALID' || code === 'AUTH_REQUIRED' || code === 'AUTH_FORBIDDEN') {
            setWorkspaceError(t('errors.unauthorized'));
            setConnection('error');
            setStatus('error');
            failReadyWaiter(new ApiError(401, 'AUTH_REQUIRED', 'unauthorized'));
          } else if (code === 'WS_RECONNECT_EXHAUSTED' || code === 'WS_PROTOCOL_ERROR') {
            setModelServiceFailed(true);
            setRealtimeUnavailable(true);
            setWorkspaceError(null);
            setDockNotice(t('studio.realtimeFallbackHint'));
            setConnection('error');
            setStatus('error');
            stopRealtimeMic();
            playbackRef.current?.interrupt();
            failReadyWaiter(new ApiError(503, 'MODEL_UNAVAILABLE', code));
          } else if (code === 'WS_ERROR') {
            setModelServiceFailed(true);
            setDockNotice(t('studio.realtimeFallbackHint'));
            failReadyWaiter(new ApiError(503, 'MODEL_UNAVAILABLE', code));
          }
        },
      });
      manualCloseRef.current = false;
      wsRef.current = socket;
      socket.connect();
      await readyPromise;
      return true;
    } catch (err) {
      setConnection('error');
      setStatus('error');
      realtimeReadyRef.current = false;
      if (isApiError(err) && err.code === 'CONSENT_NOT_VERIFIED') {
        setConsentBlocked(selectedPersona.id);
        setWorkspaceError(null);
      } else if (isApiError(err) && (err.code === 'AUTH_REQUIRED' || err.code === 'AUTH_TOKEN_INVALID' || err.code === 'AUTH_FORBIDDEN')) {
        setWorkspaceError(t('errors.unauthorized'));
      } else {
        // 404/close/503/MODEL_UNAVAILABLE and realtime WS failures guide to the available turn_mp4 fallback.
        if (isApiError(err) && ['QUOTA_EXCEEDED', 'PASS_REQUIRED', 'ENTITLEMENT_REQUIRED', 'ENTITLEMENT_EXPIRED'].includes(err.code)) {
          setWorkspaceError(errorText(err, t));
        } else {
          setWorkspaceError(null);
        }
        if (isModelUnavailableError(err)) setModelServiceFailed(true);
        setRealtimeUnavailable(true);
        setDockNotice(t('studio.realtimeFallbackHint'));
      }
      manualCloseRef.current = true;
      wsRef.current?.close();
      wsRef.current = null;
      manualCloseRef.current = false;
      stopRealtimeMic();
      playbackRef.current?.interrupt();
      return false;
    } finally {
      connectingRef.current = false;
    }
  }, [handleServerMessage, replyLocaleResolved, selectedModel, selectedPersona, seriesPending, t, token]);

  const handlePersonaChange = (nextId: string) => {
    handleInterrupt(true);
    resetRealtimeConnection();
    setPersonaId(nextId);
    setConsentBlocked(null);
    setWorkspaceError(null);
    setDockNotice('');
    setTurnResult(null);
    setTurnError(null);
    setTurnNotice(null);
    setStatus('idle');
  };

  const handleModeChange = (next: DeliveryType) => {
    if (next === mode) return;
    if (next === 'turn_mp4' && (activeReplyOrPending())) {
      handleInterrupt(true);
    }
    if (next === 'turn_mp4' && !USE_MOCK) {
      resetRealtimeConnection();
    }
    setMode(next);
    setWorkspaceError(null);
    setDockNotice('');
    setTurnError(null);
    setTurnNotice(null);
    if (next === 'realtime_stream') {
      setStatus(connected ? 'ready' : 'idle');
    }
  };

  const handleMicClick = async () => {
    setWorkspaceError(null);
    setTurnError(null);
    setTurnNotice(null);
    if (!selectedPersona) {
      setWorkspaceError(t('studio.micNeedPersona'));
      return;
    }
    if (!selectedPersona.is_voice_consent_verified) {
      setConsentBlocked(selectedPersona.id);
      return;
    }
    if (!selectedModel || seriesPending) {
      setWorkspaceError(t('studio.modelOfflineTitle'));
      return;
    }
    if (mode === 'turn_mp4') {
      if (generating) return;
      if (recorder.isRecording) {
        const capturedMs = recorder.elapsedMs;
        const blob = await recorder.stop();
        if (!blob) {
          if (!recorder.error) setWorkspaceError(t('studio.permissionDenied'));
          return;
        }
        const mime = blob.type || 'audio/webm';
        const extension = mime.includes('wav')
          ? 'wav'
          : mime.includes('ogg')
            ? 'ogg'
            : mime.includes('mp4')
              ? 'm4a'
              : 'webm';
        const file = new File([blob], `turn-recording-${Date.now()}.${extension}`, { type: mime });
        setTurnFile(file);
        setTurnResult(null);
        setTurnError(null);
        setTurnNotice(null);
        setStatus('idle');
        void generateTurn(file, capturedMs);
        return;
      }
      if (!selectedPersona) return;
      // Pause any preview/playback before opening the microphone.
      document.querySelectorAll<HTMLMediaElement>('audio, video').forEach((element) => {
        if (!element.paused) element.pause();
      });
      setTurnResult(null);
      setTurnFile(null);
      setTurnError(null);
      setTurnNotice(null);
      const started = await recorder.start();
      if (started) {
        setStatus('listening');
      }
      return;
    }
    if (!USE_MOCK) {
      if (realtimeMicRef.current?.isActive) {
        stopRealtimeMic();
        clearReplyResume();
        halfDuplexGatedRef.current = false;
        silenceMsRef.current = 0;
        clientSpeechSeenRef.current = false;
        clientSpeechMsRef.current = 0;
        if (realtimeReadyRef.current) {
          markRealtimeThinking();
        } else {
          setStatus('idle');
        }
        return;
      }
      if (!connected) {
        const ok = await connectRealtime();
        if (!ok) return;
      }
      // Echo protection: pause any preview/playback before opening the microphone.
      document.querySelectorAll<HTMLMediaElement>('audio, video').forEach((element) => {
        if (!element.paused) element.pause();
      });
      if (activeReplyIdRef.current) {
        handleInterrupt(true);
      }
      clearReplyResume();
      halfDuplexGatedRef.current = false;
      silenceMsRef.current = 0;
      clientSpeechSeenRef.current = false;
      clientSpeechMsRef.current = 0;
      const playback = getPlayback();
      playback.prime();
      // Half-duplex echo guard: make sure nothing is still playing before the microphone starts.
      playback.silence();
      const capture =
        realtimeMicRef.current ??
        new RealtimeMicCapture({
          onFrame: (pcm, timestampMs) => {
            if (!realtimeReadyRef.current) return;
            if (halfDuplexGatedRef.current) {
              // Drop frames while thinking / AI speaking; clear VAD silence accumulation.
              silenceMsRef.current = 0;
              return;
            }
            wsRef.current?.sendAudioPcm(pcm, timestampMs);
            // Only accumulate silence after the user actually spoke; pure idle silence must never gate the uplink.
            if (pcmRms(pcm) > 0.02) {
              clientSpeechMsRef.current += 20;
              silenceMsRef.current = 0;
              // Require >=160ms of continuous speech before treating it as a real utterance (ignore short clicks/noise).
              if (clientSpeechMsRef.current >= 160) {
                clientSpeechSeenRef.current = true;
              }
            } else {
              clientSpeechMsRef.current = 0;
              if (clientSpeechSeenRef.current) {
                silenceMsRef.current += 20;
                if (silenceMsRef.current >= 700 && !activeReplyIdRef.current && !realtimeThinkingRef.current) {
                  markRealtimeThinking();
                }
                // Let the bridge receive at least ~1s silence (VAD is 700ms), then close the uplink until reply.done.
                if (silenceMsRef.current >= 1000 && !activeReplyIdRef.current) {
                  halfDuplexGatedRef.current = true;
                  clientSpeechSeenRef.current = false;
                  clientSpeechMsRef.current = 0;
                  silenceMsRef.current = 0;
                }
              }
            }
          },
        });
      realtimeMicRef.current = capture;
      const started = await capture.start();
      if (!started) {
        realtimeMicRef.current = null;
        setWorkspaceError(t('studio.permissionDenied'));
        return;
      }
      clearRealtimeThinking();
      setRealtimeMicActive(true);
      setStatus('listening');
      setSubtitle('');
      setDockNotice('');
      return;
    }
    if (recorder.isRecording) {
      const capturedMs = recorder.elapsedMs;
      const blob = await recorder.stop();
      if (!blob) {
        if (!recorder.error) setWorkspaceError(t('studio.permissionDenied'));
        return;
      }
      setMessages((current) => [
        ...current,
        {
          id: uid('user'),
          role: 'user',
          text: t('studio.mockUserAudioLabel'),
          createdAt: Date.now(),
          audioDurationMs: capturedMs,
        },
      ]);
      setStatus('thinking');
      if (replyStartTimerRef.current) window.clearTimeout(replyStartTimerRef.current);
      replyStartTimerRef.current = window.setTimeout(() => {
        replyStartTimerRef.current = null;
        startMockReply();
      }, 480);
      return;
    }

    if (!connected) {
      const ok = await connectRealtime();
      if (!ok) return;
    }

    // Echo protection: pause anything currently playing before opening the mic.
    document.querySelectorAll<HTMLMediaElement>('audio, video').forEach((element) => {
      if (!element.paused) element.pause();
    });
    if (activeReplyIdRef.current || replyTimerRef.current || replyStartTimerRef.current) {
      handleInterrupt(true);
    }
    setDockNotice('');
    const started = await recorder.start();
    if (started) {
      setStatus('listening');
      setSubtitle('');
    }
  };

  /* ------------------------------- turn MP4 -------------------------------- */

  const handleTurnFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    event.target.value = '';
    if (!file) return;
    if (file.size > 15 * 1024 * 1024) {
      setTurnError(t('studio.turnFileTooLarge'));
      return;
    }
    setTurnFile(file);
    setTurnResult(null);
    setTurnError(null);
    setTurnNotice(null);
    setConsentBlocked(null);
    setWorkspaceError(null);
  };

  const generateTurn = async (fileOverride?: File, recordedDurationMs?: number) => {
    setWorkspaceError(null);
    setConsentBlocked(null);
    setTurnError(null);
    setTurnNotice(null);
    if (!selectedPersona) {
      setWorkspaceError(t('studio.personaRequired'));
      return;
    }
    if (!selectedPersona.is_voice_consent_verified) {
      setConsentBlocked(selectedPersona.id);
      return;
    }
    if (!selectedModel || seriesPending) {
      setWorkspaceError(t('studio.modelOfflineTitle'));
      return;
    }
    const audioFile = fileOverride ?? turnFile;
    if (!audioFile) {
      setTurnError(t('studio.turnNoFile'));
      return;
    }
    setGenerating(true);
    setTurnResult(null);
    const controller = new AbortController();
    turnAbortRef.current = controller;
    turnCancelledRef.current = false;
    let timedOut = false;
    const timeoutId = window.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, 120_000);
    try {
      const session = await api.sessions.create({
        persona_profile_id: selectedPersona.id,
        model_version_id: selectedModel.id,
        interaction_mode: 'voice_direct',
        delivery_type: 'turn_mp4',
        locale: replyLocaleResolved,
      });
      const result = await api.sessions.turnMp4(session.id, audioFile, controller.signal);
      if (controller.signal.aborted) throw new DOMException('Aborted', 'AbortError');
      setTurnResult(result);
      setModelServiceFailed(false);
      setTurnNotice(t('studio.turnSuccess'));
      setSubtitle(result.reply_text);
      setMessages((current) => [
        ...current,
        {
          id: uid('user'),
          role: 'user',
          text: t('studio.mockUserAudioLabel'),
          createdAt: Date.now(),
          audioDurationMs: recordedDurationMs,
        },
        { id: uid('assistant'), role: 'assistant', text: result.reply_text, createdAt: Date.now() },
      ]);
    } catch (err) {
      if (isAbortError(err)) {
        if (timedOut) setTurnError(t('studio.turnTimeout'));
        else if (turnCancelledRef.current) setTurnNotice(t('studio.turnCancelled'));
        else setTurnError(t('studio.turnError'));
      } else if (isApiError(err) && err.code === 'CONSENT_NOT_VERIFIED') {
        setConsentBlocked(selectedPersona.id);
      } else {
        if (isModelUnavailableError(err)) {
          setModelServiceFailed(true);
        }
        setTurnError(errorText(err, t));
      }
    } finally {
      window.clearTimeout(timeoutId);
      if (turnAbortRef.current === controller) turnAbortRef.current = null;
      setGenerating(false);
    }
  };

  const handleTurnGenerate = () => generateTurn();

  const handleTurnCancel = () => {
    turnCancelledRef.current = true;
    turnAbortRef.current?.abort();
  };

  const handleNewChat = () => {
    handleInterrupt(true);
    if (!USE_MOCK) playbackRef.current?.interrupt();
    setMessages([]);
    setSubtitle('');
    setTurnResult(null);
    setTurnNotice(null);
    setTurnError(null);
    setDockNotice('');
    setStatus(connected ? 'ready' : 'idle');
    setSidebarOpen(false);
    setSettingsOpen(false);
  };

  function activeReplyOrPending(): boolean {
    return !!(activeReplyIdRef.current || replyTimerRef.current || replyStartTimerRef.current);
  }

  /* --------------------------------- derived -------------------------------- */

  const connectionLabel =
    connection === 'ready' || connected
      ? t('studio.connected')
      : connection === 'reconnecting'
        ? t('studio.reconnecting')
        : connection === 'connecting'
          ? t('studio.connecting')
          : t('studio.disconnected');

  const quotaText = summary ? String(summary.usage_today.turns_used) : '—';

  const statusChip = (() => {
    if (status === 'listening' || status === 'speaking' || status === 'thinking') return 'chip-tint-cyan';
    if (status === 'ready') return 'chip-neutral';
    return 'chip-outline';
  })();

  const activeReplyOngoing = status === 'speaking' || status === 'thinking' || activeReplyIdRef.current !== null;

  /* --------------------------- series placeholder gates ---------------------- */

  if (!validSeries || !seriesDef) {
    return (
      <div className="app-viewport flex items-center justify-center bg-[linear-gradient(180deg,var(--bg-page-from)_0%,var(--bg-page-to)_100%)] px-4 text-center">
        <div className="w-full max-w-sm space-y-4">
          <Alert variant="error">{t('common.pageNotFound')}</Alert>
          <Link to="/" className="btn btn-secondary min-h-12 w-full">
            {t('studio.backHome')}
          </Link>
        </div>
      </div>
    );
  }

  if (!modelsLoaded) {
    return (
      <div className="app-viewport flex items-center justify-center bg-[linear-gradient(180deg,var(--bg-page-from)_0%,var(--bg-page-to)_100%)] text-fg-tertiary">
        <Spinner size={22} />
        <span className="ml-2 text-sm">{t('common.loading')}</span>
      </div>
    );
  }

  if (seriesPending) {
    return (
      <div className="app-viewport flex flex-col bg-[linear-gradient(180deg,var(--bg-page-from)_0%,var(--bg-page-to)_100%)]">
        <header className="safe-top shrink-0 border-b border-hairline bg-[var(--bg-page-from)]">
          <div className="mx-auto flex h-[52px] w-full max-w-[1440px] items-center gap-3 px-4 md:px-6">
            <Link to="/" aria-label={t('studio.backHome')} className="btn btn-ghost btn-icon">
              <ArrowLeft aria-hidden="true" size={19} strokeWidth={1.5} />
            </Link>
            <span className="truncate text-sm font-medium text-fg">{seriesTitle}</span>
            <span className="chip chip-outline hidden md:inline-flex">{t('common.nonCommercialShort')}</span>
          </div>
        </header>
        <main className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto px-4 py-10">
          <section className="w-full max-w-lg text-center">
            <div className="mx-auto flex justify-center">
              <MoodOrb
                colorStart={seriesDef.colorStart}
                colorEnd={seriesDef.colorEnd}
                size={150}
                interactive={false}
                label={`${seriesDef.name} Mood Orb`}
              />
            </div>
            <div className="mt-5 flex justify-center">
              <SeriesChip slug={seriesSlug}>{seriesDef.name}</SeriesChip>
            </div>
            <h1 className="mt-4 text-2xl font-medium leading-tight text-fg md:text-3xl">
              {t('studio.seriesPendingTitle', { series: seriesDef.name })}
            </h1>
            <p className="mx-auto mt-3 max-w-md text-sm leading-relaxed text-fg-secondary">
              {t('studio.seriesPendingDesc', { series: seriesDef.name })}
            </p>
            {selectedModel ? (
              <p className="mt-2 font-mono text-xs text-fg-tertiary">
                {localizedModelName(selectedModel, locale)} · v{selectedModel.version_tag}
              </p>
            ) : null}
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <Link to={`/models/${seriesSlug}`} className="btn btn-primary min-h-12 px-5 text-[15px]">
                {t('studio.seriesView', { series: seriesDef.name })}
              </Link>
              <Link to="/" className="btn btn-secondary min-h-12 px-5 text-[15px]">
                {t('studio.backHome')}
              </Link>
            </div>
          </section>
        </main>
      </div>
    );
  }

  const studioHelpContent = (
    <div className="space-y-1.5">
      <p>{t('studio.nonCommercialFull')}</p>
      <p>{t('common.referenceVoiceNotice')}</p>
      <p>{downloadAllowed ? t('studio.downloadAllowedNote') : t('studio.downloadDisabledNote')}</p>
      <p>{mode === 'turn_mp4' ? t('studio.turnQueueHint') : t('studio.modeRealtimeDesc')}</p>
    </div>
  );

  /* ------------------------------- sub-renders ------------------------------ */

  const renderSidebar = () => (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center justify-between gap-2 px-4 pt-4">
        <h2 className="text-sm font-medium text-fg">{t('studio.historyTitle')}</h2>
        <button type="button" onClick={handleNewChat} className="btn btn-secondary btn-sm">
          <Plus aria-hidden="true" size={14} strokeWidth={1.5} />
          {t('studio.newChat')}
        </button>
      </div>
      <div className="shrink-0 px-3 py-3">
        <button type="button" className="w-full rounded-xl bg-subtle px-3 py-2.5 text-left">
          <p className="truncate text-sm font-medium text-fg">{USE_MOCK ? t('studio.historyMockTitle') : t('studio.historyEmpty')}</p>
          <p className="mt-0.5 line-clamp-2 text-[11px] leading-relaxed text-fg-tertiary">
            {USE_MOCK ? t('studio.mockChatHint') : t('studio.chatEmptyDesc')}
          </p>
        </button>
      </div>

      <div className="hairline-divider mx-4 shrink-0" />

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
        <section>
          <div className="flex items-center gap-2">
            <h3 className="flex items-center gap-2 text-sm font-medium text-fg">
              <UserRound aria-hidden="true" size={16} strokeWidth={1.5} className="text-fg-tertiary" />
              {t('studio.personaPanelTitle')}
            </h3>
            <HelpTip
              label={t('studio.personaHelpLabel')}
              content={
                <div className="space-y-1.5">
                    <p>
                      {selectedPersona
                        ? selectedPersona.is_voice_consent_verified
                          ? t('personas.verifiedHint')
                          : t('personas.unverifiedHint')
                        : t('studio.personaNoneDesc')}
                    </p>
                    <p>{t('common.referenceVoiceNotice')}</p>
                  </div>
              }
            />
          </div>
          {personasLoading ? (
            <div className="mt-3 flex items-center gap-2 text-xs text-fg-tertiary">
              <Spinner />
              {t('common.loading')}
            </div>
          ) : personas.length === 0 ? (
            <div className="soft-flat mt-3 rounded-2xl p-3">
              <p className="text-sm font-medium text-fg">{t('studio.personaNoneTitle')}</p>
              <p className="mt-1 text-xs leading-relaxed text-fg-secondary">{t('studio.personaNoneDesc')}</p>
              <Link to="/muse/personas" className="btn btn-primary btn-sm mt-3 w-full">
                {t('studio.personaCreate')}
              </Link>
            </div>
          ) : (
            <>
              <select
                aria-label={t('studio.personaPanelTitle')}
                className="field mt-2 min-h-11 w-full py-2 text-base sm:text-sm"
                value={personaId}
                onChange={(event) => handlePersonaChange(event.target.value)}
                disabled={recorder.isRecording || realtimeMicActive || generating}
              >
                <option value="" disabled>
                  {t('studio.personaSelectPlaceholder')}
                </option>
                {personas.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name} · {item.is_voice_consent_verified ? t('personas.verified') : t('studio.personaUnverified')}
                  </option>
                ))}
              </select>

              {selectedPersona ? (
                <div className="soft-flat mt-3 rounded-2xl p-3">
                  <div className="flex items-center gap-3">
                    <div className="soft-flat relative h-11 w-11 shrink-0 overflow-hidden rounded-xl">
                      {selectedPersona.portrait_url ? (
                        <img src={withMediaToken(selectedPersona.portrait_url)} alt="" className="h-full w-full object-cover" />
                      ) : (
                        <span className="flex h-full w-full items-center justify-center text-sm text-fg-tertiary">
                          {selectedPersona.name.slice(0, 1)}
                        </span>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-fg">{selectedPersona.name}</p>
                      <span className={cn('chip mt-0.5', selectedPersona.is_voice_consent_verified ? 'chip-tint-cyan' : 'chip-tint-yellow')}>
                        {selectedPersona.is_voice_consent_verified ? t('personas.verified') : t('studio.personaUnverified')}
                      </span>
                    </div>
                  </div>
                  {!selectedPersona.is_voice_consent_verified ? (
                    <Link
                      to={`/muse/personas/${encodeURIComponent(selectedPersona.id)}/consent`}
                      className="btn btn-secondary btn-sm mt-2 w-full"
                    >
                      <ShieldAlert aria-hidden="true" size={14} strokeWidth={1.5} />
                      {t('personas.verifyNow')}
                    </Link>
                  ) : null}
                </div>
              ) : null}
            </>
          )}
          <Link to="/muse/personas" className="btn btn-ghost btn-sm mt-2 w-full">
            {t('studio.personaManage')}
          </Link>
        </section>

        <div className="hairline-divider" />

        <section>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-medium text-fg">{t('studio.modeLabel')}</h3>
            <HelpTip
              label={t('studio.modeHelpLabel')}
              content={
                <div className="space-y-1.5">
                  <p>{t('studio.modeRealtimeDesc')}</p>
                  <p>{t('studio.modeTurnDesc')}</p>
                </div>
              }
            />
          </div>
          <div className="mt-2 space-y-3">
            <ModeCard
              active={mode === 'realtime_stream'}
              onClick={() => handleModeChange('realtime_stream')}
              disabled={recorder.isRecording || realtimeMicActive || generating}
              icon={<AudioLines aria-hidden="true" size={16} strokeWidth={1.5} />}
              title={t('studio.modeRealtime')}
            />
            <ModeCard
              active={mode === 'turn_mp4'}
              onClick={() => handleModeChange('turn_mp4')}
              disabled={recorder.isRecording || realtimeMicActive || generating}
              icon={<Video aria-hidden="true" size={16} strokeWidth={1.5} />}
              title={t('studio.modeTurn')}
            />
          </div>
        </section>
      </div>

      <div className="shrink-0 space-y-1 border-t border-hairline px-4 py-3">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="text-fg-tertiary">{t('studio.quotaLabel')}</span>
          <span className="font-mono text-fg-secondary">{quotaText}</span>
        </div>
      </div>
    </div>
  );

  const stageContent = (() => {
    if (mode === 'turn_mp4') {
      if (turnResult) {
        if (turnResult.video_mp4_url.startsWith('mock://')) {
          return <MockStage activity={generating ? 'thinking' : 'speaking'} note={t('studio.turnMockVideoNote')} />;
        }
        return (
          <video
            key={turnResult.turn_id}
            ref={(element) => {
              if (element) {
                element.setAttribute('webkit-playsinline', 'true');
                element.setAttribute('controlsList', 'nodownload');
              }
            }}
            src={withMediaToken(turnResult.video_mp4_url)}
            controls
            playsInline
            preload="metadata"
            aria-label={t('studio.turnPlaybackLabel')}
            controlsList="nodownload"
            onContextMenu={downloadAllowed ? undefined : (event) => event.preventDefault()}
            className="h-full w-full bg-black object-contain"
          />
        );
      }
      return <IdleStage title={t('studio.turnTitle')} desc={t('studio.turnDesc')} />;
    }
    if (USE_MOCK) {
      if (connection === 'connecting' || connection === 'reconnecting') {
        return <MockStage activity="thinking" note={t('studio.stageConnecting')} />;
      }
      if (connected || status !== 'idle') {
        return <MockStage activity={status} note={t('studio.stageMockNote')} />;
      }
      return <IdleStage title={t('studio.stageIdleTitle')} desc={t('studio.stageIdleDesc')} />;
    }
    return (
      <div className="relative h-full w-full" style={{ background: DARK_STAGE_BG }}>
        <canvas ref={stageCanvasRef} width={512} height={512} aria-label={t('studio.stageLiveNote')} className="h-full w-full object-contain" />
        {!connected ? <IdleStage title={t('studio.stageIdleTitle')} desc={t('studio.stageIdleDesc')} overlay /> : null}
        {connected && status === 'thinking' ? (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <span className="stage-chip inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-medium">
              <Spinner />
              {t('studio.statusThinking')}
            </span>
          </div>
        ) : null}
      </div>
    );
  })();

  return (
    <div className="app-viewport flex flex-col bg-[linear-gradient(180deg,var(--bg-page-from)_0%,var(--bg-page-to)_100%)]">
      {/* Studio top bar */}
      <header className="safe-top shrink-0 border-b border-hairline bg-[var(--bg-page-from)]">
        <div data-testid="studio-topbar" className="mx-auto flex h-[52px] w-full max-w-[1440px] items-center gap-3 px-4 md:gap-4 md:px-6">
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            aria-label={t('studio.sidebarToggle')}
            className="btn btn-ghost btn-icon lg:hidden"
          >
            <History aria-hidden="true" size={19} strokeWidth={1.5} />
          </button>
          <Link to="/" aria-label={t('studio.backHome')} className="btn btn-ghost btn-icon">
            <ArrowLeft aria-hidden="true" size={19} strokeWidth={1.5} />
          </Link>
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <span className="truncate text-sm font-medium text-fg">{seriesTitle}</span>
            <span className="chip chip-outline hidden md:inline-flex">{t('common.nonCommercialShort')}</span>
            <span
              className={cn(
                'chip hidden sm:inline-flex',
                connection === 'ready' || connected ? 'chip-tint-cyan' : 'chip-outline',
              )}
            >
              {connection === 'ready' || connected ? (
                <Wifi aria-hidden="true" size={12} strokeWidth={1.75} />
              ) : (
                <WifiOff aria-hidden="true" size={12} strokeWidth={1.75} />
              )}
              {connectionLabel}
            </span>
          </div>
          <Link to="/muse/personas" className="btn btn-ghost min-h-11 px-2.5 text-xs md:px-3 md:text-sm">
            <UserRound aria-hidden="true" size={17} strokeWidth={1.5} />
            <span className="hidden sm:inline">{t('studio.topbarPersonas')}</span>
          </Link>
          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            aria-label={t('studio.topbarSettings')}
            className="btn btn-ghost btn-icon"
          >
            <Settings2 aria-hidden="true" size={19} strokeWidth={1.5} />
          </button>
        </div>
      </header>

      <div className="relative flex min-h-0 flex-1">
        {/* Desktop sidebar */}
        <aside className="hidden min-h-0 w-[286px] shrink-0 border-r border-hairline bg-[var(--bg-surface)] lg:block">
          {renderSidebar()}
        </aside>

        {/* Mobile drawer */}
        {sidebarOpen ? (
          <>
            <button
              type="button"
              aria-label={t('studio.drawerClose')}
              onClick={() => setSidebarOpen(false)}
              className="fixed inset-0 z-40 bg-black/45 animate-fade-in lg:hidden"
            />
            <aside className="soft-float animate-drawer-left fixed inset-y-0 left-0 z-50 w-[82%] max-w-[320px] rounded-r-[24px] lg:hidden">
              {renderSidebar()}
            </aside>
          </>
        ) : null}

        {/* Main column */}
        <main className="flex min-h-0 min-w-0 flex-1 flex-col">
          {/* Stage */}
          <div className="shrink-0 px-4 pt-4 md:px-6 md:pt-5">
            <div className="relative mx-auto w-full max-w-[820px]">
              <div className="soft-screen relative aspect-[16/10] max-h-[34dvh] w-full overflow-hidden rounded-[20px] md:aspect-video md:max-h-[min(47dvh,520px)]">
                {stageContent}
              </div>

              {/* AI-generated badge (always on; sibling layer so its emboss shadow is never clipped) */}
              <span className="stage-chip pointer-events-none absolute right-4 top-4 z-10 inline-flex items-center rounded-full px-2.5 py-1 text-[11px] font-medium">
                {t('studio.aiBadge')}
              </span>

              {/* Optional read-only subtitle overlay */}
              {subtitlesOn && mode === 'realtime_stream' && (connected || status !== 'idle') ? (
                <div className="pointer-events-none absolute inset-x-4 bottom-4 z-10">
                  <div className="stage-chip max-w-[92%] rounded-2xl px-3.5 py-2">
                    <p className="text-[10px] uppercase tracking-[0.12em] text-white/60">{t('studio.subtitleLabel')}</p>
                    <p className="mt-0.5 max-h-16 overflow-y-auto text-[13px] leading-relaxed md:text-sm">
                      {subtitle || t('studio.subtitleEmpty')}
                    </p>
                  </div>
                </div>
              ) : null}

              {/* Mode bar + subtitle toggle */}
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-3">
                <div data-testid="studio-mode-tabs" className="inline-flex flex-wrap items-center gap-3" role="group" aria-label={t('studio.modeSwitchAria')}>
                  <button
                    type="button"
                    onClick={() => handleModeChange('realtime_stream')}
                    aria-pressed={mode === 'realtime_stream'}
                    disabled={recorder.isRecording || realtimeMicActive || generating}
                    title={realtimeUnavailable ? t('studio.realtimeDevelopingSentence') : t('studio.modeRealtime')}
                    className="soft-tab inline-flex min-h-11 items-center gap-1.5 rounded-full px-3 text-xs font-medium"
                  >
                    <AudioLines aria-hidden="true" size={14} strokeWidth={1.5} />
                    <span className="sm:hidden">{t('studio.modeRealtimeShort')}</span>
                    <span className="hidden sm:inline">{t('studio.modeRealtime')}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleModeChange('turn_mp4')}
                    aria-pressed={mode === 'turn_mp4'}
                    disabled={recorder.isRecording || realtimeMicActive || generating}
                    className="soft-tab inline-flex min-h-11 items-center gap-1.5 rounded-full px-3 text-xs font-medium"
                  >
                    <Video aria-hidden="true" size={14} strokeWidth={1.5} />
                    <span className="sm:hidden">{t('studio.modeTurnShort')}</span>
                    <span className="hidden sm:inline">{t('studio.modeTurn')}</span>
                  </button>
                </div>

                <button
                  type="button"
                  onClick={() => setSubtitlesOn((value) => !value)}
                  aria-pressed={subtitlesOn}
                  aria-label={t('studio.subtitleToggle')}
                  className={cn(
                    'btn min-h-11 gap-1.5 px-3 text-xs',
                    subtitlesOn ? 'btn-secondary text-fg' : 'btn-ghost text-fg-secondary',
                  )}
                >
                  {subtitlesOn ? (
                    <Captions aria-hidden="true" size={16} strokeWidth={1.5} />
                  ) : (
                    <CaptionsOff aria-hidden="true" size={16} strokeWidth={1.5} />
                  )}
                  <span className="hidden sm:inline">{t('studio.subtitleToggle')}</span>
                </button>
                <HelpTip label={t('studio.helpLabel')} content={studioHelpContent} />
              </div>
              {realtimeUnavailable ? (
                <p className="mt-1.5 text-[11px] leading-relaxed text-fg-secondary" role="status">
                  {t('studio.realtimeDevelopingSentence')}
                </p>
              ) : null}

              {/* Notice strip */}
              {(consentBlocked || personaBlocked || workspaceError || dockNotice || realtimeUnavailable || (!USE_MOCK && modelServiceFailed && mode === 'turn_mp4')) && (
                <div className="mt-2.5 space-y-3">
                  {realtimeUnavailable ? (
                    <Alert
                      variant="info"
                      title={t('studio.realtimeDevelopingSentence')}
                      action={
                        <button
                          type="button"
                          onClick={() => handleModeChange('turn_mp4')}
                          className="btn btn-primary btn-sm"
                        >
                          {t('studio.realtimeSwitchToTurn')}
                        </button>
                      }
                    >
                      {t('studio.realtimeDevelopingSupport')}
                    </Alert>
                  ) : null}
                  {!USE_MOCK && modelServiceFailed && mode === 'turn_mp4' ? (
                    <Alert variant="warning" title={t('studio.modelOfflineTitle')}>
                      {t('studio.modelOfflineDesc')}
                    </Alert>
                  ) : null}
                  {!consentBlocked && personaBlocked && selectedPersona ? (
                    <Alert
                      variant="warning"
                      title={t('studio.personaBlockedTitle')}
                      action={
                        <Link
                          to={`/muse/personas/${encodeURIComponent(selectedPersona.id)}/consent`}
                          className="btn btn-secondary btn-sm"
                        >
                          <ShieldAlert aria-hidden="true" size={14} strokeWidth={1.5} />
                          {t('personas.verifyNow')}
                        </Link>
                      }
                    >
                      {t('personas.unverifiedHint')}
                    </Alert>
                  ) : null}
                  {consentBlocked ? (
                    <Alert
                      variant="warning"
                      title={t('studio.consentNeededTitle')}
                      action={
                        <Link
                          to={`/muse/personas/${encodeURIComponent(consentBlocked)}/consent`}
                          className="btn btn-primary btn-sm"
                        >
                          {t('studio.consentNeededCta')}
                        </Link>
                      }
                    >
                      {t('studio.consentNeededDesc')}
                    </Alert>
                  ) : null}
                  {workspaceError ? (
                    <Alert
                      variant="error"
                      action={
                        <button
                          type="button"
                          aria-label={t('common.close')}
                          onClick={() => setWorkspaceError(null)}
                          className="btn btn-ghost btn-sm"
                        >
                          <X aria-hidden="true" size={14} strokeWidth={1.5} />
                          {t('common.close')}
                        </button>
                      }
                    >
                      {workspaceError}
                    </Alert>
                  ) : null}
                  {dockNotice ? <Alert variant="info">{dockNotice}</Alert> : null}
                </div>
              )}
            </div>
          </div>

          {/* Chat scroll area */}
          <div ref={chatScrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-4 md:px-6">
            <div className="mx-auto w-full max-w-[760px] space-y-3">
              {mode === 'turn_mp4' ? (
                <section className="card-hairline rounded-[20px] p-4 md:p-5">
                  <div className="flex items-start justify-between gap-3">
                    <h2 className="text-base font-medium text-fg md:text-lg">{t('studio.turnTitle')}</h2>
                    <div className="flex shrink-0 items-center gap-3">
                      <span className="chip chip-neutral">{t('studio.modeTurnShort')}</span>
                      <HelpTip
                        label={t('studio.turnHelpLabel')}
                        content={
                          <div className="space-y-1.5">
                            <p>{t('studio.turnDesc')}</p>
                            <p>{t('studio.turnQueueHint')}</p>
                            <p>{t('studio.nonCommercialFull')}</p>
                            <p>{t('common.referenceVoiceNotice')}</p>
                            <p>{downloadAllowed ? t('studio.downloadAllowedNote') : t('studio.downloadDisabledNote')}</p>
                          </div>
                        }
                      />
                    </div>
                  </div>

                  <div className="mt-3 flex flex-wrap items-center gap-3">
                    <input
                      ref={turnFileInputRef}
                      type="file"
                      accept="audio/*,.wav,.mp3,.ogg,.webm,.m4a"
                      className="hidden"
                      onChange={handleTurnFileChange}
                    />
                    <button
                      type="button"
                      onClick={() => turnFileInputRef.current?.click()}
                      className="btn btn-secondary btn-sm"
                      disabled={generating || recorder.isRecording}
                    >
                      <AudioLines aria-hidden="true" size={14} strokeWidth={1.5} />
                      {t('studio.turnChooseFile')}
                    </button>
                    <button
                      type="button"
                      id="turn-record-button"
                      onClick={() => void handleMicClick()}
                      disabled={generating || personasLoading || !selectedPersona || personaBlocked}
                      className={cn('btn btn-sm', recorder.isRecording ? 'btn-primary is-recording' : 'btn-secondary')}
                    >
                      {recorder.isRecording ? (
                        <Square aria-hidden="true" size={14} strokeWidth={2} />
                      ) : (
                        <Mic aria-hidden="true" size={14} strokeWidth={1.6} />
                      )}
                      {recorder.isRecording ? t('studio.turnStopRecord') : t('studio.turnRecord')}
                    </button>
                    <span className="min-w-0 flex-1 truncate text-xs text-fg-tertiary">
                      {recorder.isRecording
                        ? `${t('studio.micRecording')} · ${Math.max(1, Math.round(recorder.elapsedMs / 1000))}s`
                        : turnFile
                          ? turnFile.name
                          : t('studio.turnFileHint')}
                    </span>
                  </div>

                  {turnAudioPreviewUrl ? (
                    <div className="mt-3">
                      <p className="field-label">{t('studio.turnAudioLabel')}</p>
                      <audio controls src={turnAudioPreviewUrl} className="h-10 w-full" />
                    </div>
                  ) : null}

                  {generating ? (
                    <div className="soft-flat mt-4 rounded-2xl p-4">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex items-center gap-2.5 text-sm text-fg">
                          <Spinner />
                          {t('studio.turnGenerating')}
                        </div>
                        <div className="flex items-center gap-3">
                          <HelpTip label={t('studio.turnHelpLabel')} content={t('studio.turnAbortNote')} />
                          <button type="button" onClick={handleTurnCancel} className="btn btn-secondary btn-sm">
                            {t('studio.turnCancel')}
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => void handleTurnGenerate()}
                      disabled={!selectedPersona || !turnFile || personaBlocked || recorder.isRecording}
                      className="btn btn-primary mt-4 w-full sm:w-auto"
                    >
                      {t('studio.turnGenerate')}
                    </button>
                  )}

                  {recorder.isRecording ? (
                    <p className="mt-3 text-xs leading-relaxed text-fg-secondary" aria-live="polite">
                      {t('studio.micRecording')} · {Math.max(1, Math.round(recorder.elapsedMs / 1000))}s
                    </p>
                  ) : null}
                  {turnError ? <Alert variant="error" className="mt-3">{turnError}</Alert> : null}
                  {turnNotice ? <Alert variant="success" className="mt-3">{turnNotice}</Alert> : null}

                  {turnResult?.audio_url && turnResult.video_mp4_url.startsWith('mock://') ? (
                    <div className="mt-3">
                      <p className="field-label">{t('studio.turnAudioLabel')}</p>
                      <audio controls src={withMediaToken(turnResult.audio_url)} className="h-10 w-full" />
                    </div>
                  ) : null}

                  {turnResult ? (
                    <div className="mt-3 flex flex-wrap items-center gap-3">
                      <span className="chip chip-neutral">{t('common.aiGenerated')}</span>
                      <HelpTip
                        label={t('studio.resultHelpLabel')}
                        content={
                          <div className="space-y-1.5">
                            <p>{turnResult.non_commercial_notice || t('studio.nonCommercialFull')}</p>
                            {!downloadAllowed || turnResult.video_mp4_url.startsWith('mock://') ? (
                              <p>{t('studio.downloadDisabledNote')}</p>
                            ) : null}
                          </div>
                        }
                      />
                      {downloadAllowed && !turnResult.video_mp4_url.startsWith('mock://') ? (
                        <a
                          href={withMediaToken(turnResult.video_mp4_url)}
                          download
                          className="btn btn-secondary btn-sm"
                        >
                          <Download aria-hidden="true" size={14} strokeWidth={1.5} />
                          {t('studio.downloadVideo')}
                        </a>
                      ) : null}
                    </div>
                  ) : null}
                </section>
              ) : null}

              {messages.map((message) => (
                <MessageBubble key={message.id} message={message} />
              ))}

              {messages.length === 0 && mode === 'realtime_stream' ? (
                <div className="card-hairline animate-fade-up rounded-[20px] px-5 py-4 text-center">
                  <div className="mx-auto flex justify-center">
                    <MoodOrb colorStart={SERIES.muse.colorStart} colorEnd={SERIES.muse.colorEnd} size={64} interactive={false} />
                  </div>
                  <div className="mt-3 flex items-center justify-center gap-2">
                    <h2 className="text-base font-medium text-fg">{t('studio.chatEmptyTitle')}</h2>
                    <HelpTip
                      label={t('studio.chatHelpLabel')}
                      content={
                        <div className="space-y-1.5">
                          <p>{t('studio.chatEmptyDesc')}</p>
                          <p>{t('studio.chatWelcome')}</p>
                          <p>{USE_MOCK ? t('studio.mockRealtimeHint') : modelServiceFailed ? t('studio.realtimeFallbackHint') : t('studio.realtimeReadyHint')}</p>
                        </div>
                      }
                    />
                  </div>
                </div>
              ) : null}
            </div>
          </div>

          {/* Bottom dock */}
          {mode === 'realtime_stream' ? (
            <div className="safe-bottom shrink-0 border-t border-hairline bg-[var(--bg-page-from)] px-4 pt-4 md:px-6">
              <div className="mx-auto w-full max-w-[760px]">
                <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
                  <div className="flex min-w-0 flex-1 items-center gap-3 md:max-w-xs">
                    {personas.length > 0 ? (
                      <select
                        aria-label={t('studio.personaPanelTitle')}
                        className="field min-h-11 w-full min-w-0 py-2 text-base sm:text-sm"
                        value={personaId}
                        onChange={(event) => handlePersonaChange(event.target.value)}
                        disabled={recorder.isRecording || realtimeMicActive || generating}
                      >
                        <option value="" disabled>
                          {t('studio.personaSelectPlaceholder')}
                        </option>
                        {personas.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.name} · {item.is_voice_consent_verified ? t('personas.verified') : t('studio.personaUnverified')}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <Link to="/muse/personas" className="btn btn-secondary min-h-11 w-full text-sm">
                        <Plus aria-hidden="true" size={15} strokeWidth={1.5} />
                        {t('studio.personaCreate')}
                      </Link>
                    )}
                  </div>

                  <div data-testid="studio-dock-actions" className="flex items-center justify-center gap-3 md:justify-end md:gap-4">
                    {!connected ? (
                      <button
                        type="button"
                        onClick={() => void connectRealtime()}
                        className="btn btn-secondary min-h-11 px-4 text-xs md:text-sm"
                        disabled={connection === 'connecting' || personasLoading || !selectedPersona || personaBlocked}
                        title={realtimeUnavailable ? t('studio.realtimeDevelopingSentence') : undefined}
                      >
                        {connection === 'connecting' ? <Spinner /> : <Wifi aria-hidden="true" size={15} strokeWidth={1.5} />}
                        {realtimeUnavailable ? t('studio.realtimeRetry') : connection === 'connecting' ? t('studio.connecting') : t('studio.connect')}
                      </button>
                    ) : (
                      <span className="hidden items-center gap-1.5 text-xs text-fg-secondary sm:inline-flex">
                        <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full bg-fg-secondary" />
                        {t('studio.connected')}
                      </span>
                    )}

                    <button
                      type="button"
                      onClick={() => void handleMicClick()}
                      disabled={(realtimeUnavailable && !connected) || !selectedPersona || personasLoading || personaBlocked}
                      aria-label={realtimeCapturing ? t('studio.micStop') : t('studio.micStart')}
                      className={cn(
                        'btn btn-primary h-14 w-14 shrink-0 rounded-full p-0',
                        realtimeCapturing && 'is-recording',
                      )}
                    >
                      {realtimeCapturing ? (
                        <Square aria-hidden="true" size={18} strokeWidth={2} />
                      ) : (
                        <Mic aria-hidden="true" size={21} strokeWidth={1.6} />
                      )}
                    </button>

                    <button
                      type="button"
                      onClick={() => handleInterrupt()}
                      disabled={!activeReplyOngoing}
                      className="btn btn-secondary min-h-11 px-3.5 text-xs md:px-4 md:text-sm"
                    >
                      <Hand aria-hidden="true" size={15} strokeWidth={1.5} />
                      {t('studio.interrupt')}
                    </button>
                  </div>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-3">
                  <span className={cn('chip !py-0.5', statusChip)}>{t(STATUS_KEY[status])}</span>
                  {realtimeCapturing ? (
                    <span className="text-[11px] leading-relaxed text-fg-tertiary">{t('studio.micRecording')}</span>
                  ) : null}
                  <HelpTip
                    label={t('studio.dockHelpLabel')}
                    content={
                      <div className="space-y-1.5">
                        <p>{t('studio.micHint')}</p>
                        <p>{USE_MOCK ? t('studio.mockChatHint') : t('studio.modeRealtimeDesc')}</p>
                      </div>
                    }
                  />
                </div>
              </div>
            </div>
          ) : (
            <div className="safe-bottom shrink-0 md:hidden" />
          )}
        </main>
      </div>

      {/* Session settings drawer / bottom sheet */}
      {settingsOpen ? (
        <>
          <button
            type="button"
            aria-label={t('studio.settingsCloseAria')}
            onClick={() => setSettingsOpen(false)}
            className="fixed inset-0 z-40 bg-black/40 animate-fade-in"
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label={t('studio.settingsTitle')}
            data-testid="studio-settings-drawer"
            className="soft-float safe-bottom animate-sheet-up fixed inset-x-0 bottom-0 z-50 max-h-[70dvh] overflow-y-auto rounded-t-[24px] p-5 md:inset-y-0 md:left-auto md:right-0 md:w-[340px] md:max-h-none md:rounded-none md:p-6 md:animate-fade-in"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <h2 className="text-lg font-medium text-fg">{t('studio.settingsTitle')}</h2>
                <HelpTip label={t('studio.helpLabel')} content={studioHelpContent} />
              </div>
              <button
                type="button"
                onClick={() => setSettingsOpen(false)}
                aria-label={t('studio.settingsCloseAria')}
                className="btn btn-ghost btn-icon shrink-0"
              >
                <X aria-hidden="true" size={18} strokeWidth={1.5} />
              </button>
            </div>

            <div className="mt-5 space-y-5">
              <div>
                <p className="field-label">{t('studio.replyLocaleLabel')}</p>
                <div className="flex flex-wrap gap-3">
                  {(
                    [
                      ['auto', t('studio.replyAuto')],
                      ['zh-CN', t('studio.replyZh')],
                      ['en-US', t('studio.replyEn')],
                    ] as Array<[ReplyLocalePref, string]>
                  ).map(([value, label]) => (
                    <button
                      key={value}
                      type="button"
                      onClick={() => setReplyLocale(value)}
                      aria-pressed={replyLocale === value}
                      className="soft-choice inline-flex min-h-11 items-center gap-1.5 rounded-full px-3.5 text-sm"
                    >
                      {replyLocale === value ? <Check aria-hidden="true" size={13} strokeWidth={2} /> : null}
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="hairline-divider" />

              <StudioToggleRow
                label={t('studio.subtitleToggle')}
                checked={subtitlesOn}
                onChange={setSubtitlesOn}
              />
              <div className="hairline-divider" />
              <StudioToggleRow
                label={t('studio.autoScrollLabel')}
                checked={autoScroll}
                onChange={setAutoScroll}
              />

              <div className="hairline-divider" />

              <div className="space-y-3">
                <Link to="/muse/personas" className="btn btn-secondary w-full" onClick={() => setSettingsOpen(false)}>
                  <UserRound aria-hidden="true" size={16} strokeWidth={1.5} />
                  {t('studio.topbarPersonas')}
                </Link>
                <button type="button" onClick={handleNewChat} className="btn btn-ghost w-full">
                  <Plus aria-hidden="true" size={16} strokeWidth={1.5} />
                  {t('studio.clearChat')}
                </button>
              </div>

            </div>
          </aside>
        </>
      ) : null}
    </div>
  );
}

function MockStage({ activity, note }: { activity: StudioStatus; note: string }) {
  const { t } = useI18n();
  const active = activity === 'speaking' || activity === 'listening' || activity === 'thinking';
  return (
    <div className="relative flex h-full w-full items-center justify-center overflow-hidden" style={{ background: DARK_STAGE_BG }}>
      <div aria-hidden="true" className="absolute -left-12 top-0 h-56 w-56 rounded-full bg-white/10 blur-3xl" />
      <div aria-hidden="true" className="absolute -right-12 bottom-0 h-56 w-56 rounded-full bg-white/5 blur-3xl" />
      <div className="relative flex flex-col items-center gap-2.5">
        <MoodOrb colorStart={SERIES.muse.colorStart} colorEnd={SERIES.muse.colorEnd} size="clamp(76px, 17vh, 144px)" interactive={false} />
        <div className="flex h-7 items-end gap-1" aria-hidden="true">
          {Array.from({ length: 9 }).map((_, index) => (
            <span
              key={index}
              className={cn('w-1.5 rounded-full bg-white/75', active && 'wave-bar')}
              style={{
                height: active ? `${40 + ((index * 29) % 60)}%` : '22%',
                animationDelay: `${index * 80}ms`,
                opacity: active ? 0.9 : 0.35,
              }}
            />
          ))}
        </div>
        <p className="text-xs text-white/75">{t(STATUS_KEY[activity])}</p>
      </div>
      <p className="absolute left-3 top-3 z-10 max-w-[58%] truncate text-[11px] text-white/60">{note}</p>
    </div>
  );
}

function IdleStage({ title, desc, overlay = false }: { title: string; desc: string; overlay?: boolean }) {
  return (
    <div
      className={cn(
        'flex h-full w-full flex-col items-center justify-center px-6 text-center',
        overlay ? 'absolute inset-0 bg-[rgba(11,14,26,0.62)]' : 'relative',
      )}
      style={overlay ? undefined : { background: DARK_STAGE_BG }}
    >
      <MoodOrb colorStart={SERIES.muse.colorStart} colorEnd={SERIES.muse.colorEnd} size={64} interactive={false} />
      <p className="mt-3 text-sm font-medium text-white/90">{title}</p>
      <p className="mt-1 max-w-sm text-xs leading-relaxed text-white/55">{desc}</p>
    </div>
  );
}

function ModeCard({
  active,
  onClick,
  disabled,
  icon,
  title,
}: {
  active: boolean;
  onClick: () => void;
  disabled?: boolean;
  icon: ReactNode;
  title: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={active}
      className={cn(
        'soft-choice flex w-full min-h-11 items-start gap-2.5 rounded-2xl p-3 text-left disabled:opacity-50',
      )}
    >
      <span className={cn('mt-0.5 shrink-0', active ? 'text-fg' : 'text-fg-tertiary')}>{icon}</span>
      <span className="min-w-0">
        <span className="block text-sm font-medium text-fg">{title}</span>
      </span>
    </button>
  );
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const { t } = useI18n();
  const isUser = message.role === 'user';
  return (
    <div className={cn('flex animate-fade-up', isUser ? 'justify-end' : 'justify-start')}>
      <div
        className={cn(
          'max-w-[88%] rounded-[20px] px-4 py-3 text-sm leading-relaxed md:max-w-[80%]',
          isUser ? 'soft-ink rounded-br-md' : 'soft-flat rounded-bl-md text-fg',
        )}
      >
        <div className={cn('mb-1 flex flex-wrap items-center gap-1.5 text-[11px]', isUser ? 'text-ink-fg/70' : 'text-fg-tertiary')}>
          <span>{isUser ? t('studio.chatUserTurn') : t('studio.chatAssistant')}</span>
          {message.interrupted ? <span className="chip chip-outline !px-2 !py-0 text-[10px]">{t('studio.chatInterrupted')}</span> : null}
          {!isUser ? <span className="chip chip-neutral !px-2 !py-0 text-[10px]">{t('common.aiGenerated')}</span> : null}
        </div>
        <p className="whitespace-pre-wrap break-words">{message.text || (message.streaming ? '…' : '')}</p>
        {message.audioDurationMs ? (
          <p className="mt-1 text-[11px] opacity-70">
            {t('personas.durationLabel', { seconds: (message.audioDurationMs / 1000).toFixed(1) })}
          </p>
        ) : null}
      </div>
    </div>
  );
}

function StudioToggleRow({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div className="min-w-0">
        <p className="text-sm font-medium text-fg">{label}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className="soft-switch inline-flex h-11 w-12 shrink-0 items-center justify-center rounded-full"
      >
        <span className="soft-switch-track">
          <span className="soft-switch-thumb" />
        </span>
      </button>
    </div>
  );
}
