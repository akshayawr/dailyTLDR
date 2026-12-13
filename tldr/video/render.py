"""
Turns a timeline (see scenes.py) and the podcast's sound into an .mp4.

It opens page.html in an invisible browser, moves it to each moment of the video,
takes a picture, and hands the pictures to ffmpeg. Several browsers each do a
part of the video at the same time, because there are thousands of frames.
"""

import json
import math
import os
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

PAGE = Path(__file__).with_name("page.html")
WIDTH, HEIGHT = 1080, 1920
FRAMES_PER_SECOND = 25
COVER_AT = 3  # seconds into the video: the title, once the sun has risen


class RenderError(Exception):
    pass


def fill_page(timeline):
    """The page with the timeline put in. "<" is written as a code, so a headline can't end the script early."""
    data = json.dumps(timeline, ensure_ascii=False).replace("<", "\\u003c")
    return PAGE.read_text(encoding="utf-8").replace("/*TIMELINE*/null", data)


def split_frames(total, workers):
    """Divide frames 0..total into one range per worker: (10, 3) -> [(0, 4), (4, 8), (8, 10)]."""
    size = math.ceil(total / workers)
    return [(start, min(start + size, total)) for start in range(0, total, size)]


def run_ffmpeg(arguments, **options):
    import imageio_ffmpeg  # only installed where videos are made
    return subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *map(str, arguments)], **options)


def open_page(playwright, page_file):
    browser = playwright.chromium.launch()
    page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
    page.goto(Path(page_file).as_uri())
    page.evaluate("document.fonts.ready.then(() => true)")
    page.evaluate("Promise.all([...document.images].map(image => image.decode().catch(() => {}))).then(() => true)")
    return browser, page


def render_part(page_file, first, last, output):
    """Draw frames first..last (not including last) into a silent video."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser, page = open_page(playwright, page_file)
        ffmpeg = run_ffmpeg(["-f", "image2pipe", "-c:v", "mjpeg", "-framerate", FRAMES_PER_SECOND, "-i", "pipe:0",
                             # Pictures and videos store colours differently. This converts them properly,
                             # so the video looks the same on every phone.
                             "-vf", "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
                             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                             "-c:v", "libx264", "-preset", "medium", "-crf", "21",
                             # Moving photos make big files, so cap the size: 2.5 minutes stays under Telegram's 50 MB.
                             "-maxrate", "2200k", "-bufsize", "4400k",
                             "-threads", "1", output], stdin=subprocess.PIPE)
        for frame in range(first, last):
            page.evaluate("time => seek(time)", frame / FRAMES_PER_SECOND)
            ffmpeg.stdin.write(page.screenshot(type="jpeg", quality=93))
        ffmpeg.stdin.close()
        if ffmpeg.wait() != 0:
            raise RenderError("ffmpeg couldn't make part of the video")
        browser.close()
    return output


def web_version(video):
    """A smaller copy of a finished video for the website, and its cover picture (a .jpg). All as bytes."""
    with tempfile.TemporaryDirectory() as folder:
        original, small, cover = (Path(folder) / name for name in ("original.mp4", "small.mp4", "cover.jpg"))
        original.write_bytes(video)
        for arguments in (
            ["-i", original, "-vf", "scale=720:-2", "-c:v", "libx264", "-preset", "slow", "-crf", "27",
             "-maxrate", "900k", "-bufsize", "1800k", "-c:a", "copy", "-movflags", "+faststart", small],
            ["-ss", COVER_AT, "-i", original, "-frames:v", "1", "-vf", "scale=720:-2", "-q:v", "4", cover],
        ):
            if run_ffmpeg(arguments).wait() != 0:
                raise RenderError("ffmpeg couldn't make the website's version")
        return small.read_bytes(), cover.read_bytes()


def render_video(timeline, mp3, output, workers=None):
    """Make the whole video, with sound, as the file `output`."""
    workers = workers or min(os.cpu_count() or 2, 8)
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        page_file = folder / "page.html"
        page_file.write_text(fill_page(timeline), encoding="utf-8")
        (folder / "sound.mp3").write_bytes(mp3)

        ranges = split_frames(math.ceil(timeline["seconds"] * FRAMES_PER_SECOND), workers)
        with ProcessPoolExecutor(len(ranges)) as pool:
            jobs = [pool.submit(render_part, page_file, first, last, folder / f"part{n}.mp4")
                    for n, (first, last) in enumerate(ranges)]
            parts = [job.result() for job in jobs]

        (folder / "parts.txt").write_text("".join(f"file '{part}'\n" for part in parts))
        # Join the parts and add the sound (plus silence, as the last scene is held a moment longer).
        joined = run_ffmpeg(["-f", "concat", "-safe", "0", "-i", folder / "parts.txt", "-i", folder / "sound.mp3",
                             "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", "apad", "-c:a", "aac", "-b:a", "128k",
                             "-shortest", "-movflags", "+faststart", output])
        if joined.wait() != 0:
            raise RenderError("ffmpeg couldn't join the video")
