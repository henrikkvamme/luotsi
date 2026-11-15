# /// script
# dependencies = ["numpy", "opencv-python-headless", "pillow"]
# ///
"""The explainer animation and the end card of the story cut. Writes render/explainer.mp4 and render/card.mp4."""

import math
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, FPS = 1920, 1080, 30
TINT = (240, 185, 166)
FONTS = Path.home() / "Library/Fonts"


def font(size, weight="Medium", mono=False):
    face = ImageFont.truetype(str(FONTS / ("GeistMono[wght].ttf" if mono else "Inter-VariableFont_opsz,wght.ttf")), size)

    try:
        face.set_variation_by_name(weight)
    except (OSError, ValueError):
        pass

    return face


def smooth(low, high, value):
    part = min(max((value - low) / (high - low), 0), 1)

    return part * part * (3 - 2 * part)


def writer(path):
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    command += ["-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(path)]

    return subprocess.Popen(command, stdin=subprocess.PIPE)


PLACES = []
TABLE = (1090, 755)
STEPS = [
    (0.0, "01", "SCAN", "One walk becomes a 3D map.", "Depth Anything 3"),
    (2.2, "02", "UNDERSTAND", "Every place gets a meaning.", "Claude vision + SigLIP 2 embeddings"),
    (4.4, "03", "FIND", "Ask for anything.", "Text search in the 3D map"),
    (6.4, "04", "REACH", "Then it guides the hand.", "Live vision on the glasses camera"),
]
LENGTH = 8.8


def ring(draw, centre, radius, alpha, width=3):
    x, y = centre
    draw.ellipse([x - radius, y - radius * 0.45, x + radius, y + radius * 0.45], outline=(*TINT, int(255 * alpha)), width=width)


def explainer():
    world = cv2.cvtColor(cv2.imread(str(ROOT / "render/map2a/f-00290.png")), cv2.COLOR_BGR2RGB).astype(np.float32)
    reach = cv2.VideoCapture(str(ROOT / "raw/glasses-pov-app.mov"))
    reach.set(cv2.CAP_PROP_POS_MSEC, 62500)
    _, shot = reach.read()
    shot = cv2.cvtColor(shot, cv2.COLOR_BGR2RGB)
    card_h = 760
    card_w = int(card_h * shot.shape[1] / shot.shape[0])
    shot = Image.fromarray(cv2.resize(shot, (card_w, card_h), interpolation=cv2.INTER_AREA))
    mask = Image.new("L", (card_w, card_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, card_w, card_h], 36, fill=255)
    yy, xx = np.mgrid[0:H, 0:W]
    reach_map = np.hypot(xx - TABLE[0], (yy - TABLE[1]) * 1.6)
    pipe = writer(ROOT / "render/explainer.mp4")

    for index in range(int(LENGTH * FPS)):
        t = index / FPS
        film = int(np.clip(15 + t / 6.4 * 255, 0, 371))
        world = cv2.cvtColor(cv2.imread(str(ROOT / f"render/map3a/f-{film:05d}.png")), cv2.COLOR_BGR2RGB).astype(np.float32)
        dim = 0.8 - 0.45 * smooth(6.3, 7.0, t)
        frame = Image.fromarray((world * dim).astype(np.uint8)).convert("RGBA")
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        found = smooth(4.9, 5.6, t)

        for number, (centre, name) in enumerate(PLACES):
            start = 2.4 + number * 0.22
            show = smooth(start, start + 0.4, t) * (1 - smooth(6.3, 6.9, t))

            if show <= 0:
                continue

            keep = show * (1 if number == 0 else 1 - 0.75 * found)
            ring(draw, centre, 26 + 34 * show + (10 * math.sin(t * 5) * found if number == 0 else 0), keep)
            draw.ellipse([centre[0] - 6, centre[1] - 4, centre[0] + 6, centre[1] + 4], fill=(*TINT, int(255 * keep)))
            draw.text((centre[0] + 78, centre[1] - 16), name, font=font(28, mono=True), fill=(255, 255, 255, int(235 * keep)))

        ask = smooth(4.5, 4.9, t) * (1 - smooth(6.3, 6.9, t))

        if ask > 0:
            box = [150, 300, 520, 376]
            draw.rounded_rectangle(box, 38, fill=(12, 12, 12, int(235 * ask)), outline=(255, 255, 255, int(110 * ask)), width=2)
            draw.text((186, 318), '"energy drink"', font=font(32), fill=(255, 255, 255, int(255 * ask)))
            dots = 46
            reached = int(dots * found)

            for dot in range(reached):
                part = dot / (dots - 1)
                x = 520 + 420 * part
                y = 338 - 90 * math.sin(math.pi * part)
                draw.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(*TINT, int(255 * ask)))

        frame = Image.alpha_composite(frame, layer)
        hand = smooth(6.5, 7.1, t)

        if hand > 0:
            panel = shot.copy()
            pen = ImageDraw.Draw(panel, "RGBA")
            can = (352, 358, 386, 414)
            grow = 0

            if grow > 0:
                pad = 30 * (1 - grow)
                pen.rounded_rectangle([can[0] - pad, can[1] - pad, can[2] + pad, can[3] + pad], 8, outline=(*TINT, int(255 * grow)), width=4)
                pen.text((can[0] - 150, can[1] - 44), "energy drink", font=font(22, mono=True), fill=(255, 255, 255, int(255 * grow)))

            tip = (150 + 170 * smooth(7.2, 8.4, t), 700 - 240 * smooth(7.2, 8.4, t))
            line = 0

            for dot in range(14):
                part = dot / 13
                x = tip[0] + ((can[0] + can[2]) / 2 - tip[0]) * part
                y = tip[1] + ((can[1] + can[3]) / 2 - tip[1]) * part
                pen.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(255, 255, 255, int(230 * line)))

            pen.ellipse([tip[0] - 16, tip[1] - 16, tip[0] + 16, tip[1] + 16], outline=(255, 255, 255, int(255 * line)), width=4)
            faded = mask.point(lambda value: int(value * hand))
            frame.paste(panel, (W - card_w - 230, int((H - card_h) / 2 + 30 * (1 - hand))), faded)

        text = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        write = ImageDraw.Draw(text)

        for number, (start, digits, word, line, model) in enumerate(STEPS):
            end = STEPS[number + 1][0] if number + 1 < len(STEPS) else LENGTH
            show = smooth(start, start + 0.35, t) * (1 - smooth(end - 0.3, end, t))

            if show <= 0:
                continue

            lift = 14 * (1 - show)
            write.text((150, 800 + lift), f"{digits}  {word}", font=font(26, mono=True), fill=(*TINT, int(255 * show)))
            write.text((150, 846 + lift), line, font=font(62), fill=(255, 255, 255, int(255 * show)))
            write.text((150, 936 + lift), model, font=font(26, mono=True), fill=(255, 255, 255, int(150 * show)))

        for number in range(len(STEPS)):
            lit = t >= STEPS[number][0]
            write.rounded_rectangle([150 + number * 58, 760, 196 + number * 58, 764], 2, fill=(255, 255, 255, 255 if lit else 70))

        frame = Image.alpha_composite(frame, text).convert("RGB")
        edge = smooth(0, 0.4, t) * (1 - smooth(LENGTH - 0.4, LENGTH, t))
        pipe.stdin.write((np.asarray(frame, np.float32) * edge).astype(np.uint8).tobytes())

    pipe.stdin.close()
    pipe.wait()


def card():
    lockup = Image.open(ROOT.parent / "public/brand/lockup.png").convert("RGB").resize((1000, 500), Image.LANCZOS)
    base = Image.new("RGB", (W, H), (5, 5, 5))
    base.paste(lockup, ((W - 1000) // 2, 150))
    draw = ImageDraw.Draw(base)
    lines = [
        (640, "So he does not have to ask.", font(54), (255, 255, 255)),
        (730, "Luotsi is Finnish for a harbour pilot: the one who guides you in.", font(28, "Regular"), (170, 170, 170)),
        (980, "Recorded live with the Luotsi app on Ray-Ban Meta glasses. Aleksi is played by a team member. Junction 2026.", font(20, mono=True), (120, 120, 120)),
    ]

    for y, words, face, colour in lines:
        draw.text(((W - draw.textlength(words, font=face)) / 2, y), words, font=face, fill=colour)

    still = np.asarray(base, np.float32)
    pipe = writer(ROOT / "render/card.mp4")
    length = 5.0

    for index in range(int(length * FPS)):
        t = index / FPS
        pipe.stdin.write((still * smooth(0, 0.6, t) * (1 - smooth(length - 0.7, length - 0.05, t))).astype(np.uint8).tobytes())

    pipe.stdin.close()
    pipe.wait()


explainer()
card()
