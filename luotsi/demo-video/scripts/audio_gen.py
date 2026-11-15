# /// script
# requires-python = ">=3.11"
# ///
"""Generate the voice lines, sound effects and music in audio/lines.json with ElevenLabs.

Output: gen/audio/<id>.mp3. A file that exists is kept: delete it to make a new take.
Run: ELEVEN_KEY=$(op read 'op://Agents/zipzvf4tmyjnlolbtc5deldvsi/credential') uv run scripts/audio_gen.py [voice|effects|music]
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parent.parent
spec = json.loads((root / "audio" / "lines.json").read_text())
out = root / "gen" / "audio"
out.mkdir(parents=True, exist_ok=True)
api = "https://api.elevenlabs.io/v1"
kinds = sys.argv[1:] or ["voice", "effects", "music"]


def post(path, body, file):
    if file.exists():
        print("keep", file.name)
        return

    request = urllib.request.Request(
        f"{api}/{path}",
        data=json.dumps(body).encode(),
        headers={"xi-api-key": os.environ["ELEVEN_KEY"], "Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            file.write_bytes(response.read())
        print("made", file.name)
    except urllib.error.HTTPError as error:
        print("FAILED", file.name, error.code, error.read()[:400].decode(errors="replace"))


if "voice" in kinds:
    for line in spec["lines"]:
        post(
            f"text-to-speech/{spec['voices'][line['voice']]}?output_format=mp3_44100_128",
            {"model_id": spec["model"], "text": line["text"]},
            out / f"{line['id']}.mp3",
        )

if "effects" in kinds:
    for effect in spec["effects"]:
        post(
            "sound-generation?output_format=mp3_44100_128",
            {"duration_seconds": effect["seconds"], "prompt_influence": 0.5, "text": effect["text"]},
            out / f"{effect['id']}.mp3",
        )

if "music" in kinds:
    music = spec["music"]
    post(
        "music?output_format=mp3_44100_128",
        {"music_length_ms": music["seconds"] * 1000, "prompt": music["text"]},
        out / f"{music['id']}.mp3",
    )
