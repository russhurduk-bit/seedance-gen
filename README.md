# Seedance Gen

A self-correcting video-generation pipeline for Seedance 2.0 / Jimeng AI. It turns a plain task description into an artifact-minimizing prompt, generates the video, inspects the whole clip with a vision model, and automatically re-generates until quality passes.

## Features

- **Anti-artifact prompt engine** (`prompt_engine.py`) — a "shot contract" system prompt enforces one subject / one action / one camera move / one lighting scheme, bans flicker-inducing words (glow, shimmer, sparkle…), and appends steadiness constraints. Converts a task in any language into a clean English Seedance prompt.
- **Two generation backends**:
  - `generator.py` — direct calls to a local Jimeng API proxy for T2V (`jimeng-video-3.0`) and I2V (`seedance-2.0-fast` / `seedance-2.0-pro`).
  - `browser_gen.py` — drives the Dreamina web UI with Playwright (Firefox) as a human would: dismisses popups, sets mode/ratio, uploads a reference image, types the prompt, waits for render, downloads the result, and probes it with `ffprobe`.
- **Vision QA loop** (`qa_vision.py`) — uploads the *full* video to the Gemini Files API and scores it 0.0–1.0 across 10 artifact categories (flicker, jitter, warp, texture crawl, morphing, extra limbs, temporal inconsistency, etc.), returning structured JSON with per-artifact timestamps and fix suggestions.
- **Auto-regeneration** (`pipeline.py`) — if the QA score is above the artifact threshold, the pipeline feeds the artifact report back into the prompt engine, refines the prompt, and regenerates (up to 3 attempts), keeping the best result and logging every attempt to `output/jobs.jsonl`.
- **HTTP API** (`server.py`) — a lightweight async job server: submit a generation, poll its status, list jobs, health-check.

## Tech stack

- Python 3 (stdlib `http.server`, `threading`, `asyncio`)
- `requests` for API calls
- Playwright (Firefox) for the browser backend
- `ffprobe` (FFmpeg) for video introspection
- Gemini 2.5 (Flash for QA, Pro via a local proxy for prompt engineering)
- Seedance 2.0 / Jimeng via a local Jimeng API proxy

## Setup

```bash
# 1. Install dependencies
pip install requests playwright
playwright install firefox
# ensure ffprobe is available:  apt install ffmpeg

# 2. Configure environment
cp .env.example .env
# then edit .env and add your Gemini key / proxy settings

# 3. Run the API server
python server.py
```

## Usage

CLI (single run):

```bash
python pipeline.py "красивая машина едет по ночному городу"
python pipeline.py "девушка пьёт кофе" --ref /path/to/image.jpg   # I2V mode
python pipeline.py "закат на море" --skip-qa                       # skip the QA loop
```

HTTP API (default port `8700`, override with `SEEDANCE_PORT`):

```bash
# Submit a job (returns a job_id immediately, runs in the background)
curl -X POST http://127.0.0.1:8700/generate \
  -H "Content-Type: application/json" \
  -d '{"task": "sunset over the ocean", "ratio": "9:16", "duration": 5, "skip_qa": false}'

curl http://127.0.0.1:8700/job/<id>    # job status & result
curl http://127.0.0.1:8700/jobs        # summary of all jobs
curl http://127.0.0.1:8700/health      # service status + active job count
```

`POST /generate` body fields: `task` (required), `reference_image`, `ratio` (default `9:16`), `duration` (default `5`), `skip_qa` (default `false`).

## Notes

External dependencies required at runtime:

- **Local Jimeng API proxy** — `generator.py` expects a Dreamina/Jimeng proxy at `http://127.0.0.1:8000`. Configured in `config.py`.
- **Cookie file** — `config.py` and `browser_gen.py` read `/root/capcut_cookies.json` (a CapCut/Dreamina session cookie export) for auth. The Jimeng token is derived from the `sessionid` cookie.
- **Local Gemini prompt proxy** — `prompt_engine.py` calls a Gemini-compatible endpoint at `http://127.0.0.1:8891` for prompt generation/refinement (currently hard-coded).
- **Gemini Files API** — `qa_vision.py` calls Google's `generativelanguage.googleapis.com` directly, routed through a SOCKS proxy; requires `GEMINI_API_KEY`. Videos must be under 100 MB.
- **Browser backend** — `browser_gen.py` launches Firefox non-headless and sets `DISPLAY=:99`, so it expects a virtual display (e.g. Xvfb) when run on a headless server.

Output videos land in `output/` (final, renamed `seedance_<timestamp>.mp4`); per-job logs are appended to `output/jobs.jsonl`.
