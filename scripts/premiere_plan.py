#!/usr/bin/env python3
"""Records every decision build_short.py makes for one Short and writes it out
as a Premiere Pro build plan, output/[slug]-short-[n]-premiere.json.

build_short.py still renders the finished MP4 exactly as before. This module
only listens: stage_assemble hands it each shot, overlay, the end card and the
audio layers as they are made, and write() turns that into a timeline a
Premiere session can rebuild layer by layer and keep editable.

Conventions in the plan, so the Premiere side never has to guess:

- Times are seconds. timeline_in/out are on the Short's sequence, source_in/out
  are in the clip's own media.
- The sequence is 1080x1920 at 30 fps.
- Every overlay PNG is a full canvas 1080x1920 frame with transparency. It goes
  in at Scale 100 and Position 540,960, nothing to place.
- Footage carries Premiere Motion values: scale is percent of the media's own
  size, position is the sequence pixel where the media's centre sits, which is
  Premiere's default anchor point. A pan is two keyframes with ease in and out,
  which matches the smoothstep the ffmpeg render uses.
- Gains are dB, as Premiere's Audio Gain and clip volume take them.
- Every shot also names the fully rendered clip from the ffmpeg build
  (rendered_fallback). It has captions and the logo burned in. Use it only when
  a shot cannot be rebuilt, and say so.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

W, H, FPS = 1080, 1920, 30
CENTRE = [W / 2, H / 2]

_plan: dict | None = None
_root: Path | None = None


def _media(path: Path | str | None) -> dict | None:
    if not path:
        return None
    path = Path(path).resolve()
    rel = None
    if _root is not None:
        try:
            rel = path.relative_to(_root).as_posix()
        except ValueError:
            rel = None
    return {"path": str(path), "repo_path": rel}


def _r(value: float) -> float:
    return round(float(value), 3)


def _db(level: float) -> float | None:
    return None if level <= 0 else round(20 * math.log10(level), 1)


def _track(name: str, role: str) -> dict:
    for track in _plan["video_tracks"] + _plan["audio_tracks"]:
        if track["track"] == name:
            return track
    track = {"track": name, "role": role, "clips": []}
    (_plan["audio_tracks"] if name.startswith("A") else _plan["video_tracks"]).append(track)
    return track


def begin(root: Path, slug: str, index: int, source: Path, src_w: int, src_h: int,
          short: dict, guide: dict, title: str | None) -> None:
    """Start a plan for one Short. Called once at the top of stage_assemble."""
    global _plan, _root
    _root = root
    _plan = {
        "format": "remodel-king-short-premiere-plan",
        "version": 1,
        "built": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "slug": slug,
        "short": index,
        "working_title": short.get("working_title"),
        "linked_long_video_title": title,
        "sequence": {"name": f"{slug} Short {index}", "width": W, "height": H,
                     "fps": FPS, "duration": None},
        "source": {**_media(source), "width": src_w, "height": src_h},
        "video_tracks": [],
        "audio_tracks": [],
        "notes": [],
    }
    for name, role in (("V1", "picture"), ("V2", "annotations"), ("V3", "captions"),
                       ("V4", "end card"), ("V5", "end card arrow"), ("V6", "logo"),
                       ("A1", "voice"), ("A2", "sound effects"), ("A3", "music")):
        _track(name, role)


def active() -> bool:
    return _plan is not None


def footage_motion(src_w: int, src_h: int, window: tuple[int, int, int, int]) -> dict:
    """Premiere Scale and Position that show exactly this crop window full frame."""
    crop_w, crop_h, x0, y0 = window
    s = W / crop_w
    return {"scale": _r(s * 100),
            "position": [_r(W / 2 + (src_w / 2 - (x0 + crop_w / 2)) * s),
                         _r(H / 2 + (src_h / 2 - (y0 + crop_h / 2)) * s)]}


def pan_motion(src_w: int, src_h: int, c_from: float, c_to: float) -> tuple[dict, dict]:
    """The ffmpeg pan scales the source to the full 1920 height and slides a
    1080 window from one centre to the other, clamped to the frame edges."""
    s = H / src_h
    iw = src_w * s

    def at(c: float) -> dict:
        left = max(0.0, min(iw - W, c * iw - W / 2))
        return {"scale": _r(s * 100), "position": [_r(iw / 2 - left), _r(H / 2)]}
    return at(c_from), at(c_to)


def shot(number: int, numbers: list[int], vo: list[str], kind: str, media: Path,
         source_in: float, duration: float, timeline_in: float,
         motion: dict | None, keyframes: list[dict] | None, overlays: dict,
         rendered: Path, notes: str = "", warnings: list[str] | None = None) -> None:
    """One shot on V1, plus its overlays on V2 and V3, from render_scene's output."""
    if _plan is None:
        return
    out = timeline_in + duration
    clip = {"name": f"scene {'+'.join(str(n) for n in numbers)}",
            "scenes": numbers, "kind": kind, "media": _media(media),
            "source_in": _r(source_in), "source_out": _r(source_in + duration),
            "timeline_in": _r(timeline_in), "timeline_out": _r(out),
            "vo": vo, "notes": notes, "rendered_fallback": _media(rendered),
            "audio": "unlinked, the original location audio is not used"}
    if keyframes:
        clip["keyframes"] = [{**k, "t": _r(timeline_in + k["t"])} for k in keyframes]
        clip["interpolation"] = "ease in and ease out"
    else:
        clip.update(motion or {"scale": 100.0, "position": CENTRE})
    if warnings:
        clip["warnings"] = warnings
    _track("V1", "picture")["clips"].append(clip)

    ann = overlays.get("annotation")
    if ann:
        settle = float(overlays.get("settle") or 0.0)
        _track("V2", "annotations")["clips"].append({
            "name": f"arrows and boxes, scene {number}", "media": _media(ann),
            "timeline_in": _r(timeline_in + settle), "timeline_out": _r(out),
            "scale": 100.0, "position": CENTRE})
    if overlays.get("overlay_mov"):
        _track("V2", "annotations")["clips"].append({
            "name": f"branded overlay, scene {number}", "media": _media(overlays["overlay_mov"]),
            "timeline_in": _r(timeline_in), "timeline_out": _r(out),
            "scale": 100.0, "position": CENTRE})
    captions = _track("V3", "captions")["clips"]
    if overlays.get("label"):
        captions.append({"name": f"label, scene {number}", "media": _media(overlays["label"]),
                         "timeline_in": _r(timeline_in), "timeline_out": _r(out),
                         "scale": 100.0, "position": CENTRE})
    for png, start, end in overlays.get("labels") or []:
        captions.append({"name": f"label, scene {number}", "media": _media(png),
                         "timeline_in": _r(timeline_in + start),
                         "timeline_out": _r(min(out, timeline_in + end)),
                         "scale": 100.0, "position": CENTRE})
    for png, start, end in overlays.get("subtitles") or []:
        captions.append({"name": f"caption, scene {number}", "media": _media(png),
                         "timeline_in": _r(timeline_in + start),
                         "timeline_out": _r(min(out, timeline_in + end)),
                         "scale": 100.0, "position": CENTRE})


def end_card(timeline_in: float, seconds: float, media: Path, source_in: float,
             motion: dict, card_png: Path | None, arrow_mov: Path | None,
             animation: Path | None, closing_clip: Path | None, title: str | None,
             rendered: Path) -> None:
    if _plan is None:
        return
    out = timeline_in + seconds
    if closing_clip is not None:
        _track("V1", "picture")["clips"].append({
            "name": "end card", "kind": "closing clip", "media": _media(closing_clip),
            "source_in": 0.0, "source_out": _r(seconds),
            "timeline_in": _r(timeline_in), "timeline_out": _r(out),
            "scale": 100.0, "position": CENTRE, "rendered_fallback": _media(rendered)})
        return
    _track("V1", "picture")["clips"].append({
        "name": "end card footage", "kind": "footage", "media": _media(media),
        "source_in": _r(source_in), "source_out": _r(source_in + seconds),
        "timeline_in": _r(timeline_in), "timeline_out": _r(out), **motion,
        "audio": "unlinked, the original location audio is not used",
        "rendered_fallback": _media(rendered)})
    if animation is not None:
        _track("V4", "end card")["clips"].append({
            "name": "end card animation", "media": _media(animation),
            "timeline_in": _r(timeline_in), "timeline_out": _r(out),
            "scale": 100.0, "position": CENTRE})
    elif card_png is not None:
        _track("V4", "end card")["clips"].append({
            "name": "tap card" if title else "sticker card", "media": _media(card_png),
            "timeline_in": _r(timeline_in), "timeline_out": _r(out),
            "scale": 100.0, "position": CENTRE,
            "title_on_card": title,
            "check": "the title on the card must match the long video's YouTube title exactly"})
    if arrow_mov is not None:
        _track("V5", "end card arrow")["clips"].append({
            "name": "looped arrow", "media": _media(arrow_mov),
            "timeline_in": _r(timeline_in), "timeline_out": _r(out),
            "scale": 100.0, "position": CENTRE})


def logo(watermark: Path | None, total: float) -> None:
    if _plan is None or watermark is None:
        return
    _track("V6", "logo")["clips"].append({
        "name": "logo bug", "media": _media(watermark),
        "timeline_in": 0.0, "timeline_out": _r(total),
        "scale": 100.0, "position": CENTRE})


def audio(name: str, track: str, media: Path, timeline_in: float, source_in: float,
          duration: float | None, gain: float, loop: bool = False) -> None:
    if _plan is None or media is None:
        return
    clip = {"name": name, "media": _media(media), "timeline_in": _r(timeline_in),
            "source_in": _r(source_in), "gain_db": _db(gain)}
    if duration is not None:
        clip["timeline_out"] = _r(timeline_in + duration)
    if loop:
        clip["loop"] = "repeat the file until timeline_out"
    _track(track, {"A1": "voice", "A2": "sound effects", "A3": "music"}[track])["clips"].append(clip)


def note(text: str) -> None:
    if _plan is not None:
        _plan["notes"].append(text)


def write(destination: Path, total: float, reference: Path, location_gain: float) -> Path | None:
    global _plan
    if _plan is None:
        return None
    _plan["sequence"]["duration"] = _r(total)
    _plan["reference_render"] = _media(reference)
    _plan["location_audio"] = ("muted, leave every footage clip's own audio off"
                               if location_gain <= 0 else
                               f"keep each footage clip's own audio at {_db(location_gain)} dB")
    _plan["export"] = {"format": "H.264", "width": W, "height": H, "fps": FPS,
                       "audio": "AAC 48 kHz stereo 192 kbps",
                       "target": "match the reference render, 3.5 Mbps cap keeps a 60s Short near 25MB"}
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(_plan, indent=2), encoding="utf-8")
    _plan = None
    return destination
