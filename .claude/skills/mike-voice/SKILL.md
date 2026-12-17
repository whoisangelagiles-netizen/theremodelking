---
name: mike-voice
description: Render Mike's ElevenLabs voice over for The Remodel King when the edit happens in Premiere Pro or any editor outside this repo's builds, an intro read, a Short read, any VO line. Use whenever the user asks for Mike's voice, a VO, a voice over or narration audio to put on a Premiere timeline, or says the generated voice sounds wrong, flat, slow, sluggish, robotic or not like Mike. Always render through scripts/make_vo.py, never call ElevenLabs directly or through a connector, never pick another voice or other settings.
---

# Mike's voice

One command, the same read the intro and Shorts builds use:

```bash
python scripts/make_vo.py [name] --file vo.txt
```

It writes `output/[name]-vo.wav` (48 kHz stereo, for the Premiere audio track),
`output/[name]-vo.srt` (captions timed to the read, File > Import) and the raw
mp3. Same text, same take, no second charge; `--revoice` pays for a new one.

## Never change these

| Setting | Value | Why |
| --- | --- | --- |
| voice | `ELEVENLABS_VOICE_ID`, Mike's clone | any library voice is not Mike |
| model | `eleven_multilingual_v2` | the model the clone was tuned on |
| stability | 0.24 | low lets the delivery move. Mike found higher flat, twice |
| style | 0.85 | the exaggeration dial, most of what stops it sounding bored |
| similarity | 0.80 | close to Mike without copying noise from the samples |
| speaker boost | on | |
| speed | 1.0 unless the pace check says otherwise | the only pace dial, 0.7 to 1.2 |
| takes | the WHOLE script in one request | line by line resets the energy every sentence and sounds stitched |

A read that sounds wrong is almost never fixed by moving these. Fix the text.

## Pace check (every take)

After each render make_vo.py prints the pace in words a second against the
approved East Bench intro read (43 words in 12.4 s, about 3.5 words a second).
Within 7% it says `pace OK`. Outside that it says `SLUGGISH` or `RUSHED` and
gives the exact `--speed` to rerun with. Use that number, once, with
`--revoice`. Never stretch or speed the audio in Premiere instead, it changes
the pitch and the captions drift. If the retake still fails the check, stop
and report both numbers.

## When the read sounds bad, check in this order

1. **Was it made through make_vo.py?** A connector, the ElevenLabs website, or
   a hand built API call uses default settings (stability 0.5, style 0) and
   often a different model, and sounds like a flat, slow announcer. That is the
   usual cause.
2. **Sluggish?** Read the pace check line and do what it says.
3. **Is the voice id Mike's?** Print it and compare with the cloud setup.
4. **Is the text written to be spoken?**
   - Plain sentences, first person, the way Mike talks on the walkthroughs.
   - No dashes of any kind, no ALL CAPS, no rhetorical questions, no
     ellipses, no lists read aloud. The script refuses dashes.
   - Numbers as Mike says them, "two thousand square feet", not "2,000 sq ft".
   - 35 to 45 words for an intro. Longer and it rushes.
5. **A word said wrong?** Add it to `PRONUNCIATION` in `scripts/build_short.py`
   (script spelling on the left, phonetic on the right), commit it, push it.
   Every build then says it right, and captions still show the real word.
6. **Only then** one `--revoice`. Takes vary; one more is cheap. If two fresh
   takes of clean text both sound wrong, stop and report, do not keep paying.

## In Premiere

Put the wav on its own track under the picture, do not stretch or speed it,
and put no effects on the voice. If its level sits off from Mike's dialogue in
the body, match it with clip gain only.
