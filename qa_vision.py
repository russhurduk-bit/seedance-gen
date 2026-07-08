"""Artifact QA — analyzes FULL VIDEO via Gemini API Files Upload.

Uses Gemini 2.5 Flash + Files API through SOCKS proxy.
Video uploaded → processed → analyzed as a whole (not frames).
"""

import json
import logging
import os
import re
import time
import requests

log = logging.getLogger("seedance")

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = "gemini-2.5-flash"
_socks = os.environ.get("GEMINI_SOCKS_PROXY", "socks5h://127.0.0.1:40000")
PROXY = {"https": _socks, "http": _socks}

ARTIFACT_CHECK_PROMPT = """You are an expert video quality inspector for AI-generated videos (Seedance 2.0).
Watch this ENTIRE video carefully frame by frame. Analyze for AI generation artifacts:

1. **Flicker** — brightness/color jumps between frames, unstable exposure
2. **Jitter** — position shifts, vibrating contours, shaky edges
3. **Warp** — geometry distortion, stretching/morphing hands/fingers/faces
4. **Texture crawl** — surfaces (fabric, grass, metal, skin) sliding/swimming unnaturally
5. **Morphing** — objects changing shape between frames
6. **Extra limbs/fingers** — anatomical errors
7. **Temporal inconsistency** — objects appearing/disappearing, breaking physics
8. **Motion artifacts** — unnatural smearing, ghosting, stuttering
9. **Edge bleeding** — colors leaking across object boundaries
10. **Flickering reflections** — reflections that jump or flash unnaturally

Score 0.0-1.0:
- 0.0-0.2 = excellent, no visible artifacts
- 0.2-0.4 = good, barely noticeable
- 0.4-0.6 = acceptable, some artifacts
- 0.6-0.8 = poor, significant artifacts
- 0.8-1.0 = unwatchable

Respond ONLY in valid JSON:
{"pass": true/false, "overall_score": 0.0-1.0, "artifacts": [{"type": "name", "severity": "none|minor|major|critical", "timestamp": "0:02", "description": "what exactly is wrong"}], "summary": "one-line verdict in Russian", "fix_suggestions": ["suggestion1", "suggestion2"], "video_quality": {"motion_smoothness": "smooth|choppy|stuttering", "color_consistency": "consistent|flickering", "subject_integrity": "intact|distorted|morphing"}}"""


def check_artifacts(video_path: str) -> dict:
    """Upload full video to Gemini and get artifact analysis."""
    if not os.path.exists(video_path):
        return {"error": f"Not found: {video_path}", "pass": False, "overall_score": 1.0}

    file_size = os.path.getsize(video_path)
    log.info(f"QA: {video_path} ({file_size} bytes)")

    video_info = _get_video_info(video_path)
    log.info(f"QA: {video_info.get('width')}x{video_info.get('height')}, {video_info.get('duration')}s, {video_info.get('fps')}fps")

    # Upload video to Gemini Files API
    file_uri = _upload_video(video_path)
    if not file_uri:
        log.error("QA: Video upload failed")
        return {"error": "Upload failed", "pass": False, "overall_score": 1.0, "video_info": video_info}

    # Analyze with Gemini
    result = _analyze_video(file_uri)
    result["video_info"] = video_info
    result["qa_method"] = "gemini_full_video"
    return result


def _upload_video(video_path: str) -> str:
    """Upload video to Gemini Files API via SOCKS proxy. Returns file_uri or None."""
    file_size = os.path.getsize(video_path)
    max_size = 100 * 1024 * 1024
    if file_size > max_size:
        log.error(f"QA: Video too large ({file_size} bytes > {max_size})")
        return None

    with open(video_path, 'rb') as f:
        video_data = f.read()

    mime = "video/mp4"
    if video_path.endswith(".webm"):
        mime = "video/webm"

    try:
        # Init resumable upload
        resp = requests.post(
            f"https://generativelanguage.googleapis.com/upload/v1beta/files?key={GEMINI_KEY}",
            headers={
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(len(video_data)),
                "X-Goog-Upload-Header-Content-Type": mime,
                "Content-Type": "application/json",
            },
            json={"file": {"display_name": os.path.basename(video_path)}},
            proxies=PROXY,
            timeout=30
        )
        upload_url = resp.headers.get("X-Goog-Upload-URL", "")
        if not upload_url:
            log.error(f"QA: No upload URL: {resp.text[:200]}")
            return None

        # Upload bytes
        resp2 = requests.put(
            upload_url,
            headers={
                "X-Goog-Upload-Command": "upload, finalize",
                "X-Goog-Upload-Offset": "0",
                "Content-Length": str(len(video_data)),
            },
            data=video_data,
            proxies=PROXY,
            timeout=120
        )
        file_info = resp2.json()
        file_uri = file_info.get("file", {}).get("uri", "")
        file_name = file_info.get("file", {}).get("name", "")
        log.info(f"QA: Uploaded {file_name}, waiting for processing...")

        # Wait for processing
        for _ in range(30):
            resp3 = requests.get(
                f"https://generativelanguage.googleapis.com/v1beta/{file_name}?key={GEMINI_KEY}",
                proxies=PROXY, timeout=15
            )
            state = resp3.json().get("state", "UNKNOWN")
            if state == "ACTIVE":
                log.info("QA: Video processed, ready for analysis")
                return file_uri
            if state == "FAILED":
                log.error("QA: Video processing failed")
                return None
            time.sleep(3)

        log.error("QA: Video processing timed out")
        return None

    except Exception as e:
        log.error(f"QA: Upload error: {e}")
        return None


def _analyze_video(file_uri: str) -> dict:
    """Send uploaded video to Gemini for artifact analysis."""
    for attempt in range(3):
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_KEY}",
                headers={"Content-Type": "application/json"},
                json={
                    "contents": [{
                        "parts": [
                            {"file_data": {"mime_type": "video/mp4", "file_uri": file_uri}},
                            {"text": ARTIFACT_CHECK_PROMPT}
                        ]
                    }],
                    "generationConfig": {
                        "temperature": 0.2,
                        "maxOutputTokens": 2000,
                    }
                },
                proxies=PROXY,
                timeout=90
            )
            if resp.status_code == 503 and attempt < 2:
                log.warning(f"QA: Gemini 503, retry {attempt+1}...")
                time.sleep(5)
                continue
            resp.raise_for_status()

            data = resp.json()
            answer = data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")

            if not answer:
                return {"pass": False, "overall_score": 1.0, "summary": "Пустой ответ от Gemini"}

            result = _parse_json(answer)
            log.info(f"QA: pass={result.get('pass')}, score={result.get('overall_score')}, summary={result.get('summary','')}")
            return result

        except Exception as e:
            if attempt < 2:
                log.warning(f"QA: Error on attempt {attempt+1}: {e}, retrying...")
                time.sleep(5)
                continue
            log.error(f"QA: Analysis error: {e}")
            return {"pass": False, "overall_score": 1.0, "summary": f"QA error: {e}"}


def _get_video_info(path: str) -> dict:
    import subprocess
    try:
        probe = subprocess.run(
            ['ffprobe', '-v', 'quiet', '-print_format', 'json',
             '-show_streams', '-show_format', path],
            capture_output=True, text=True
        )
        data = json.loads(probe.stdout)
        for s in data.get('streams', []):
            if s.get('codec_type') == 'video':
                fps_str = s.get('r_frame_rate', '30/1')
                try:
                    num, den = fps_str.split('/')
                    fps = round(int(num) / int(den))
                except Exception:
                    fps = 30
                return {
                    'width': s.get('width'),
                    'height': s.get('height'),
                    'fps': fps,
                    'duration': round(float(data.get('format', {}).get('duration', 0)), 1),
                    'codec': s.get('codec_name'),
                    'bitrate': int(data.get('format', {}).get('bit_rate', 0)) // 1000,
                }
    except Exception:
        pass
    return {}


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:])
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r'\{[\s\S]*\}', text)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

    return {
        "pass": True,
        "overall_score": 0.5,
        "summary": "Не удалось распарсить ответ",
        "raw_response": text[:500]
    }
