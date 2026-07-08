"""Seedance Video Generator — core generation via Jimeng API."""

import requests
import time
import os
import uuid
import json
import logging
from config import JIMENG_API_URL, get_jimeng_token, MODEL_T2V, MODEL_I2V_FAST, OUTPUT_DIR, TEMP_DIR, CREDIT_COST

log = logging.getLogger("seedance")


def check_credits() -> dict:
    """Check current credit balance."""
    try:
        with open("/tmp/jimeng-api.log") as f:
            content = f.read()
        import re
        matches = list(re.finditer(r'gift_credit\\?"?:(\d+)', content))
        if matches:
            gift = int(matches[-1].group(1))
            purchase_matches = list(re.finditer(r'purchase_credit\\?"?:(\d+)', content))
            purchase = int(purchase_matches[-1].group(1)) if purchase_matches else 0
            return {"gift_credit": gift, "purchase_credit": purchase, "total": gift + purchase}
    except Exception:
        pass

    return {"error": "Could not check credits"}


def generate_t2v(prompt: str, ratio: str = "9:16", duration: int = 5) -> dict:
    """Generate video from text prompt (T2V). Returns {path, url, credits_used}."""
    token = get_jimeng_token()
    job_id = str(uuid.uuid4())[:8]

    log.info(f"[{job_id}] T2V generation: {prompt[:80]}...")

    resp = requests.post(
        f"{JIMENG_API_URL}/v1/videos/international/generations",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        },
        json={
            "model": MODEL_T2V,
            "prompt": prompt,
            "ratio": ratio,
            "duration": duration,
        },
        timeout=600  # 10 min max for generation
    )

    resp.raise_for_status()
    data = resp.json()

    if data.get("code") and data["code"] != 0:
        error_msg = data.get("message", "Unknown error")
        log.error(f"[{job_id}] Generation failed: {error_msg}")
        return {"error": error_msg, "job_id": job_id}

    if data.get("data") and len(data["data"]) > 0:
        video_url = data["data"][0].get("url", "")
        if video_url:
            out_path = os.path.join(OUTPUT_DIR, f"{job_id}.mp4")
            dl_resp = requests.get(video_url, timeout=120)
            dl_resp.raise_for_status()
            with open(out_path, "wb") as f:
                f.write(dl_resp.content)

            size = os.path.getsize(out_path)
            log.info(f"[{job_id}] Downloaded: {out_path} ({size} bytes)")

            return {
                "path": out_path,
                "url": video_url,
                "job_id": job_id,
                "size": size,
                "credits_used": CREDIT_COST.get(MODEL_T2V, 25),
            }

    return {"error": "No video URL in response", "job_id": job_id, "raw": data}


def generate_i2v(prompt: str, image_path: str, ratio: str = "9:16",
                 duration: int = 5, model: str = MODEL_I2V_FAST) -> dict:
    """Generate video from image + prompt (I2V). Returns {path, url, credits_used}."""
    token = get_jimeng_token()
    job_id = str(uuid.uuid4())[:8]

    log.info(f"[{job_id}] I2V generation with ref: {image_path}")

    if not os.path.exists(image_path):
        return {"error": f"Reference image not found: {image_path}", "job_id": job_id}

    with open(image_path, "rb") as img_f:
        resp = requests.post(
            f"{JIMENG_API_URL}/v1/videos/international/generations",
            headers={"Authorization": f"Bearer {token}"},
            files={"image": (os.path.basename(image_path), img_f, "image/png")},
            data={
                "model": model,
                "prompt": prompt,
                "ratio": ratio,
                "duration": str(duration),
            },
            timeout=600
        )

    resp.raise_for_status()
    data = resp.json()

    if data.get("code") and data["code"] != 0:
        error_msg = data.get("message", "Unknown error")
        log.error(f"[{job_id}] I2V failed: {error_msg}")
        return {"error": error_msg, "job_id": job_id}

    if data.get("data") and len(data["data"]) > 0:
        video_url = data["data"][0].get("url", "")
        if video_url:
            out_path = os.path.join(OUTPUT_DIR, f"{job_id}.mp4")
            dl_resp = requests.get(video_url, timeout=120)
            dl_resp.raise_for_status()
            with open(out_path, "wb") as f:
                f.write(dl_resp.content)

            size = os.path.getsize(out_path)
            log.info(f"[{job_id}] Downloaded: {out_path} ({size} bytes)")

            return {
                "path": out_path,
                "url": video_url,
                "job_id": job_id,
                "size": size,
                "credits_used": CREDIT_COST.get(model, 85),
            }

    return {"error": "No video URL in response", "job_id": job_id, "raw": data}
