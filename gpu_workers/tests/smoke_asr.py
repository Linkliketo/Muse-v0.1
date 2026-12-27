"""Live smoke test for the M1 consent ASR service (run from gpu_workers/)."""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

import httpx

CHALLENGE = "我同意使用我的声音进行科研预览，授权编号是 4827。"
DEFAULT_SAMPLES = Path(__file__).resolve().parents[1] / "tmp" / "m1_samples"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18091")
    parser.add_argument("--samples-dir", type=Path, default=DEFAULT_SAMPLES)
    args = parser.parse_args()

    failures: list[str] = []
    results: dict = {}

    with httpx.Client(base_url=args.base_url, timeout=120.0) as client:
        health = client.get("/health/ready")
        results["health_status"] = health.status_code
        results["health"] = health.json()
        if health.status_code != 200 or not results["health"].get("ready"):
            failures.append(f"health not ready: {health.status_code} {health.text}")

        def post_multipart(name: str, expect_matched: bool, expect_digits: str) -> None:
            wav_path = args.samples_dir / name
            if not wav_path.is_file():
                failures.append(f"missing sample: {wav_path}")
                return
            with wav_path.open("rb") as f:
                resp = client.post(
                    "/v1/verify-consent",
                    data={"challenge_text": CHALLENGE, "language": "zh"},
                    files={"audio": (name, f, "audio/wav")},
                )
            body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else resp.text
            results[name] = {"status": resp.status_code, "body": body}
            if resp.status_code != 200:
                failures.append(f"{name}: HTTP {resp.status_code}")
                return
            if body.get("matched") is not expect_matched:
                failures.append(f"{name}: matched={body.get('matched')} expected {expect_matched}")
            if body.get("digits_found") != expect_digits:
                failures.append(f"{name}: digits_found={body.get('digits_found')} expected {expect_digits!r}")

        post_multipart("consent_ok.wav", True, "4827")
        post_multipart("consent_wrong_digits.wav", False, "9153")
        post_multipart("consent_no_digits.wav", False, "")

        # Contract: silence/noise returns 200 with empty transcript and matched=false
        import wave

        silence_path = args.samples_dir / "silence_1s.wav"
        if not silence_path.exists():
            with wave.open(str(silence_path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(16000)
                w.writeframes(b"\x00\x00" * 16000)
        with silence_path.open("rb") as f:
            resp = client.post(
                "/v1/verify-consent",
                data={"challenge_text": CHALLENGE, "language": "zh"},
                files={"audio": ("silence_1s.wav", f, "audio/wav")},
            )
        body = resp.json()
        results["silence_1s.wav"] = {"status": resp.status_code, "body": body}
        if resp.status_code != 200 or body.get("matched") is not False:
            failures.append(f"silence: HTTP {resp.status_code} body={body}")

        ok_path = args.samples_dir / "consent_ok.wav"
        if ok_path.is_file():
            payload = {
                "audio_base64": base64.b64encode(ok_path.read_bytes()).decode("ascii"),
                "challenge_text": CHALLENGE,
                "language": "zh",
            }
            resp = client.post("/v1/verify-consent", json=payload)
            body = resp.json()
            results["json_base64_ok"] = {"status": resp.status_code, "body": body}
            if resp.status_code != 200 or body.get("matched") is not True:
                failures.append(f"json base64 ok: HTTP {resp.status_code} matched={body.get('matched')}")

    print(json.dumps({"base_url": args.base_url, "failures": failures, "results": results}, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
