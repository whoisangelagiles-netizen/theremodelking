#!/usr/bin/env python3
"""Render Mike's voice over on its own, for an edit that happens in Premiere.

    python scripts/make_vo.py east-bench-intro "We took this master bath ..."
    python scripts/make_vo.py east-bench-intro --file vo.txt

This is the exact read the intro and Shorts builds use, nothing re-tuned:

    model        eleven_multilingual_v2
    settings     stability 0.24, style 0.85, similarity 0.80, speaker boost on
    one take     the whole script in one request, never line by line, so the
                 delivery carries across sentences
    respelling   niche, quartzite, soffit and the rest are respelled for the
                 voice only, the captions keep the real spelling

Out come, in output/:

    [name]-vo.wav   48 kHz stereo, drop it straight on a Premiere audio track
    [name]-vo.srt   captions timed to the read, File > Import in Premiere
    [name]-vo.mp3   the raw take from ElevenLabs

The take is cached by its text and settings, so rerunning the same script costs
nothing. --revoice pays for a fresh take when the read itself was the problem.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
with warnings.catch_warnings():
    warnings.simplefilter("ignore", SyntaxWarning)
    import build_short as bs  # noqa: E402  the one voice recipe, shared


def srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(phrases: list[dict], destination: Path) -> None:
    blocks = []
    for n, phrase in enumerate(phrases, 1):
        words = " ".join(w["text"] for w in phrase["words"])
        blocks.append(f"{n}\n{srt_time(phrase['start'])} --> {srt_time(phrase['end'])}\n{words}\n")
    destination.write_text("\n".join(blocks), encoding="utf-8")


# Both numbers are measured the same way: the end of the last caption card,
# which runs SUB_TAIL past the last word, not the wav length (the wav stops at
# the last word, about 0.3 s sooner). Keep it that way or the yardstick moves.
# The approved East Bench intro read: 43 words in 12.4 s. Mike's pace on the
# walkthroughs sits about here, so it is the yardstick for every take.
REFERENCE_WORDS = 43
REFERENCE_SECONDS = 12.4
REFERENCE_PACE = REFERENCE_WORDS / REFERENCE_SECONDS   # about 3.5 words a second
PACE_TOLERANCE = 0.07                                   # within 7% reads the same


def pace_check(words: int, seconds: float, speed: float) -> float:
    """Say how this take's pace compares with the reference read and, when it
    drags or rushes, the speed that brings it back. Returns the ratio."""
    if words == 0 or seconds <= 0:
        return 1.0
    pace = words / seconds
    ratio = pace / REFERENCE_PACE
    bs.say(f"pace {pace:.2f} words/s, reference {REFERENCE_PACE:.2f} "
           f"({ratio * 100:.0f}% of the reference)")
    if abs(ratio - 1.0) <= PACE_TOLERANCE:
        bs.say("pace OK, matches the reference read")
        return ratio
    # speed scales the delivery roughly linearly, so divide out the gap
    suggested = min(1.2, max(0.7, round(speed / ratio, 2)))
    verdict = "SLUGGISH" if ratio < 1 else "RUSHED"
    bs.say(f"{verdict}: rerun with --speed {suggested} --revoice "
           f"(or trim words if it is rushed). One retake, then report.")
    return ratio


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", help="file name stem, e.g. east-bench-intro")
    parser.add_argument("text", nargs="?", help="the script, in quotes")
    parser.add_argument("--file", type=Path, help="read the script from a text file instead")
    parser.add_argument("--revoice", action="store_true", help="pay for a fresh take")
    parser.add_argument("--stability", type=float, default=bs.VOICE_STABILITY)
    parser.add_argument("--style", type=float, default=bs.VOICE_STYLE)
    parser.add_argument("--similarity", type=float, default=bs.VOICE_SIMILARITY)
    parser.add_argument("--speed", type=float, default=bs.VOICE_SPEED,
                        help="ElevenLabs pace, 0.7 to 1.2, 1.0 natural. Use the value the "
                             "pace check suggests, not a guess")
    args = parser.parse_args()

    if args.file:
        script = args.file.read_text(encoding="utf-8")
    elif args.text:
        script = args.text
    else:
        bs.die("give the script in quotes or with --file")
    script = " ".join(script.split())
    if "—" in script or "–" in script:
        bs.die("the script has a dash in it. Rewrite that sentence, the voice stumbles on them.")

    bs.load_dotenv()
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID")
    if not api_key or not voice_id:
        bs.die("set ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID (Mike's voice), "
               "in the environment or a .env at the repo root. Never commit them.")

    settings = {"stability": args.stability, "style": args.style, "similarity": args.similarity}
    if abs(args.speed - 1.0) > 1e-6:
        settings["speed"] = args.speed
    voiced = bs.respell_for_voice(script)
    key = hashlib.sha1(json.dumps([voiced, settings, voice_id], sort_keys=True)
                       .encode()).hexdigest()[:10]
    work = bs.REPO_ROOT / "work" / "vo"
    take = work / f"{args.name}-{key}.mp3"

    if args.revoice or not take.exists():
        bs.say(f"rendering {len(script.split())} words, stability {settings['stability']}, "
               f"style {settings['style']}, similarity {settings['similarity']}")
        phrases = bs.eleven_tts(voiced, "", "", api_key, voice_id, bs.ELEVEN_DEFAULT_MODEL,
                                take, settings)
    else:
        bs.say(f"reusing {take.name}, the script has not changed")
        phrases = json.loads(take.with_suffix(".phrases.json").read_text(encoding="utf-8"))

    out = bs.OUTPUT
    out.mkdir(parents=True, exist_ok=True)
    mp3 = out / f"{args.name}-vo.mp3"
    wav = out / f"{args.name}-vo.wav"
    srt = out / f"{args.name}-vo.srt"
    mp3.write_bytes(take.read_bytes())
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(take),
                    "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(wav)], check=True)
    write_srt(phrases, srt)

    seconds = phrases[-1]["end"] if phrases else 0.0
    bs.say(f"done, about {seconds:.1f}s")
    pace_check(len(script.split()), seconds, args.speed)
    for path in (wav, srt, mp3):
        bs.say(str(path.relative_to(bs.REPO_ROOT)))


if __name__ == "__main__":
    main()
