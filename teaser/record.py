"""
Records teaser/video.html frame by frame into a square 1080x1080 MP4.

    pip install playwright && playwright install chromium
    python -m http.server 8000          # from the repo root, in another terminal
    python teaser/record.py             # writes teaser/operation-sleigh-ride-teaser.mp4

Each frame is rendered on demand (window.renderFrame) and screenshotted,
so the result is smooth no matter how fast your computer is. Needs ffmpeg.
"""

import argparse
import asyncio
import shutil
import subprocess
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).parent


async def record(url: str, out: Path, fps: int, only: list[float] | None, chrome: str | None) -> None:
    frames = HERE / "frames"
    shutil.rmtree(frames, ignore_errors=True)
    frames.mkdir()
    async with async_playwright() as p:
        kwargs = {"args": ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]}
        if chrome:
            kwargs["executable_path"] = chrome
        browser = await p.chromium.launch(**kwargs)
        page = await browser.new_page(viewport={"width": 1080, "height": 1080})
        await page.goto(url + "?capture")
        await page.wait_for_function("window.READY === true", timeout=60000)
        await page.wait_for_timeout(500)
        duration = await page.evaluate("window.DURATION")
        times = only if only else [i / fps for i in range(int(duration * fps))]
        for i, s in enumerate(times):
            await page.evaluate(f"window.renderFrame({s}, {1 / fps})")
            await page.screenshot(path=str(frames / f"{i:05d}.jpg"), type="jpeg", quality=93)
            if i % 60 == 0:
                print(f"frame {i}/{len(times)}", flush=True)
        await browser.close()
    if only:
        print(f"wrote {len(times)} preview frames to {frames}")
        return
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames / "%05d.jpg"),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(out),
    ], check=True)
    print(f"video written to {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000/teaser/video.html")
    ap.add_argument("--out", default=str(HERE / "operation-sleigh-ride-teaser.mp4"))
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--only", type=float, nargs="*", help="render just these timestamps (seconds) as stills")
    ap.add_argument("--chrome", help="path to a Chrome/Chromium binary to use")
    a = ap.parse_args()
    asyncio.run(record(a.url, Path(a.out), a.fps, a.only, a.chrome))
