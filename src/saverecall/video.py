"""Watch a video file on this computer: key frames, cuts and speech."""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

VIDEO_TYPES = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
MAX_SECONDS = 15 * 60
SAMPLES_PER_SECOND = 10
HOOK = (0.0, 0.7, 1.5, 3.0)  # viewers decide in the first seconds, so look closely there
COLUMNS, ROWS, CELL = 4, 3, 270


@dataclass
class Video:
    seconds: float
    width: int
    height: int
    cuts: list[float]
    sheets: list[bytes]  # JPEG contact sheets, each frame stamped with its time
    frame_times: list[float]
    has_audio: bool


def _scan(path: Path) -> tuple[list[float], list[np.ndarray], tuple[int, int], bool]:
    times, small, size = [], [], (0, 0)
    with av.open(str(path)) as media:
        if not media.streams.video:
            raise ValueError("This file has no picture.")
        stream = media.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        due = 0.0
        start = None
        for frame in media.decode(stream):
            if frame.time is None:
                continue
            start = frame.time if start is None else start
            now = frame.time - start
            if now > MAX_SECONDS:
                raise ValueError("This video is longer than 15 minutes. saverecall is made for short videos.")
            size = (frame.width, frame.height)
            if now + 1e-6 >= due:
                times.append(now)
                small.append(frame.reformat(32, 32, "rgb24").to_ndarray().astype(np.int16))
                due = now + 1 / SAMPLES_PER_SECOND
        audio = bool(media.streams.audio)
    if not times:
        raise ValueError("No frames could be read from this file.")
    return times, small, size, audio


def _cuts(times: list[float], small: list[np.ndarray]) -> list[float]:
    """A cut is a jump between two samples that is large, and large next to the movement around it."""
    change = np.array([np.abs(b - a).mean() for a, b in pairwise(small)])
    cuts: list[float] = []
    for i, value in enumerate(change):
        around = np.concatenate([change[max(0, i - 4) : i], change[i + 1 : i + 5]])
        usual = float(np.median(around)) if around.size else 0.0
        if value > 18 and value > 3 * usual and (not cuts or times[i + 1] - cuts[-1] > 0.25):
            cuts.append(round(times[i + 1], 1))
    return cuts


def _pick(seconds: float, cuts: list[float], limit: int) -> list[float]:
    """The hook, the end, frames just after cuts, then the middle of the widest gaps, so no part goes unseen."""
    last = max(seconds - 0.15, 0)
    chosen = sorted({*(t for t in HOOK if t <= last), last})
    shots = [c + 0.2 for c in cuts if c + 0.2 <= last]
    room = max((limit - len(chosen)) * 2 // 3, 0)
    if len(shots) > room:
        shots = [shots[i] for i in np.linspace(0, len(shots) - 1, room).astype(int)]
    for t in shots:
        if all(abs(t - c) >= 0.4 for c in chosen):
            chosen.append(t)
    while len(chosen) < limit:
        chosen.sort()
        gap, start = max(((b - a, a) for a, b in pairwise(chosen)), default=(0, 0))
        if gap < 0.8:
            break
        chosen.append(start + gap / 2)
    return sorted(chosen)


def _frames(path: Path, wanted: list[float]) -> list[tuple[float, Image.Image]]:
    found: list[tuple[float, Image.Image]] = []
    left = list(wanted)
    start = None
    with av.open(str(path)) as media:
        stream = media.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        for frame in media.decode(stream):
            if frame.time is None:
                continue
            start = frame.time if start is None else start
            now = frame.time - start
            if left and now + 1e-6 >= left[0]:
                image = frame.to_image()
                image.thumbnail((CELL, CELL * 2))
                found.append((now, image))
                while left and now + 1e-6 >= left[0]:
                    left.pop(0)
            if not left:
                break
    return found


def _sheets(frames: list[tuple[float, Image.Image]]) -> list[bytes]:
    font = ImageFont.load_default(size=22)
    sheets = []
    for first in range(0, len(frames), COLUMNS * ROWS):
        part = frames[first : first + COLUMNS * ROWS]
        w, h = max(i.width for _, i in part), max(i.height for _, i in part)
        rows = -(-len(part) // COLUMNS)
        sheet = Image.new("RGB", (min(len(part), COLUMNS) * (w + 6), rows * (h + 34)), "white")
        draw = ImageDraw.Draw(sheet)
        for n, (time, image) in enumerate(part):
            x, y = n % COLUMNS * (w + 6), n // COLUMNS * (h + 34)
            draw.text((x + 4, y + 3), f"{time:.1f} s", fill="black", font=font)
            sheet.paste(image, (x, y + 30))
        out = io.BytesIO()
        sheet.save(out, "JPEG", quality=82)
        sheets.append(out.getvalue())
    return sheets


def watch(path: Path, frames: int = 24) -> Video:
    try:
        times, small, (width, height), audio = _scan(path)
        cuts = _cuts(times, small)
        seconds = times[-1] + 1 / SAMPLES_PER_SECOND
        picked = _frames(path, _pick(seconds, cuts, frames))
    except av.error.FFmpegError as error:
        raise ValueError(f"This file could not be read as a video ({error}).") from error
    return Video(round(seconds, 1), width, height, cuts, _sheets(picked), [round(t, 1) for t, _ in picked], audio)


def strip(path: Path, height: int = 190) -> bytes:
    """One JPEG: frames side by side, each from the middle of its equal share of the video."""
    try:
        with av.open(str(path)) as media:
            stream = media.streams.video[0]
            stream.codec_context.thread_type = "AUTO"
            wide, tall = stream.codec_context.width, stream.codec_context.height
            begin = float((stream.start_time or 0) * stream.time_base)
            seconds = (
                float(stream.duration * stream.time_base) if stream.duration else (media.duration or 0) / av.time_base
            )
            count = min(18, max(5, round(10 * tall / wide)))
            cell = round(height * wide / tall)
            sheet = Image.new("RGB", (cell * count, height), "black")
            for n in range(count):
                wanted = begin + (n + 0.5) * seconds / count
                media.seek(int(wanted / stream.time_base), stream=stream)  # lands on the key frame before it
                frame = None
                for frame in media.decode(stream):
                    if frame.time is None or frame.time >= wanted:
                        break
                if frame:
                    sheet.paste(frame.to_image(width=cell, height=height), (n * cell, 0))
    except av.error.FFmpegError as error:
        raise ValueError(f"This file could not be read as a video ({error}).") from error
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=80)
    return out.getvalue()


@lru_cache(maxsize=1)
def _model():
    from faster_whisper import WhisperModel

    return WhisperModel(os.environ.get("SAVERECALL_MODEL", "small"), device="cpu", compute_type="int8")


def speech_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    return True


def _sound(path: Path) -> np.ndarray:
    """The sound track as the speech model wants it: 16 kHz, one channel, -1 to 1."""
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    parts = []
    with av.open(str(path)) as media:
        for frame in media.decode(media.streams.audio[0]):
            parts += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
    parts += [f.to_ndarray().reshape(-1) for f in resampler.resample(None)]
    return np.concatenate(parts).astype(np.float32) / 32768


def transcribe(path: Path) -> list[dict]:
    """Speech with start times. Silence and music are filtered out, so they are not turned into invented words."""
    segments, _ = _model().transcribe(_sound(path), vad_filter=True, condition_on_previous_text=False)
    return [{"at": round(s.start, 1), "text": s.text.strip()} for s in segments if s.no_speech_prob < 0.7]
