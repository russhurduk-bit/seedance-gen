"""Seedance Browser Generator — generates videos through Dreamina UI like a human."""

import asyncio
import json
import os
import time
import logging
import uuid
import re

log = logging.getLogger("seedance")

from config import CREDIT_COST, MODEL_I2V_FAST

COOKIES_PATH = "/root/capcut_cookies.json"
OUTPUT_DIR = "/root/seedance-gen/output"
DOWNLOAD_DIR = "/root/seedance-gen/downloads"

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(DOWNLOAD_DIR, exist_ok=True)


async def generate_video(prompt: str, reference_image: str = None,
                         ratio: str = "9:16", duration: int = 5) -> dict:
    """
    Generate video through Dreamina browser UI.
    Uses Seedance 2.0 model via dreamina.capcut.com.

    Returns: {path, model, resolution, duration, credits_used, generation_time}
    """
    from playwright.async_api import async_playwright

    os.environ["DISPLAY"] = ":99"
    job_id = str(uuid.uuid4())[:8]
    log.info(f"[{job_id}] Browser generation start: {prompt[:60]}...")

    with open(COOKIES_PATH) as f:
        cookies = json.load(f)
    pw_cookies = []
    for c in cookies:
        pc = {
            'name': c['name'],
            'value': c['value'],
            'domain': c.get('domain', '.capcut.com'),
            'path': c.get('path', '/'),
        }
        if c.get('httpOnly'):
            pc['httpOnly'] = True
        if c.get('secure'):
            pc['secure'] = True
        pw_cookies.append(pc)

    result = {"job_id": job_id}

    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=False)
        context = await browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            accept_downloads=True
        )
        await context.add_cookies(pw_cookies)
        page = await context.new_page()

        try:
            # Step 1: Navigate to Dreamina generate page
            log.info(f"[{job_id}] Loading Dreamina...")
            await page.goto('https://dreamina.capcut.com/ai-tool/generate', timeout=30000)
            await page.wait_for_load_state('networkidle', timeout=20000)
            await asyncio.sleep(3)

            # Dismiss popups
            for popup_text in ["Accept all", "Maybe later", "OK", "Got it", "Skip", "Close"]:
                try:
                    btn = page.locator(f'button:has-text("{popup_text}")').first
                    if await btn.is_visible(timeout=1000):
                        await btn.click()
                        await asyncio.sleep(0.5)
                except Exception:
                    pass

            # Step 2: Set mode to AI Video if not already
            log.info(f"[{job_id}] Setting AI Video mode...")
            try:
                # Click the mode selector (AI Video dropdown)
                mode_selector = page.locator('[class*=mode], [class*=Mode]').first
                if await mode_selector.is_visible(timeout=3000):
                    mode_text = await mode_selector.inner_text()
                    if 'Video' not in mode_text:
                        await mode_selector.click()
                        await asyncio.sleep(1)
                        video_option = page.locator('text=AI Video').first
                        await video_option.click()
                        await asyncio.sleep(1)
            except Exception as e:
                log.warning(f"[{job_id}] Mode selector: {e}")

            # Step 3: Upload reference image if provided
            if reference_image and os.path.exists(reference_image):
                log.info(f"[{job_id}] Uploading reference: {reference_image}")
                try:
                    # Click "+ Reference" button
                    ref_btn = page.locator('text=Reference').first
                    if await ref_btn.is_visible(timeout=3000):
                        await ref_btn.click()
                        await asyncio.sleep(1)

                    # Handle file chooser
                    async with page.expect_file_chooser(timeout=5000) as fc_info:
                        upload_btn = page.locator('[class*=upload], [class*=Upload], button:has-text("Upload")').first
                        await upload_btn.click()
                    fc = await fc_info.value
                    await fc.set_files(reference_image)
                    await asyncio.sleep(2)
                    result["reference"] = reference_image
                except Exception as e:
                    log.warning(f"[{job_id}] Reference upload failed: {e}")

            # Step 4: Set aspect ratio
            log.info(f"[{job_id}] Setting ratio {ratio}...")
            try:
                ratio_btn = page.locator(f'[class*=ratio], [class*=Ratio], text="{ratio}"').first
                if await ratio_btn.is_visible(timeout=2000):
                    current_ratio = await ratio_btn.inner_text()
                    if ratio not in current_ratio:
                        await ratio_btn.click()
                        await asyncio.sleep(1)
                        await page.locator(f'text={ratio}').first.click()
                        await asyncio.sleep(1)
            except Exception as e:
                log.warning(f"[{job_id}] Ratio setting: {e}")

            # Step 5: Type prompt
            log.info(f"[{job_id}] Typing prompt...")
            prompt_input = page.locator('textarea, [contenteditable=true], input[type=text]').first
            await prompt_input.click()
            await asyncio.sleep(0.5)

            # Clear existing text
            await prompt_input.fill('')
            await asyncio.sleep(0.3)

            # Type the prompt
            await prompt_input.fill(prompt)
            await asyncio.sleep(1)

            # Step 6: Click generate button
            log.info(f"[{job_id}] Clicking generate...")
            gen_start = time.time()

            # Find the generate/send button
            gen_btn = None
            for selector in [
                'button:has-text("credits")',
                'button[class*=generate]',
                'button[class*=Generate]',
                'button[class*=submit]',
                'button[class*=send]',
                '[class*=sendButton]',
                'button:has-text("Generate")',
            ]:
                try:
                    candidate = page.locator(selector).first
                    if await candidate.is_visible(timeout=1000):
                        gen_btn = candidate
                        break
                except Exception:
                    continue

            if not gen_btn:
                # Fallback: find button with credits text
                gen_btn = page.locator('button').filter(has_text=re.compile(r'\d+\s*credits?', re.I)).first

            await gen_btn.click()
            await asyncio.sleep(3)

            # Step 7: Wait for generation to complete
            log.info(f"[{job_id}] Waiting for generation...")
            max_wait = 300  # 5 min max
            poll_interval = 5
            elapsed = 0
            video_url = None

            while elapsed < max_wait:
                await asyncio.sleep(poll_interval)
                elapsed += poll_interval

                # Check for video element or download button
                try:
                    video_el = page.locator('video source, video[src]').first
                    if await video_el.is_visible(timeout=1000):
                        src = await video_el.get_attribute('src')
                        if src and src.startswith('http'):
                            video_url = src
                            break
                except Exception:
                    pass

                # Check for completion indicators
                try:
                    # Look for download button appearing
                    dl_btn = page.locator('[class*=download], button:has-text("Download")').first
                    if await dl_btn.is_visible(timeout=1000):
                        log.info(f"[{job_id}] Download button visible!")
                        break
                except Exception:
                    pass

                # Check for error
                try:
                    err = page.locator('text=generation failed, text=try again, [class*=error-message], [class*=errorMessage]').first
                    if await err.is_visible(timeout=500):
                        error_text = await err.inner_text()
                        log.error(f"[{job_id}] Generation error: {error_text}")
                        result["error"] = error_text
                        await browser.close()
                        return result
                except Exception:
                    pass

                if elapsed % 30 == 0:
                    log.info(f"[{job_id}] Still waiting... {elapsed}s")

            if elapsed >= max_wait:
                log.error(f"[{job_id}] Generation timed out after {max_wait}s")
                result["error"] = f"Generation timed out after {max_wait}s"
                await browser.close()
                return result

            gen_time = time.time() - gen_start
            log.info(f"[{job_id}] Generation took {gen_time:.0f}s")

            # Step 8: Download the video
            log.info(f"[{job_id}] Downloading video...")
            out_path = os.path.join(OUTPUT_DIR, f"{job_id}.mp4")

            if video_url:
                import requests as _req
                resp = await asyncio.to_thread(_req.get, video_url, timeout=120)
                with open(out_path, 'wb') as f:
                    f.write(resp.content)
            else:
                # Try clicking download button
                try:
                    dl_btn = page.locator('[class*=download], button:has-text("Download")').first
                    async with page.expect_download(timeout=30000) as dl_info:
                        await dl_btn.click()
                    download = await dl_info.value
                    await download.save_as(out_path)
                except Exception as e:
                    # Try getting video src from DOM
                    video_src = await page.evaluate('''() => {
                        const videos = document.querySelectorAll('video');
                        for (const v of videos) {
                            if (v.src) return v.src;
                            const source = v.querySelector('source');
                            if (source && source.src) return source.src;
                        }
                        return null;
                    }''')
                    if video_src:
                        import requests as _req2
                        resp = await asyncio.to_thread(_req2.get, video_src, timeout=120)
                        with open(out_path, 'wb') as f:
                            f.write(resp.content)
                    else:
                        log.error(f"[{job_id}] Could not download video")
                        result["error"] = "Could not find or download video"
                        await browser.close()
                        return result

            # Verify download
            if os.path.exists(out_path) and os.path.getsize(out_path) > 50000:
                size = os.path.getsize(out_path)

                # Get video info
                import subprocess
                probe = subprocess.run(
                    ['ffprobe', '-v', 'quiet', '-print_format', 'json',
                     '-show_streams', '-show_format', out_path],
                    capture_output=True, text=True
                )
                video_info = {}
                try:
                    probe_data = json.loads(probe.stdout)
                    for s in probe_data.get('streams', []):
                        if s.get('codec_type') == 'video':
                            video_info = {
                                'width': s.get('width'),
                                'height': s.get('height'),
                                'fps': s.get('r_frame_rate', ''),
                                'duration': float(probe_data.get('format', {}).get('duration', 0)),
                                'codec': s.get('codec_name'),
                            }
                            break
                except Exception:
                    pass

                result.update({
                    "status": "downloaded",
                    "path": out_path,
                    "size": size,
                    "model": "Seedance 2.0",
                    "credits_used": CREDIT_COST.get(MODEL_I2V_FAST, 85),
                    "generation_time": round(gen_time, 1),
                    "video_info": video_info,
                })

                # Build metadata string like Ruslan wants
                w = video_info.get('width', '?')
                h = video_info.get('height', '?')
                fps = video_info.get('fps', '?')
                dur = video_info.get('duration', '?')
                mode = "I2V с референсом" if reference_image else "T2V"
                result["metadata_line"] = (
                    f"Seedance 2.0 — {mode}\n"
                    f"{dur}s, {w}x{h} ({ratio}), {fps}fps\n"
                    f"Кредитов потрачено: {CREDIT_COST.get(MODEL_I2V_FAST, 85)}"
                )

                log.info(f"[{job_id}] SUCCESS: {out_path} ({size} bytes, {w}x{h})")
            else:
                result["error"] = f"Download too small or missing: {out_path}"

        except Exception as e:
            log.error(f"[{job_id}] Browser error: {e}")
            result["error"] = str(e)
            # Screenshot for debug
            try:
                await page.screenshot(path=f"/tmp/seedance_error_{job_id}.png")
                result["debug_screenshot"] = f"/tmp/seedance_error_{job_id}.png"
            except Exception:
                pass

        finally:
            await browser.close()

    return result


def generate_video_sync(prompt: str, reference_image: str = None,
                        ratio: str = "9:16", duration: int = 5) -> dict:
    """Synchronous wrapper for async generate_video."""
    return asyncio.run(generate_video(prompt, reference_image, ratio, duration))


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

    if len(sys.argv) < 2:
        print("Usage: python browser_gen.py 'prompt' [--ref /path/to/image.jpg]")
        sys.exit(1)

    prompt = sys.argv[1]
    ref = None
    if "--ref" in sys.argv:
        ref = sys.argv[sys.argv.index("--ref") + 1]

    result = generate_video_sync(prompt, ref)
    print(json.dumps(result, indent=2, ensure_ascii=False))
