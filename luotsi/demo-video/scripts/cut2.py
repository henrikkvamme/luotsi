# /// script
# dependencies = ["pillow"]
# ///
"""The story cut: new table shots around the walk and reach of the concept cut. One ffmpeg run.

uv run scripts/cut2.py edit.json render/out.mp4
edit.json: {"shots": [{"src", "ss", "d", "gain"?, "cutaway"?: {"src", "ss", "at", "d"}}], "captions": [{"text", "at", "d", "x", "y", "size"}]}
"""

import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, FPS = 1920, 1080, 30
FONT = Path.home() / "Library/Fonts/Inter-VariableFont_opsz,wght.ttf"


def probe(path, entry, stream="v:0"):
    command = ["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", f"stream={entry}", "-of", "csv=p=0", str(path)]

    return subprocess.run(command, capture_output=True, text=True, check=False).stdout.strip()


def look(path):
    steps = []

    if "arib-std-b67" in probe(path, "color_transfer") or "smpte2084" in probe(path, "color_transfer"):
        steps.append("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv")

    steps.append(f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p")

    return ",".join(steps)


def caption(item, path):
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    face = ImageFont.truetype(str(FONT), item.get("size", 64))

    try:
        face.set_variation_by_name("Medium")
    except (OSError, ValueError):
        pass

    draw = ImageDraw.Draw(image)
    x, y = item.get("x", 150), item.get("y", 860)
    draw.text((x + 2, y + 3), item["text"], font=face, fill=(0, 0, 0, 150))
    draw.text((x, y), item["text"], font=face, fill=(255, 255, 255, 255))
    image.save(path)


def main():
    edit = json.loads(Path(sys.argv[1]).read_text())
    out = sys.argv[2]
    inputs, graph, joined, clock = [], [], [], 0.0
    music = []

    def add(*arguments):
        inputs.extend(arguments)

        return inputs.count("-i") - 1

    for number, shot in enumerate(edit["shots"]):
        source = ROOT / shot["src"]
        length = shot["d"]
        index = add("-ss", str(shot.get("ss", 0)), "-t", str(length), "-i", str(source))
        fade = shot.get("fade", 0.0)
        video = f"[{index}:v]{look(source)},trim=0:{length},setpts=PTS-STARTPTS"

        if shot.get("vf"):
            video += f",{shot['vf']}"

        if fade:
            video += f",fade=in:st=0:d={fade}"

        if shot.get("out"):
            video += f",fade=out:st={length - shot['out']}:d={shot['out']}"

        graph.append(f"{video}[v{number}]")
        cut = shot.get("cutaway")

        if cut:
            extra = add("-ss", str(cut.get("ss", 0)), "-t", str(cut["d"]), "-i", str(ROOT / cut["src"]))
            graph.append(f"[{extra}:v]{look(ROOT / cut['src'])},setpts=PTS-STARTPTS+{cut['at']}/TB[c{number}]")
            graph.append(f"[v{number}][c{number}]overlay=eof_action=pass:enable='between(t,{cut['at']},{cut['at'] + cut['d']})'[w{number}]")
            name = f"[w{number}]"
        else:
            name = f"[v{number}]"

        if probe(source, "codec_name", "a:0") and not shot.get("mute"):
            sound = f"[{index}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{length},asetpts=PTS-STARTPTS,apad=whole_dur={length}"
            sound += f",volume={shot.get('gain', 1.0)},afade=in:st=0:d=0.06,afade=out:st={length - 0.08}:d=0.08[a{number}]"
        else:
            sound = f"anullsrc=r=48000:cl=stereo,atrim=0:{length}[a{number}]"

        graph.append(sound)
        joined.append(f"{name}[a{number}]")

        if shot.get("music"):
            music.append((clock, clock + length, shot["music"]))

        clock += length

    graph.append(f"{''.join(joined)}concat=n={len(joined)}:v=1:a=1[vcat][acat]")
    last = "[vcat]"

    for number, item in enumerate(edit.get("captions", [])):
        path = ROOT / f"gen/review/caption-{number}.png"
        caption(item, path)
        index = add("-loop", "1", "-t", str(clock), "-i", str(path))
        start, stop = item["at"], item["at"] + item["d"]
        graph.append(f"[{index}:v]format=rgba,fade=in:st={start}:d=0.5:alpha=1,fade=out:st={stop - 0.5}:d=0.5:alpha=1[t{number}]")
        graph.append(f"{last}[t{number}]overlay=enable='between(t,{start},{stop})'[o{number}]")
        last = f"[o{number}]"

    sounds = ["[acat]"]

    for number, (start, stop, gain) in enumerate(music):
        index = add("-ss", str(20 + number * 30), "-t", str(stop - start), "-i", str(ROOT / "gen/audio/music.mp3"))
        graph.append(
            f"[{index}:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain},afade=in:st=0:d=1.2,"
            f"afade=out:st={stop - start - 1.5}:d=1.5,adelay={int(start * 1000)}:all=1[m{number}]"
        )
        sounds.append(f"[m{number}]")

    graph.append(f"{''.join(sounds)}amix=inputs={len(sounds)}:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
    command = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", last, "-map", "[aout]"]
    command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    command += ["-movflags", "+faststart", "-t", str(clock), out]
    subprocess.run(command, check=True)
    print(f"{out}: {clock:.1f} s")


main()
