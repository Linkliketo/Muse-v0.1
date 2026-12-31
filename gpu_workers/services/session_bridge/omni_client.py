"""Client/orchestrator for OpenBMB llama-omni-server (127.0.0.1:18090)."""
from __future__ import annotations

import json
import logging
import shutil
import time
from pathlib import Path

import httpx

logger = logging.getLogger("muse.bridge.omni")


class OmniError(RuntimeError):
    pass


class OmniClient:
    """Blocking client; call only from a worker thread (never on the event loop)."""

    def __init__(self, base_url: str, output_dir: Path, timeout: float = 600.0):
        self.base_url = base_url.rstrip("/")
        self.output_dir = Path(output_dir)
        self.timeout = timeout
        self._client = httpx.Client(base_url=self.base_url, trust_env=False, timeout=httpx.Timeout(connect=5.0, read=timeout, write=30.0, pool=5.0))
        self.next_cnt = 1
        self.round_idx = 0
        self.omni_ready = False
        self.active_session_id: str | None = None
        self.active_context_key: str | None = None

    def close(self) -> None:
        try:
            self._client.close()
        except Exception:
            pass

    def health(self) -> bool:
        try:
            r = self._client.get("/health", timeout=5.0)
            return r.status_code == 200
        except Exception:
            return False

    def init_context(self, ref_audio_path: Path) -> None:
        """Create a fresh omni context for a session and prefill system prompt with ref voice."""
        payload = {
            "media_type": 1,
            "use_tts": True,
            "duplex_mode": False,
            "tts_gpu_layers": 99,
            "token2wav_device": "gpu:0",
            "output_dir": str(self.output_dir),
            "voice_audio": str(ref_audio_path),
        }
        r = self._client.post("/v1/stream/omni_init", json=payload)
        if r.status_code != 200:
            raise OmniError(f"omni_init failed HTTP {r.status_code}: {r.text[:300]}")
        # Legacy server-omni does not prefill index=0 internally; do it with the ref audio.
        r = self._client.post(
            "/v1/stream/prefill",
            json={"audio_path_prefix": str(ref_audio_path), "img_path_prefix": "", "cnt": 0, "text": ""},
        )
        if r.status_code != 200:
            raise OmniError(f"omni prefill(cnt=0, ref_audio) failed HTTP {r.status_code}: {r.text[:300]}")
        self.next_cnt = 1
        self.round_idx = 0
        self.omni_ready = True
        logger.info("omni context initialized with ref audio %s", ref_audio_path)

    def prefill_audio(self, wav_path: Path, text: str = "") -> None:
        r = self._client.post(
            "/v1/stream/prefill",
            json={"audio_path_prefix": str(wav_path), "img_path_prefix": "", "cnt": self.next_cnt, "text": text},
        )
        if r.status_code != 200:
            raise OmniError(f"omni prefill(cnt={self.next_cnt}) failed HTTP {r.status_code}: {r.text[:300]}")
        self.next_cnt += 1

    def _clean_turn_outputs(self) -> None:
        """Remove previous turn wav/flag files (keep directories so the TTS thread can keep writing)."""
        for tts_dir in self.output_dir.glob("round_*/tts_wav"):
            for pat in ("wav_*.wav", "generation_done.flag", "audio_tokens_chunk_*"):
                for f in tts_dir.glob(pat):
                    try:
                        f.unlink()
                    except OSError:
                        pass

    def decode(self, debug_dir: Path) -> str:
        """Run stream_decode SSE, return concatenated read-only text; wavs are written to output_dir/round_XXX."""
        return self.decode_stream(debug_dir)

    def decode_stream(self, debug_dir: Path, on_text=None) -> str:
        """Run stream_decode SSE; call on_text(content) as tokens arrive (for streaming WS text deltas)."""
        debug_dir.mkdir(parents=True, exist_ok=True)
        self._clean_turn_outputs()
        text_parts: list[str] = []
        payload = {"debug_dir": str(debug_dir), "stream": True, "round_idx": self.round_idx}
        with self._client.stream("POST", "/v1/stream/decode", json=payload) as resp:
            if resp.status_code != 200:
                body = resp.read().decode("utf-8", errors="replace")[:300]
                raise OmniError(f"omni decode failed HTTP {resp.status_code}: {body}")
            for line in resp.iter_lines():
                if not line:
                    continue
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    ev = json.loads(data)
                except json.JSONDecodeError:
                    continue
                content = ev.get("content") or ""
                if content:
                    text_parts.append(content)
                    if on_text is not None:
                        try:
                            on_text(content)
                        except Exception:
                            pass
                if ev.get("stop"):
                    break
        return "".join(text_parts)

    def turn_round_dir(self) -> Path:
        return self.output_dir / f"round_{self.round_idx:03d}" / "tts_wav"

    def wait_for_tts(self, timeout: float = 180.0) -> list[Path]:
        """Wait for the new generation_done.flag (any round_XXX dir) and return ordered wav paths."""
        deadline = time.time() + timeout
        found_dir: Path | None = None
        while time.time() < deadline:
            flags = [p for p in self.output_dir.glob("round_*/tts_wav/generation_done.flag") if p.is_file()]
            if flags:
                flags.sort(key=lambda p: p.stat().st_mtime, reverse=True)
                found_dir = flags[0].parent
                break
            time.sleep(0.25)
        if found_dir is None:
            raise OmniError(f"timed out waiting for TTS output under {self.output_dir}")

        def _idx(p: Path) -> int:
            try:
                return int(p.stem.split("_")[-1])
            except ValueError:
                return 0

        wavs = sorted([p for p in found_dir.glob("wav_*.wav") if p.stat().st_size > 44], key=_idx)
        if not wavs:
            raise OmniError(f"no TTS wav files produced in {found_dir}")
        return wavs

    def finish_turn(self) -> None:
        self.round_idx += 1
