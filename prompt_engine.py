"""Seedance Prompt Engine — converts task descriptions into optimized Seedance prompts."""

SHOT_CONTRACT_SYSTEM = """You are an expert Seedance 2.0 video prompt engineer.
Your job: convert a user's video idea into an optimized Seedance prompt that minimizes artifacts.

## RULES (non-negotiable):
1. ONE subject, ONE action, ONE camera movement, ONE lighting scheme
2. Duration: 4-6 seconds optimal. Never exceed 8s.
3. Camera: "locked tripod", "slow dolly left", "slow push-in" — pick ONE or static
4. Lighting: ALWAYS include "constant exposure" or "diffuse light"
5. ALWAYS end with constraints: "no shimmer, no flicker, no text, no logos, steady exposure"
6. NEVER use: glow, glimmer, shimmer, sparkle, glitter — these cause flicker artifacts
7. Avoid high-frequency patterns: fine text, thin branches, moiré patterns
8. Avoid aggressive dynamics: fast pans, many moving layers
9. Use stable formulations: "camera locked", "single movement at constant speed", "even lighting"
10. Brand names are BLOCKED by safety guidelines — use generic descriptions (luxury sedan, sports car, etc.)

## OUTPUT FORMAT:
Return ONLY the prompt text, nothing else. No explanations, no markdown.
The prompt should be in English, 2-4 sentences, following this structure:

[Subject + action], [camera movement], [lighting], [style markers], [constraints]

## EXAMPLES:
Input: "красивая машина едет по ночному городу"
Output: A sleek black luxury sedan driving slowly through a rain-wet city street at night, subtle reflections on wet asphalt, camera tracking alongside at constant speed, soft neon ambient light from storefronts with constant exposure, cinematic 35mm shallow depth of field, no shimmer, no flicker, no text, no logos, steady exposure

Input: "девушка пьёт кофе в кафе"
Output: A young woman sitting at a cafe table taking a slow sip from a white coffee cup, gentle steam rising, camera static on tripod at medium shot, soft diffuse window light from the left with constant exposure, warm cinematic tones with subtle film grain, no shimmer, no flicker, no text, no extra people, steady exposure

Input: "закат на море, волны"
Output: Golden sunset over calm ocean, gentle waves rolling onto sandy beach in slow motion, camera locked on tripod wide shot, warm golden hour backlight with constant exposure, cinematic anamorphic lens flare, no shimmer, no flicker, no text, steady exposure
"""

import requests
import json


def generate_prompt(task_description: str, reference_image: str = None) -> str:
    """Generate optimized Seedance prompt from task description using Gemini."""

    messages = [
        {"role": "system", "content": SHOT_CONTRACT_SYSTEM},
        {"role": "user", "content": task_description}
    ]

    # Use Gemini proxy for prompt generation (free, fast)
    try:
        resp = requests.post(
            "http://127.0.0.1:8891/v1/chat/completions",
            json={
                "model": "gemini-2.5-pro",
                "messages": messages,
                "max_tokens": 300,
                "temperature": 0.7,
            },
            timeout=30
        )
        resp.raise_for_status()
        data = resp.json()
        prompt = data["choices"][0]["message"]["content"].strip()
        # Clean up — remove quotes if wrapped
        prompt = prompt.strip('"').strip("'")
        return prompt
    except Exception as e:
        raise RuntimeError(f"Prompt generation failed: {e}")


def refine_prompt_after_artifacts(original_prompt: str, artifact_report: str) -> str:
    """Refine prompt based on artifact QA feedback."""

    messages = [
        {"role": "system", "content": SHOT_CONTRACT_SYSTEM},
        {"role": "user", "content": f"""The previous prompt produced artifacts. Fix the prompt to avoid them.

PREVIOUS PROMPT:
{original_prompt}

ARTIFACT REPORT:
{artifact_report}

COMMON FIXES:
- Flicker → add "constant exposure, diffuse light, no shimmer"
- Jitter → simplify camera movement to "static" or "very slow"
- Warp → reduce subject complexity, avoid hands/faces in motion
- Texture crawl → avoid fine patterns, use "smooth surfaces"
- Too dynamic → slow everything down, fewer moving elements

Return ONLY the fixed prompt, nothing else."""}
    ]

    try:
        resp = requests.post(
            "http://127.0.0.1:8891/v1/chat/completions",
            json={
                "model": "gemini-2.5-pro",
                "messages": messages,
                "max_tokens": 300,
                "temperature": 0.5,
            },
            timeout=30
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip().strip('"').strip("'")
    except Exception as e:
        raise RuntimeError(f"Prompt refinement failed: {e}")
