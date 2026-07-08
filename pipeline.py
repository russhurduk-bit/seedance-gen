"""Seedance Pipeline — full flow: task → prompt → browser generate → video QA → output."""

import logging
import json
import os
import time
from datetime import datetime, timezone

from config import MAX_REGEN_ATTEMPTS, ARTIFACT_THRESHOLD, OUTPUT_DIR
from prompt_engine import generate_prompt, refine_prompt_after_artifacts
from browser_gen import generate_video_sync
from qa_vision import check_artifacts

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler("/root/seedance-gen/pipeline.log"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger("seedance")


def run_pipeline(task: str, reference_image: str = None,
                 ratio: str = "9:16", duration: int = 5, skip_qa: bool = False) -> dict:
    """
    Full pipeline:
    1. Task description → optimized Seedance prompt (via Gemini)
    2. Browser generation on Dreamina (Seedance 2.0 model)
    3. QA — full video sent to Gemini Vision for artifact check
    4. If artifacts found → refine prompt → regenerate (up to 3 attempts)
    5. Return result with metadata

    Args:
        task: Human description of desired video (any language)
        reference_image: Path to reference image (for I2V mode)
        ratio: "9:16", "16:9", "1:1"
        duration: 4-6 recommended
        skip_qa: Skip artifact check

    Returns:
        dict with path, prompt, qa_result, metadata, credits_total
    """
    start_time = time.time()
    mode = "I2V с референсом" if reference_image else "T2V"

    job_log = {
        "task": task,
        "mode": mode,
        "started": datetime.now(timezone.utc).isoformat(),
        "attempts": [],
        "credits_total": 0,
    }

    # Step 1: Generate prompt
    log.info(f"=== PIPELINE START ===")
    log.info(f"Task: {task}")
    log.info(f"Mode: {mode}")

    prompt = generate_prompt(task)
    log.info(f"Generated prompt: {prompt}")
    job_log["original_prompt"] = prompt

    # Step 2: Generate + QA loop
    current_prompt = prompt
    best_result = None
    best_score = 1.0

    for attempt in range(1, MAX_REGEN_ATTEMPTS + 1):
        log.info(f"--- Attempt {attempt}/{MAX_REGEN_ATTEMPTS} ---")

        # Generate via browser
        gen_result = generate_video_sync(current_prompt, reference_image, ratio, duration)

        if gen_result.get("error"):
            log.error(f"Generation error: {gen_result['error']}")
            job_log["attempts"].append({
                "attempt": attempt,
                "prompt": current_prompt,
                "error": gen_result["error"]
            })
            continue

        job_log["credits_total"] += gen_result.get("credits_used", 85)
        video_path = gen_result["path"]

        # QA check (full video to Gemini Vision)
        if skip_qa:
            log.info("QA skipped by request")
            qa_result = {"pass": True, "overall_score": 0.0, "summary": "QA пропущен"}
        else:
            log.info("Running QA on full video...")
            qa_result = check_artifacts(video_path)

        attempt_data = {
            "attempt": attempt,
            "prompt": current_prompt,
            "video_path": video_path,
            "qa": qa_result,
            "metadata": gen_result.get("metadata_line", ""),
            "video_info": gen_result.get("video_info", {}),
        }
        job_log["attempts"].append(attempt_data)

        score = qa_result.get("overall_score", 0.0)

        # Track best result
        if score < best_score:
            best_score = score
            best_result = attempt_data

        # Check if passed QA
        passed = qa_result.get("pass", True) and score < ARTIFACT_THRESHOLD

        if passed:
            log.info(f"PASSED QA (score={score})")

            # Rename to final
            ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
            final_name = f"seedance_{ts}.mp4"
            final_path = os.path.join(OUTPUT_DIR, final_name)
            os.rename(video_path, final_path)

            elapsed = time.time() - start_time

            result_data = {
                "status": "success",
                "path": final_path,
                "prompt": current_prompt,
                "qa_result": qa_result,
                "attempts_count": attempt,
                "credits_total": job_log["credits_total"],
                "elapsed_seconds": round(elapsed, 1),
                "model": "Seedance 2.0",
                "metadata_line": gen_result.get("metadata_line", ""),
                "video_info": gen_result.get("video_info", {}),
                **job_log,
            }

            _save_job_log(result_data)
            log.info(f"=== PIPELINE SUCCESS ({elapsed:.0f}s, {attempt} attempts, {job_log['credits_total']} credits) ===")
            return result_data

        # Failed QA
        log.warning(f"FAILED QA (score={score}): {qa_result.get('summary', '')}")

        if attempt < MAX_REGEN_ATTEMPTS:
            artifact_report = json.dumps(qa_result.get("artifacts", []), indent=2, ensure_ascii=False)
            suggestions = "\n".join(qa_result.get("fix_suggestions", []))
            current_prompt = refine_prompt_after_artifacts(
                current_prompt,
                f"Artifacts: {artifact_report}\nSuggestions: {suggestions}"
            )
            log.info(f"Refined prompt: {current_prompt}")

    # All attempts exhausted — return best result
    elapsed = time.time() - start_time

    if best_result:
        result_data = {
            "status": "best_effort",
            "path": best_result.get("video_path"),
            "prompt": best_result.get("prompt"),
            "qa_result": best_result.get("qa", {}),
            "qa_score": best_score,
            "attempts_count": len(job_log["attempts"]),
            "credits_total": job_log["credits_total"],
            "elapsed_seconds": round(elapsed, 1),
            "model": "Seedance 2.0",
            "metadata_line": best_result.get("metadata", ""),
            "video_info": best_result.get("video_info", {}),
            **job_log,
        }
    else:
        result_data = {
            "status": "failed",
            "error": "All generation attempts failed",
            **job_log,
        }

    _save_job_log(result_data)
    log.info(f"=== PIPELINE {'BEST_EFFORT' if best_result else 'FAILED'} ({elapsed:.0f}s) ===")
    return result_data


def _save_job_log(data: dict):
    """Save job log to JSONL file."""
    log_path = os.path.join(OUTPUT_DIR, "jobs.jsonl")
    safe = {k: v for k, v in data.items() if k != "attempts"}
    safe["attempts_count"] = data.get("attempts", 0)
    with open(log_path, "a") as f:
        f.write(json.dumps(safe, ensure_ascii=False, default=str) + "\n")


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python pipeline.py 'описание видео'")
        print("       python pipeline.py 'описание' --ref /path/to/image.jpg")
        print("       python pipeline.py 'описание' --skip-qa")
        sys.exit(1)

    task = sys.argv[1]
    ref_image = None
    skip_qa = False

    if "--ref" in sys.argv:
        idx = sys.argv.index("--ref")
        ref_image = sys.argv[idx + 1]

    if "--skip-qa" in sys.argv:
        skip_qa = True

    result = run_pipeline(task, reference_image=ref_image, skip_qa=skip_qa)

    print("\n" + "=" * 60)
    if result.get("status") == "success":
        print(f"ГОТОВО: {result['path']}")
        print(f"\n{result.get('metadata_line', '')}")
        print(f"\nПромпт: {result['prompt']}")
        print(f"QA score: {result['qa_result'].get('overall_score', '?')}")
        print(f"QA: {result['qa_result'].get('summary', '')}")
        print(f"Попыток: {result['attempts_count']}, Кредитов: {result['credits_total']}")
    elif result.get("status") == "best_effort":
        print(f"BEST EFFORT (QA не прошёл идеально): {result.get('path')}")
        print(f"QA score: {result.get('qa_score', '?')}")
    else:
        print(f"ОШИБКА: {result.get('error', 'unknown')}")
