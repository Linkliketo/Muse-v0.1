import { encodeWavBlob } from './pcm';

function recordedExtension(mime: string): string {
  if (mime.includes('mp4')) return 'm4a';
  if (mime.includes('ogg')) return 'ogg';
  if (mime.includes('wav')) return 'wav';
  return 'webm';
}

/**
 * Persona reference audio must be WAV / MP3 / OGG (contract PersonaProfileCreateRequest).
 * MediaRecorder produces WebM/Opus or MP4/AAC in browsers, so decode and re-encode
 * in-browser as 16-bit PCM WAV before uploading. Falls back to the original blob
 * if Web Audio decoding is unavailable.
 */
export async function recordedBlobToWavFile(blob: Blob, baseName = 'reference-recording'): Promise<File> {
  const AudioCtor: typeof AudioContext | undefined =
    typeof window !== 'undefined'
      ? window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      : undefined;
  if (!AudioCtor) {
    return new File([blob], `${baseName}.${recordedExtension(blob.type)}`, {
      type: blob.type || 'audio/webm',
    });
  }
  let context: AudioContext | null = null;
  try {
    context = new AudioCtor();
    const decoded = await context.decodeAudioData(await blob.arrayBuffer());
    const channels = decoded.numberOfChannels;
    const samples = new Float32Array(decoded.length);
    for (let channel = 0; channel < channels; channel += 1) {
      const data = decoded.getChannelData(channel);
      for (let i = 0; i < data.length; i += 1) {
        samples[i] += data[i] / channels;
      }
    }
    const wav = encodeWavBlob(samples, decoded.sampleRate);
    return new File([wav], `${baseName}.wav`, { type: 'audio/wav' });
  } catch {
    return new File([blob], `${baseName}.${recordedExtension(blob.type)}`, {
      type: blob.type || 'audio/webm',
    });
  } finally {
    if (context) await context.close().catch(() => undefined);
  }
}
