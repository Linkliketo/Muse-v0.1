import { useCallback, useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  AudioLines,
  CheckCircle2,
  ImagePlus,
  Mic,
  Plus,
  RefreshCw,
  ShieldAlert,
  Square,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { Modal } from '../components/ui/Modal';
import { Spinner } from '../components/ui/Spinner';
import { AudioWaveform } from '../components/AudioWaveform';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { withMediaToken } from '../lib/api/client';
import { errorText } from '../lib/api/errorText';
import { isApiError } from '../lib/api/errors';
import type { PersonaProfile } from '../lib/api/types';
import { useI18n } from '../lib/i18n/I18nContext';
import { useRecorder } from '../lib/hooks/useRecorder';
import { useObjectUrl } from '../lib/hooks/useObjectUrl';
import { useAudioDuration } from '../lib/hooks/useAudioDuration';
import { recordedBlobToWavFile } from '../lib/media/audioConvert';
import { cn } from '../lib/cn';

const PORTRAIT_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp']);
const PORTRAIT_EXTENSIONS = /\.(jpe?g|png|webp)$/i;
const AUDIO_EXTENSIONS = /\.(wav|mp3|ogg)$/i;
const AUDIO_MIME_TYPES = new Set([
  'audio/wav',
  'audio/x-wav',
  'audio/wave',
  'audio/mpeg',
  'audio/mp3',
  'audio/ogg',
  'application/ogg',
]);
const MAX_PORTRAIT_BYTES = 10 * 1024 * 1024;
const MAX_AUDIO_BYTES = 15 * 1024 * 1024;

function isAllowedPortrait(file: File): boolean {
  return PORTRAIT_TYPES.has(file.type) || (file.type === '' && PORTRAIT_EXTENSIONS.test(file.name));
}

function isAllowedAudio(file: File): boolean {
  return AUDIO_MIME_TYPES.has(file.type) || AUDIO_EXTENSIONS.test(file.name);
}

function recordedExtension(mime: string): string {
  if (mime.includes('mp4')) return 'm4a';
  if (mime.includes('ogg')) return 'ogg';
  if (mime.includes('wav')) return 'wav';
  return 'webm';
}

export function PersonasPage() {
  const { t, formatDate } = useI18n();
  const [profiles, setProfiles] = useState<PersonaProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [listNotice, setListNotice] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<PersonaProfile | null>(null);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setProfiles(await api.personas.list());
      setLoading(false);
    } catch {
      setError(t('errors.network'));
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleCreated = (profile: PersonaProfile) => {
    setProfiles((current) => [profile, ...current]);
    setFormOpen(false);
    setListNotice(t('personas.created'));
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.personas.remove(deleteTarget.id);
      setProfiles((current) => current.filter((item) => item.id !== deleteTarget.id));
      setListNotice(t('personas.deleted'));
      setDeleteTarget(null);
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-8 md:px-6 md:py-12">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">{t('personas.title')}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('personas.subtitle')}</p>
        </div>
        <div className="flex items-center gap-2">
          {USE_MOCK ? <span className="chip chip-lavender">{t('common.mockBadge')}</span> : null}
          <button
            type="button"
            onClick={() => {
              setFormOpen((open) => !open);
              setListNotice(null);
            }}
            className="btn btn-primary"
            aria-expanded={formOpen}
          >
            {formOpen ? <X aria-hidden="true" size={16} strokeWidth={1.5} /> : <Plus aria-hidden="true" size={16} strokeWidth={1.5} />}
            {formOpen ? t('personas.cancel') : t('personas.newTitle')}
          </button>
        </div>
      </div>

      {USE_MOCK ? (
        <Alert variant="info" className="mb-5">
          {t('personas.mockHint')}
        </Alert>
      ) : null}

      {formOpen ? (
        <PersonaForm onCancel={() => setFormOpen(false)} onCreated={handleCreated} />
      ) : null}

      {listNotice ? (
        <Alert variant="success" className="mb-5 mt-2">
          {listNotice}
        </Alert>
      ) : null}

      {error ? (
        <Alert
          variant="error"
          className="mb-5"
          action={
            <button type="button" onClick={() => void load()} className="btn btn-secondary btn-sm">
              <RefreshCw aria-hidden="true" size={14} strokeWidth={1.5} />
              {t('common.retry')}
            </button>
          }
        >
          {error}
        </Alert>
      ) : null}

      <section className={cn(formOpen && 'mt-8')}>
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-xl font-medium text-fg">{t('personas.listTitle')}</h2>
          {loading ? <Spinner className="text-fg-tertiary" /> : null}
        </div>

        {!loading && profiles.length === 0 ? (
          <div className="card-hairline flex flex-col items-start gap-3 rounded-[24px] p-6 md:p-8">
            <span className="flex h-12 w-12 items-center justify-center rounded-full border border-hairline bg-subtle text-fg-secondary">
              <AudioLines aria-hidden="true" size={22} strokeWidth={1.5} />
            </span>
            <h3 className="text-lg font-medium text-fg">{t('personas.listEmpty')}</h3>
            <p className="max-w-lg text-sm leading-relaxed text-fg-secondary">{t('personas.listEmptyDesc')}</p>
            <button type="button" onClick={() => setFormOpen(true)} className="btn btn-primary mt-1">
              <Plus aria-hidden="true" size={16} strokeWidth={1.5} />
              {t('personas.newTitle')}
            </button>
          </div>
        ) : null}

        {profiles.length > 0 ? (
          <div className="grid gap-4 md:grid-cols-2">
            {profiles.map((profile) => (
              <PersonaCard key={profile.id} profile={profile} formatDate={formatDate} onDelete={() => setDeleteTarget(profile)} />
            ))}
          </div>
        ) : null}
      </section>

      <Modal
        open={!!deleteTarget}
        onClose={() => {
          if (!deleting) setDeleteTarget(null);
        }}
        title={t('personas.deleteConfirmTitle')}
        description={t('personas.deleteConfirmDesc')}
        footer={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => setDeleteTarget(null)} disabled={deleting}>
              {t('common.cancel')}
            </button>
            <button type="button" className="btn btn-danger" onClick={() => void handleDelete()} disabled={deleting}>
              {deleting ? (
                <>
                  <Spinner />
                  {t('common.loading')}
                </>
              ) : (
                <>
                  <Trash2 aria-hidden="true" size={15} strokeWidth={1.5} />
                  {t('common.delete')}
                </>
              )}
            </button>
          </>
        }
      >
        {deleteTarget ? (
          <p className="text-sm text-fg-secondary">
            {deleteTarget.name} · {formatDate(deleteTarget.created_at ?? new Date())}
          </p>
        ) : null}
      </Modal>
    </div>
  );
}

function PersonaCard({
  profile,
  formatDate,
  onDelete,
}: {
  profile: PersonaProfile;
  formatDate: (value: string | number | Date) => string;
  onDelete: () => void;
}) {
  const { t } = useI18n();
  const verified = profile.is_voice_consent_verified;
  const [imageBroken, setImageBroken] = useState(false);

  return (
    <article className="card-hairline flex flex-col rounded-[20px] p-4 md:p-5">
      <div className="flex gap-4">
        <div className="relative h-[88px] w-[88px] shrink-0 overflow-hidden rounded-2xl border border-hairline bg-subtle">
          <span
            aria-hidden="true"
            className="absolute inset-0 flex items-center justify-center text-2xl font-medium text-fg-tertiary"
            style={{ background: 'linear-gradient(140deg, #F2AFCB 0%, #FCE5EF 100%)' }}
          >
            {profile.name.slice(0, 1)}
          </span>
          {profile.portrait_url && !imageBroken ? (
            <img
              src={withMediaToken(profile.portrait_url)}
              alt={t('personas.portraitAlt', { name: profile.name })}
              className="relative z-10 h-full w-full object-cover"
              onError={() => setImageBroken(true)}
            />
          ) : null}
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="truncate text-base font-medium text-fg">{profile.name}</h3>
            {verified ? (
              <span className="chip chip-green">
                <CheckCircle2 aria-hidden="true" size={12} strokeWidth={1.75} />
                {t('personas.verified')}
              </span>
            ) : (
              <span className="chip chip-amber">
                <ShieldAlert aria-hidden="true" size={12} strokeWidth={1.75} />
                {t('personas.unverified')}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-fg-tertiary">
            {verified && profile.voice_consent_at
              ? t('personas.consentVerifiedAt', { date: formatDate(profile.voice_consent_at) })
              : formatDate(profile.created_at ?? new Date())}
          </p>
          <p className="mt-2 text-xs leading-relaxed text-fg-secondary">
            {verified ? t('personas.verifiedHint') : t('personas.unverifiedHint')}
          </p>
        </div>
      </div>

      {profile.ref_audio_url ? (
        <audio controls preload="none" src={withMediaToken(profile.ref_audio_url)} className="mt-3 h-10 w-full" />
      ) : (
        <p className="mt-3 text-[11px] text-fg-tertiary">{t('personas.previewUnavailable')}</p>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        {verified ? (
          <Link to={`/muse?persona=${encodeURIComponent(profile.id)}`} className="btn btn-primary btn-sm">
            {t('personas.toStudio')}
          </Link>
        ) : (
          <Link to={`/muse/personas/${encodeURIComponent(profile.id)}/consent`} className="btn btn-primary btn-sm">
            {t('personas.verifyNow')}
          </Link>
        )}
        {verified ? (
          <Link to={`/muse/personas/${encodeURIComponent(profile.id)}/consent`} className="btn btn-secondary btn-sm">
            {t('personas.reverify')}
          </Link>
        ) : null}
        <button type="button" onClick={onDelete} className="btn btn-ghost btn-sm ml-auto text-fg-tertiary hover:text-fg">
          <Trash2 aria-hidden="true" size={14} strokeWidth={1.5} />
          {t('personas.delete')}
        </button>
      </div>
    </article>
  );
}

function PersonaForm({
  onCancel,
  onCreated,
}: {
  onCancel: () => void;
  onCreated: (profile: PersonaProfile) => void;
}) {
  const { t } = useI18n();
  const [name, setName] = useState('');
  const [portraitFile, setPortraitFile] = useState<File | null>(null);
  const [audioBlob, setAudioBlob] = useState<Blob | null>(null);
  const [audioName, setAudioName] = useState('');
  const [audioMode, setAudioMode] = useState<'upload' | 'record'>('upload');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const portraitInputRef = useRef<HTMLInputElement>(null);
  const audioInputRef = useRef<HTMLInputElement>(null);
  const recorder = useRecorder({ audioBitsPerSecond: 64000 });

  const portraitPreviewUrl = useObjectUrl(portraitFile);
  const audioPreviewUrl = useObjectUrl(audioBlob);
  const decodedDuration = useAudioDuration(audioBlob);
  const knownDurationSeconds =
    decodedDuration ?? (audioMode === 'record' && recorder.durationMs > 0 ? recorder.durationMs / 1000 : null);

  useEffect(() => {
    if (recorder.blob) {
      setAudioBlob(recorder.blob);
      setAudioName(`reference-recording.${recordedExtension(recorder.blob.type || 'audio/webm')}`);
    }
  }, [recorder.blob]);

  useEffect(() => {
    if (recorder.error === 'denied') setError(t('personas.micDenied'));
    else if (recorder.error === 'unsupported') setError(t('personas.micUnsupported'));
  }, [recorder.error, t]);

  const handlePortraitChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    event.target.value = '';
    if (!file) return;
    if (!isAllowedPortrait(file)) {
      setError(t('personas.errorPortraitType'));
      return;
    }
    if (file.size > MAX_PORTRAIT_BYTES) {
      setError(t('personas.errorFileTooLargePortrait'));
      return;
    }
    setError(null);
    setPortraitFile(file);
  };

  const handleAudioChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    event.target.value = '';
    if (!file) return;
    if (!isAllowedAudio(file)) {
      setError(t('personas.errorAudioType'));
      return;
    }
    if (file.size > MAX_AUDIO_BYTES) {
      setError(t('personas.errorFileTooLargeAudio'));
      return;
    }
    setError(null);
    setAudioBlob(file);
    setAudioName(file.name);
  };

  const handleModeChange = (mode: 'upload' | 'record') => {
    setAudioMode(mode);
    setAudioBlob(null);
    setAudioName('');
    recorder.reset();
    setError(null);
  };

  const handleStartRecording = async () => {
    setError(null);
    setAudioBlob(null);
    setAudioName('');
    await recorder.start();
  };

  const handleStopRecording = async () => {
    await recorder.stop();
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError(t('personas.missingName'));
      return;
    }
    if (!portraitFile) {
      setError(t('personas.missingPortrait'));
      return;
    }
    if (!audioBlob) {
      setError(t('personas.missingAudio'));
      return;
    }
    if (audioBlob.size > MAX_AUDIO_BYTES) {
      setError(t('personas.errorFileTooLargeAudio'));
      return;
    }
    setSubmitting(true);
    try {
      // Contract requires WAV / MP3 / OGG for ref_audio_file; recordings are converted to WAV in-browser.
      const audioFile =
        audioMode === 'record'
          ? await recordedBlobToWavFile(audioBlob, 'reference-recording')
          : new File([audioBlob], audioName || 'reference-recording.wav', {
              type: audioBlob.type || (audioName.toLowerCase().endsWith('.wav') ? 'audio/wav' : 'application/octet-stream'),
            });
      const profile = await api.personas.create({
        name: name.trim(),
        portrait_file: portraitFile,
        ref_audio_file: audioFile,
      });
      onCreated(profile);
    } catch (err) {
      if (isApiError(err) && err.code === 'VALIDATION_ERROR') setError(t('personas.errorValidation'));
      else setError(errorText(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  const elapsedSeconds = (recorder.elapsedMs / 1000).toFixed(1);
  const durationSeconds = (recorder.durationMs / 1000).toFixed(1);

  return (
    <section className="glass-card animate-fade-up rounded-[24px] p-5 md:p-7">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-medium text-fg">{t('personas.newTitle')}</h2>
          <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-fg-secondary">{t('personas.newDesc')}</p>
        </div>
        <button type="button" onClick={onCancel} aria-label={t('common.close')} className="btn btn-ghost btn-icon -mr-1 -mt-1 shrink-0">
          <X aria-hidden="true" size={18} strokeWidth={1.5} />
        </button>
      </div>

      <form onSubmit={handleSubmit} className="mt-6 space-y-6" noValidate>
        <div>
          <label htmlFor="persona-name" className="field-label">
            {t('personas.nameLabel')}
          </label>
          <input
            id="persona-name"
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder={t('personas.namePlaceholder')}
            className="field"
            maxLength={40}
            disabled={submitting}
          />
        </div>

        <div className="grid gap-6 md:grid-cols-2">
          {/* Portrait */}
          <div>
            <p className="field-label">{t('personas.portraitLabel')}</p>
            <div className="flex items-start gap-4">
              <div className="relative h-28 w-28 shrink-0 overflow-hidden rounded-2xl border border-hairline bg-subtle">
                {portraitPreviewUrl ? (
                  <img src={portraitPreviewUrl} alt={t('personas.portraitLabel')} className="h-full w-full object-cover" />
                ) : (
                  <span className="flex h-full w-full items-center justify-center text-fg-tertiary">
                    <ImagePlus aria-hidden="true" size={24} strokeWidth={1.5} />
                  </span>
                )}
              </div>
              <div className="min-w-0 flex-1 space-y-2">
                <input
                  ref={portraitInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  className="hidden"
                  onChange={handlePortraitChange}
                />
                <button
                  type="button"
                  onClick={() => portraitInputRef.current?.click()}
                  className="btn btn-secondary btn-sm"
                  disabled={submitting}
                >
                  <Upload aria-hidden="true" size={14} strokeWidth={1.5} />
                  {t('personas.choosePortrait')}
                </button>
                {portraitFile ? (
                  <p className="truncate text-xs text-fg-secondary">{portraitFile.name}</p>
                ) : null}
                <p className="text-xs leading-relaxed text-fg-tertiary">{t('personas.portraitHint')}</p>
              </div>
            </div>
          </div>

          {/* Reference audio */}
          <div>
            <p className="field-label">{t('personas.audioLabel')}</p>
            <div className="mb-2 inline-flex rounded-full bg-subtle p-1">
              <button
                type="button"
                onClick={() => handleModeChange('upload')}
                aria-pressed={audioMode === 'upload'}
                className={cn(
                  'inline-flex min-h-11 items-center gap-1.5 rounded-full px-3 text-xs font-medium transition-colors',
                  audioMode === 'upload' ? 'bg-[var(--bg-surface-solid)] text-fg' : 'text-fg-secondary',
                )}
                disabled={submitting}
              >
                <Upload aria-hidden="true" size={13} strokeWidth={1.5} />
                {t('personas.uploadMode')}
              </button>
              <button
                type="button"
                onClick={() => handleModeChange('record')}
                aria-pressed={audioMode === 'record'}
                className={cn(
                  'inline-flex min-h-11 items-center gap-1.5 rounded-full px-3 text-xs font-medium transition-colors',
                  audioMode === 'record' ? 'bg-[var(--bg-surface-solid)] text-fg' : 'text-fg-secondary',
                )}
                disabled={submitting}
              >
                <Mic aria-hidden="true" size={13} strokeWidth={1.5} />
                {t('personas.recordMode')}
              </button>
            </div>

            {audioMode === 'upload' ? (
              <div className="space-y-2">
                <input ref={audioInputRef} type="file" accept="audio/*,.wav,.mp3,.ogg" className="hidden" onChange={handleAudioChange} />
                <button
                  type="button"
                  onClick={() => audioInputRef.current?.click()}
                  className="btn btn-secondary btn-sm"
                  disabled={submitting}
                >
                  <Upload aria-hidden="true" size={14} strokeWidth={1.5} />
                  {t('personas.chooseAudio')}
                </button>
                {audioName && audioMode === 'upload' ? (
                  <p className="truncate text-xs text-fg-secondary">{audioName}</p>
                ) : null}
              </div>
            ) : (
              <div className="space-y-2">
                {!recorder.isRecording ? (
                  <button type="button" onClick={() => void handleStartRecording()} className="btn btn-secondary btn-sm" disabled={submitting}>
                    <Mic aria-hidden="true" size={14} strokeWidth={1.5} />
                    {recorder.blob ? t('personas.reRecord') : t('personas.recordStart')}
                  </button>
                ) : (
                  <button type="button" onClick={() => void handleStopRecording()} className="btn btn-primary btn-sm">
                    <Square aria-hidden="true" size={13} strokeWidth={2} />
                    {t('personas.recordStop')} · {elapsedSeconds}s
                  </button>
                )}
                <p className="text-xs text-fg-tertiary">
                  {recorder.isRecording ? t('personas.recording') : t('personas.recordingHint')}
                </p>
                <div aria-hidden="true" className="flex h-8 items-center gap-1">
                  {Array.from({ length: 28 }).map((_, index) => (
                    <span
                      key={index}
                      className={cn('w-1 flex-1 rounded-full bg-[var(--mood-affection)]', recorder.isRecording && 'wave-bar')}
                      style={{
                        height: recorder.isRecording ? `${30 + ((index * 37) % 60)}%` : '22%',
                        animationDelay: `${index * 50}ms`,
                        opacity: recorder.isRecording ? 0.9 : 0.35,
                      }}
                    />
                  ))}
                </div>
              </div>
            )}

            <div className="mt-3 rounded-2xl border border-hairline px-3 py-2.5">
              {audioBlob ? (
                <>
                  <p className="text-xs font-medium text-fg-secondary">
                    {t('personas.audioReady')} · {recorder.durationMs > 0 && audioMode === 'record' ? t('personas.durationLabel', { seconds: durationSeconds }) : audioName}
                  </p>
                  <AudioWaveform source={audioBlob} className="mt-1" />
                  {knownDurationSeconds !== null ? (
                    <p
                      className={cn(
                        'text-xs',
                        knownDurationSeconds >= 3 && knownDurationSeconds <= 15
                          ? 'text-fg-tertiary'
                          : 'text-[#8f5c12] dark:text-[#f2c58f]',
                      )}
                    >
                      {knownDurationSeconds >= 3 && knownDurationSeconds <= 15
                        ? t('personas.durationOk', { seconds: knownDurationSeconds.toFixed(1) })
                        : t('personas.durationOutOfRange', { seconds: knownDurationSeconds.toFixed(1) })}
                    </p>
                  ) : null}
                  {audioPreviewUrl ? <audio controls src={audioPreviewUrl} className="mt-1 h-10 w-full" /> : null}
                </>
              ) : (
                <p className="text-xs leading-relaxed text-fg-tertiary">{t('personas.waveformPlaceholder')}</p>
              )}
            </div>
            <p className="mt-2 text-xs leading-relaxed text-fg-tertiary">{t('personas.audioHint')}</p>
          </div>
        </div>

        {error ? <Alert variant="error">{error}</Alert> : null}

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={onCancel} className="btn btn-secondary" disabled={submitting}>
            {t('common.cancel')}
          </button>
          <button
            type="submit"
            className="btn btn-primary min-h-12 px-6 text-[15px]"
            disabled={submitting || recorder.isRecording}
          >
            {submitting ? (
              <>
                <Spinner />
                {t('personas.creating')}
              </>
            ) : (
              t('personas.submit')
            )}
          </button>
        </div>
      </form>
    </section>
  );
}
