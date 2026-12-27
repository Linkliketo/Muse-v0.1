import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  CheckCircle2,
  Mic,
  RefreshCw,
  ShieldCheck,
  ShieldAlert,
  Square,
} from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { AudioWaveform } from '../components/AudioWaveform';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { withMediaToken } from '../lib/api/client';
import { errorText } from '../lib/api/errorText';
import { isApiError } from '../lib/api/errors';
import type { PersonaProfile, VoiceConsentChallenge, VoiceConsentVerifyResult } from '../lib/api/types';
import { setMockConsentDuration } from '../lib/mock/api';
import { recordedBlobToWavFile } from '../lib/media/audioConvert';
import { useRecorder } from '../lib/hooks/useRecorder';
import { useI18n } from '../lib/i18n/I18nContext';
import { cn } from '../lib/cn';

export function VoiceConsentPage() {
  const { id } = useParams<{ id: string }>();
  const { t, formatDate } = useI18n();
  const recorder = useRecorder({ audioBitsPerSecond: 64000 });

  const [profile, setProfile] = useState<PersonaProfile | null>(null);
  const [profileLoading, setProfileLoading] = useState(true);
  const [profileError, setProfileError] = useState<string | null>(null);

  const [challenge, setChallenge] = useState<VoiceConsentChallenge | null>(null);
  const [challengeLoading, setChallengeLoading] = useState(true);
  const [challengeError, setChallengeError] = useState<string | null>(null);
  const [challengeExpired, setChallengeExpired] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const [submitting, setSubmitting] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [result, setResult] = useState<VoiceConsentVerifyResult | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadProfile = useCallback(async () => {
    if (!id) return;
    setProfileLoading(true);
    setProfileError(null);
    try {
      setProfile(await api.personas.get(id));
    } catch {
      setProfileError(t('errors.notFound'));
    } finally {
      setProfileLoading(false);
    }
  }, [id, t]);

  const loadChallenge = useCallback(async () => {
    if (!id) return;
    setChallengeLoading(true);
    setChallengeError(null);
    setChallengeExpired(false);
    setVerifyError(null);
    setResult(null);
    setNotice(null);
    setNowMs(Date.now());
    recorder.reset();
    setMockConsentDuration(null);
    try {
      const next = await api.personas.consentStart(id);
      setChallenge(next);
      setNowMs(Date.now());
    } catch (err) {
      setChallengeError(errorText(err, t) || t('consent.challengeError'));
    } finally {
      setChallengeLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, t]);

  // Guard against React StrictMode double-effect issuing two concurrent consent challenges
  // (the backend treats each start as a separate challenge creation).
  const initialLoadForRef = useRef<string | null>(null);
  useEffect(() => {
    if (!id) return;
    if (initialLoadForRef.current === id) return;
    initialLoadForRef.current = id;
    void loadProfile();
    void loadChallenge();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => {
    if (recorder.error === 'denied') setVerifyError(t('consent.micDenied'));
    else if (recorder.error === 'unsupported') setVerifyError(t('consent.micUnsupported'));
  }, [recorder.error, t]);

  useEffect(() => {
    if (!challenge) return;
    setNowMs(Date.now());
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [challenge]);

  const expiryMs = challenge ? new Date(challenge.expires_at).getTime() : Number.NaN;
  const secondsLeft = Number.isFinite(expiryMs) ? Math.max(0, Math.ceil((expiryMs - nowMs) / 1000)) : null;
  const isExpired = challengeExpired || (secondsLeft !== null && secondsLeft <= 0);
  const countdown = secondsLeft !== null ? `${Math.floor(secondsLeft / 60)}:${String(secondsLeft % 60).padStart(2, '0')}` : null;

  const pauseOtherAudio = () => {
    document.querySelectorAll<HTMLMediaElement>('audio, video').forEach((element) => {
      if (!element.paused) element.pause();
    });
  };

  const handleStartRecord = async () => {
    setVerifyError(null);
    setNotice(null);
    pauseOtherAudio();
    await recorder.start();
  };

  const handleStopRecord = async () => {
    const capturedMs = recorder.elapsedMs;
    const blob = await recorder.stop();
    if (USE_MOCK) {
      setMockConsentDuration(blob ? capturedMs : null);
    }
  };

  const handleRerecord = () => {
    setVerifyError(null);
    setNotice(null);
    setResult(null);
    recorder.reset();
    if (USE_MOCK) setMockConsentDuration(null);
  };

  const handleSubmit = async () => {
    setVerifyError(null);
    setNotice(null);
    if (!challenge) {
      setChallengeError(t('consent.challengeError'));
      return;
    }
    if (!recorder.blob) {
      setNotice(t('consent.noRecording'));
      return;
    }
    if (!id) return;
    if (isExpired) {
      setVerifyError(t('consent.expiredNotice'));
      return;
    }
    setSubmitting(true);
    try {
      // Prefer 16-bit WAV for the consent ASR bridge; fall back to original WebM/M4A if decoding fails.
      const audioFile = await recordedBlobToWavFile(recorder.blob, 'consent-reading');
      const formData = new FormData();
      formData.append('challenge_id', challenge.challenge_id);
      formData.append('audio_file', audioFile);
      const verified = await api.personas.consentVerify(id, formData);
      setResult(verified);
      setProfile((current) =>
        current
          ? {
              ...current,
              is_voice_consent_verified: verified.is_voice_consent_verified,
              voice_consent_at: verified.voice_consent_at ?? new Date().toISOString(),
            }
          : current,
      );
    } catch (err) {
      if (isApiError(err) && err.code === 'CONSENT_CHALLENGE_INVALID') {
        setChallengeExpired(true);
        setVerifyError(err.message || t('consent.challengeInvalid'));
      } else if (isApiError(err) && err.code === 'CONSENT_VERIFICATION_FAILED') {
        setVerifyError(err.message || t('consent.failDefault'));
      } else {
        setVerifyError(errorText(err, t) || t('consent.failDefault'));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const elapsedSeconds = (recorder.elapsedMs / 1000).toFixed(1);
  const durationSeconds = (recorder.durationMs / 1000).toFixed(1);

  if (profileLoading && !profile) {
    return (
      <div className="mx-auto flex w-full max-w-3xl items-center justify-center px-4 py-24 text-fg-tertiary">
        <Spinner size={22} />
        <span className="ml-2 text-sm">{t('common.loading')}</span>
      </div>
    );
  }

  if (profileError || !profile) {
    return (
      <div className="mx-auto w-full max-w-3xl px-4 py-12 md:px-6">
        <Alert
          variant="error"
          action={
            <Link to="/muse/personas" className="btn btn-secondary btn-sm">
              {t('consent.backPersonas')}
            </Link>
          }
        >
          {profileError ?? t('errors.notFound')}
        </Alert>
      </div>
    );
  }

  const verified = !!result?.is_voice_consent_verified;
  const verifiedAt = result?.voice_consent_at ?? profile.voice_consent_at;
  const currentStep = verified ? 2 : recorder.blob ? 2 : challenge ? 1 : 0;

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-8 md:px-6 md:py-12">
      <Link to="/muse/personas" className="btn btn-ghost -ml-2 min-h-11 px-3 text-sm">
        <ArrowLeft aria-hidden="true" size={16} strokeWidth={1.5} />
        {t('consent.backPersonas')}
      </Link>

      <div className="mt-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">{t('consent.title')}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('consent.subtitle')}</p>
        </div>
        {USE_MOCK ? <span className="chip chip-lavender">{t('common.mockBadge')}</span> : null}
      </div>

      {/* Persona strip */}
      <div className="glass-card mt-5 flex flex-wrap items-center gap-3 rounded-[20px] p-4">
        <div className="relative h-12 w-12 shrink-0 overflow-hidden rounded-xl border border-hairline bg-subtle">
          {profile.portrait_url ? (
            <img src={withMediaToken(profile.portrait_url)} alt={profile.name} className="h-full w-full object-cover" />
          ) : (
            <span className="flex h-full w-full items-center justify-center text-sm text-fg-tertiary">{profile.name.slice(0, 1)}</span>
          )}
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium text-fg">{t('consent.personaLabel', { name: profile.name })}</p>
          <p className="mt-0.5 truncate font-mono text-[11px] text-fg-tertiary">{profile.id}</p>
        </div>
        <span className={cn('chip', profile.is_voice_consent_verified ? 'chip-green' : 'chip-amber')}>
          {profile.is_voice_consent_verified ? (
            <>
              <ShieldCheck aria-hidden="true" size={12} strokeWidth={1.75} />
              {t('consent.verifiedBadge')}
            </>
          ) : (
            <>
              <ShieldAlert aria-hidden="true" size={12} strokeWidth={1.75} />
              {t('consent.unverifiedBadge')}
            </>
          )}
        </span>
      </div>

      <ol className="mt-6 flex items-center gap-1.5 overflow-x-auto no-scrollbar" aria-label="consent steps">
        {[t('consent.stepChallenge'), t('consent.stepRead'), t('consent.stepVerify')].map((label, index) => (
          <li key={label} className="flex shrink-0 items-center gap-1.5">
            <span
              className={cn(
                'inline-flex min-h-8 items-center gap-2 rounded-full border px-3 text-xs',
                index === currentStep && !verified
                  ? 'border-transparent bg-ink text-ink-fg'
                  : index <= currentStep
                    ? 'border-transparent bg-subtle text-fg'
                    : 'border-hairline text-fg-tertiary',
              )}
            >
              <span className="font-mono">{index + 1}</span>
              {label}
            </span>
            {index < 2 ? <span aria-hidden="true" className="h-px w-4 bg-hairline" /> : null}
          </li>
        ))}
      </ol>

      {verified ? (
        <section className="glass-card animate-fade-up mt-5 rounded-[24px] p-6 text-center md:p-8">
          <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-[color-mix(in_srgb,#3fae87_14%,transparent)] text-[#1f7a5c] dark:text-[#7cd9b6]">
            <CheckCircle2 aria-hidden="true" size={30} strokeWidth={1.5} />
          </span>
          <h2 className="mt-4 text-2xl font-medium text-fg">{t('consent.successTitle')}</h2>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-fg-secondary">{t('consent.successDesc')}</p>
          {verifiedAt ? (
            <p className="mt-2 text-xs text-fg-tertiary">{t('consent.verifySuccessAt', { date: formatDate(verifiedAt) })}</p>
          ) : null}
          <div className="mt-6 flex flex-col justify-center gap-2 sm:flex-row">
            <Link to={`/muse?persona=${encodeURIComponent(profile.id)}`} className="btn btn-primary min-h-12 px-6 text-[15px]">
              {t('consent.goStudio')}
            </Link>
            <Link to="/muse/personas" className="btn btn-secondary min-h-12 px-5 text-[15px]">
              {t('consent.backPersonas')}
            </Link>
          </div>
        </section>
      ) : (
        <>
          {/* Challenge sentence */}
          <section className="card-hairline mt-5 rounded-[24px] p-5 md:p-7">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-medium text-fg">{t('consent.challengeTitle')}</h2>
              <button
                type="button"
                onClick={() => void loadChallenge()}
                className="btn btn-secondary btn-sm"
                disabled={challengeLoading || recorder.isRecording || submitting}
              >
                <RefreshCw aria-hidden="true" size={14} strokeWidth={1.5} className={challengeLoading ? 'animate-spin' : undefined} />
                {t('consent.regenerate')}
              </button>
            </div>

            {challengeLoading ? (
              <div className="mt-4 flex items-center gap-2 text-sm text-fg-secondary">
                <Spinner />
                {t('consent.loadingChallenge')}
              </div>
            ) : challengeError ? (
              <Alert
                variant="error"
                className="mt-4"
                action={
                  <button type="button" onClick={() => void loadChallenge()} className="btn btn-secondary btn-sm">
                    {t('consent.retry')}
                  </button>
                }
              >
                {challengeError}
              </Alert>
            ) : challenge ? (
              <>
                <div className="mt-4 flex flex-wrap items-center gap-2">
                  {countdown !== null ? (
                    <span className={cn('chip', isExpired ? 'chip-red' : secondsLeft !== null && secondsLeft <= 60 ? 'chip-amber' : 'chip-neutral')}>
                      {isExpired ? t('consent.expiredBadge') : t('consent.expiresIn', { time: countdown })}
                    </span>
                  ) : null}
                  {USE_MOCK ? <span className="chip chip-lavender">{t('consent.challengeGenerated')}</span> : null}
                </div>
                <blockquote className="mt-3 rounded-2xl border border-hairline bg-subtle px-4 py-5 text-[17px] leading-loose text-fg md:px-6 md:text-xl">
                  <ChallengeSentence text={challenge.challenge_text} />
                </blockquote>
                <p className="mt-3 text-xs leading-relaxed text-fg-tertiary">{t('consent.challengeNote')}</p>
                {isExpired ? (
                  <Alert
                    variant="warning"
                    className="mt-3"
                    action={
                      <button type="button" onClick={() => void loadChallenge()} className="btn btn-secondary btn-sm">
                        <RefreshCw aria-hidden="true" size={14} strokeWidth={1.5} />
                        {t('consent.regenerate')}
                      </button>
                    }
                  >
                    {t('consent.expiredNotice')}
                  </Alert>
                ) : null}
              </>
            ) : null}
          </section>

          {/* Recording */}
          <section className="card-hairline mt-4 rounded-[24px] p-5 md:p-7">
            <h2 className="text-lg font-medium text-fg">{t('consent.recordTitle')}</h2>
            <p className="mt-1.5 text-sm leading-relaxed text-fg-secondary">{t('consent.recordDesc')}</p>

            {verifyError ? <Alert variant="error" title={t('consent.failTitle')} className="mt-4">{verifyError}</Alert> : null}
            {notice ? <Alert variant="info" className="mt-4">{notice}</Alert> : null}

            <div className="mt-4 rounded-2xl border border-hairline px-4 py-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <span
                    aria-hidden="true"
                    className={cn(
                      'flex h-10 w-10 items-center justify-center rounded-full border',
                      recorder.isRecording
                        ? 'border-transparent bg-[color-mix(in_srgb,#d65b52_14%,transparent)] text-[#b83f36] dark:text-[#f29b92]'
                        : 'border-hairline bg-subtle text-fg-secondary',
                    )}
                  >
                    <Mic size={18} strokeWidth={1.5} />
                  </span>
                  <div>
                    <p className="text-sm font-medium text-fg">
                      {recorder.isRecording
                        ? `${t('consent.recordingLabel')} · ${elapsedSeconds}s`
                        : recorder.blob
                          ? t('consent.reviewTitle')
                          : t('consent.recordTitle')}
                    </p>
                    <p className="text-xs text-fg-tertiary">
                      {recorder.blob && !recorder.isRecording ? t('consent.durationLabel', { seconds: durationSeconds }) : t('consent.tipQuiet')}
                    </p>
                  </div>
                </div>

                {recorder.isRecording ? (
                  <button type="button" onClick={() => void handleStopRecord()} className="btn btn-primary min-w-[132px]">
                    <Square aria-hidden="true" size={14} strokeWidth={2} />
                    {t('consent.stopRecord')}
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => (recorder.blob ? handleRerecord() : void handleStartRecord())}
                    className="btn btn-primary min-w-[132px]"
                    disabled={challengeLoading || !!challengeError || submitting || isExpired}
                  >
                    <Mic aria-hidden="true" size={15} strokeWidth={1.5} />
                    {recorder.blob ? t('consent.rerecord') : t('consent.startRecord')}
                  </button>
                )}
              </div>

              <div aria-hidden="true" className="mt-4 flex h-9 items-center gap-1">
                {Array.from({ length: 40 }).map((_, index) => (
                  <span
                    key={index}
                    className={cn('w-1 flex-1 rounded-full bg-[var(--mood-affection)]', recorder.isRecording && 'wave-bar')}
                    style={{
                      height: recorder.isRecording ? `${25 + ((index * 41) % 70)}%` : '18%',
                      animationDelay: `${index * 45}ms`,
                      opacity: recorder.isRecording ? 0.9 : 0.3,
                    }}
                  />
                ))}
              </div>
            </div>

            {recorder.blob && recorder.url && !recorder.isRecording ? (
              <div className="mt-4">
                <AudioWaveform source={recorder.blob} />
                <audio controls src={recorder.url} className="mt-1 h-10 w-full" />
                <button
                  type="button"
                  onClick={() => void handleSubmit()}
                  className="btn btn-primary mt-4 min-h-12 w-full text-[15px]"
                  disabled={submitting || !challenge || isExpired}
                >
                  {submitting ? (
                    <>
                      <Spinner />
                      {t('consent.verifying')}
                    </>
                  ) : (
                    t('consent.submit')
                  )}
                </button>
                <p className="mt-2 text-xs leading-relaxed text-fg-tertiary">{t('consent.submitHint')}</p>
              </div>
            ) : null}

            {USE_MOCK ? <p className="mt-4 text-xs leading-relaxed text-fg-tertiary">{t('consent.mockPassHint')}</p> : null}
            <p className="mt-2 text-xs leading-relaxed text-fg-tertiary">{t('consent.consentNotice')}</p>
          </section>
        </>
      )}
    </div>
  );
}

function ChallengeSentence({ text }: { text: string }) {
  const parts = text.split(/(\d{4})/g);
  return (
    <>
      {parts.map((part, index) =>
        /^\d{4}$/.test(part) ? (
          <span
            key={index}
            className="mx-0.5 inline-flex items-center rounded-xl border border-[color-mix(in_srgb,var(--mood-affection)_45%,transparent)] bg-[color-mix(in_srgb,var(--mood-affection)_16%,transparent)] px-2 py-0.5 align-baseline font-mono text-[1.18em] font-medium tracking-[0.12em] text-fg"
            aria-label={part.split('').join(' ')}
          >
            {part}
          </span>
        ) : (
          <span key={index}>{part}</span>
        ),
      )}
    </>
  );
}
