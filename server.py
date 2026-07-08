"""Seedance HTTP API — video generation service."""

from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import threading
import time
import os
import logging

from pipeline import run_pipeline

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler("/root/seedance-gen/pipeline.log"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger("seedance")

jobs = {}
jobs_lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            with jobs_lock:
                active = sum(1 for j in jobs.values() if j.get("status") == "generating")
            self._json({"status": "ok", "jobs_active": active})
        elif self.path.startswith("/job/"):
            job_id = self.path.split("/job/")[1]
            with jobs_lock:
                job = jobs.get(job_id)
            if job:
                self._json(job)
            else:
                self._json({"error": "job not found"}, 404)
        elif self.path == "/jobs":
            with jobs_lock:
                summary = {k: {
                    "status": v.get("status", "unknown"),
                    "task": v.get("task", "")[:80],
                    "credits": v.get("credits_total", 0),
                } for k, v in jobs.items()}
            self._json(summary)
        else:
            self._json({
                "service": "Seedance Video Generator",
                "model": "Seedance 2.0 (Dreamina browser)",
                "endpoints": {
                    "POST /generate": "Generate video from task description",
                    "GET /health": "Service status",
                    "GET /jobs": "All jobs",
                    "GET /job/<id>": "Job status & result",
                }
            })

    def do_POST(self):
        if self.path == "/generate":
            body = self._read_body()
            if not body:
                self._json({"error": "empty body"}, 400)
                return

            task = body.get("task", "")
            if not task:
                self._json({"error": "task is required"}, 400)
                return

            ref = body.get("reference_image")
            ratio = body.get("ratio", "9:16")
            duration = body.get("duration", 5)
            skip_qa = body.get("skip_qa", False)

            import uuid
            job_id = str(uuid.uuid4())[:8]

            with jobs_lock:
                jobs[job_id] = {"status": "queued", "task": task}

            def _run():
                with jobs_lock:
                    jobs[job_id]["status"] = "generating"
                try:
                    result = run_pipeline(task, ref, ratio, duration, skip_qa)
                except Exception as e:
                    result = {"status": "error", "error": str(e)}
                with jobs_lock:
                    result["job_id"] = job_id
                    result["_completed_at"] = time.time()
                    jobs[job_id] = result
                    _cleanup_old_jobs()

            t = threading.Thread(target=_run, daemon=True)
            t.start()

            self._json({"job_id": job_id, "status": "queued", "check": f"/job/{job_id}"})
        else:
            self._json({"error": "POST /generate only"}, 404)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        try:
            return json.loads(self.rfile.read(length))
        except Exception:
            return {}

    def _json(self, data, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False, default=str).encode())

    def log_message(self, format, *args):
        pass


def _cleanup_old_jobs():
    now = time.time()
    stale = [k for k, v in jobs.items()
             if v.get("_completed_at") and now - v["_completed_at"] > 3600]
    for k in stale:
        del jobs[k]


def main():
    port = int(os.environ.get("SEEDANCE_PORT", "8700"))
    server = HTTPServer(("0.0.0.0", port), Handler)
    log.info(f"Seedance API on :{port} | Model: Seedance 2.0 via Dreamina browser")
    server.serve_forever()


if __name__ == "__main__":
    main()
