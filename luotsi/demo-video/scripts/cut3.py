# /// script
# dependencies = ["pillow"]
# ///
"""The real walk: the third-person camera and the app's glasses recording side by side, in sync.

uv run scripts/cut3.py render/walk3.mp4
"""

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, FPS = 1920, 1080, 30
FONTS = Path.home() / "Library/Fonts"
LAG = 1.8
WIDE = (60, 196, 1220, 686)
POV = (1340, 60, 540, 960)
TINT = (240, 185, 166)
SEGMENTS = [
    (1.8, 10.9, False),
    (21.0, 27.0, False),
    (37.3, 41.6, False),
    (47.3, 50.2, False),
    (52.3, 54.8, True),
    (57.2, 67.4, False),
    (70.3, 74.2, False),
]
CAPTIONS = [("Aleksi is blind.", 0.4, 3.4), ("He asks his glasses for a drink.", 3.8, 7.6)]


def font(size, mono=False):
    face = ImageFont.truetype(str(FONTS / ("GeistMono[wght].ttf" if mono else "Inter-VariableFont_opsz,wght.ttf")), size)

    try:
        face.set_variation_by_name("Medium")
    except (OSError, ValueError):
        pass

    return face


def plate(path):
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.text((60, 58), "Luotsi", font=font(54), fill=(255, 255, 255, 255))
    draw.ellipse([60, 158, 70, 168], fill=(*TINT, 255))
    draw.text((82, 152), "THIRD PERSON", font=font(20, mono=True), fill=(255, 255, 255, 170))
    draw.ellipse([POV[0], 28, POV[0] + 10, 38], fill=(*TINT, 255))
    draw.text((POV[0] + 22, 22), "LIVE APP - RAY-BAN META CAMERA", font=font(20, mono=True), fill=(255, 255, 255, 170))
    draw.text((60, 1010), "REAL APP. REAL VOICE. NOTHING ADDED TO THE PICTURE.", font=font(18, mono=True), fill=(255, 255, 255, 110))
    image.save(path)


def line(text, path):
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(image).text((60, 912), text, font=font(58), fill=(255, 255, 255, 255))
    image.save(path)


def main():
    out = sys.argv[1]
    inputs, graph, joined, clock = [], [], [], 0.0

    def add(*arguments):
        inputs.extend(arguments)

        return inputs.count("-i") - 1

    for number, (start, end, room) in enumerate(SEGMENTS):
        length = end - start
        wide = add("-ss", f"{start - LAG:.3f}", "-t", f"{length:.3f}", "-i", str(ROOT / "raw/third-person-walk.mp4"))
        pov = add("-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(ROOT / "raw/glasses-pov-app.mov"))
        graph.append(f"color=c=0x050505:s={W}x{H}:r={FPS}:d={length}[b{number}]")
        graph.append(f"[{wide}:v]fps={FPS},scale={WIDE[2]}:{WIDE[3]}:flags=lanczos,unsharp=5:5:0.6,eq=contrast=1.05:saturation=1.08,setsar=1[w{number}]")
        graph.append(f"[{pov}:v]fps={FPS},scale={POV[2]}:{POV[3]}:flags=lanczos,setsar=1[p{number}]")
        graph.append(f"[b{number}][w{number}]overlay={WIDE[0]}:{WIDE[1]}:shortest=1[x{number}]")
        graph.append(
            f"[x{number}][p{number}]overlay={POV[0]}:{POV[1]},trim=0:{length},setpts=PTS-STARTPTS,"
            f"fade=in:st=0:d=0.2,fade=out:st={length - 0.2}:d=0.2,format=yuv420p[v{number}]"
        )
        source, gain = (wide, 2.2) if room else (pov, 1.0)
        graph.append(
            f"[{source}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{length},asetpts=PTS-STARTPTS,apad=whole_dur={length},"
            f"volume={gain},afade=in:st=0:d=0.1,afade=out:st={length - 0.12}:d=0.12[a{number}]"
        )
        joined.append(f"[v{number}][a{number}]")
        clock += length

    graph.append(f"{''.join(joined)}concat=n={len(joined)}:v=1:a=1[vcat][aout]")
    review = ROOT / "gen/review"
    plate(review / "plate.png")
    index = add("-loop", "1", "-t", str(clock), "-i", str(review / "plate.png"))
    graph.append(f"[vcat][{index}:v]overlay[o]")
    last = "[o]"

    for number, (text, start, stop) in enumerate(CAPTIONS):
        path = review / f"line-{number}.png"
        line(text, path)
        index = add("-loop", "1", "-t", str(clock), "-i", str(path))
        graph.append(f"[{index}:v]format=rgba,fade=in:st={start}:d=0.4:alpha=1,fade=out:st={stop - 0.4}:d=0.4:alpha=1[t{number}]")
        graph.append(f"{last}[t{number}]overlay=enable='between(t,{start},{stop})'[c{number}]")
        last = f"[c{number}]"

    command = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", last, "-map", "[aout]"]
    command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", str(clock), out]
    subprocess.run(command, check=True)
    print(f"{out}: {clock:.1f} s")


main()
