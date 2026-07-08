"""Seedance Video Generator — Configuration"""

import json
import os

# Jimeng API (Dreamina proxy)
JIMENG_API_URL = "http://127.0.0.1:8000"
COOKIES_PATH = "/root/capcut_cookies.json"

def get_jimeng_token():
    with open(COOKIES_PATH) as f:
        cookies = json.load(f)
    sid = next((c['value'] for c in cookies if c['name'] == 'sessionid'), None)
    if not sid:
        raise ValueError("No sessionid cookie found in " + COOKIES_PATH)
    return f"sg-{sid}"

# Models
MODEL_T2V = "jimeng-video-3.0"       # 25 credits, text-to-video
MODEL_I2V_FAST = "seedance-2.0-fast"  # 85 credits, image-to-video
MODEL_I2V_PRO = "seedance-2.0-pro"    # 85 credits, premium

# Paths
OUTPUT_DIR = "/root/seedance-gen/output"
TEMP_DIR = "/root/seedance-gen/tmp"

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)

# QA settings
MAX_REGEN_ATTEMPTS = 3
ARTIFACT_THRESHOLD = 0.6  # score below this = pass

# Credit costs
CREDIT_COST = {
    MODEL_T2V: 25,
    MODEL_I2V_FAST: 85,
    MODEL_I2V_PRO: 85,
}
