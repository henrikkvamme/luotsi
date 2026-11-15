# /// script
# requires-python = ">=3.11"
# dependencies = ["opencv-python-headless>=4.10", "numpy", "pillow>=10"]
# ///
"""Build the demo video: picture, overlays, captions and sound.

Run: uv run scripts/build.py render/luotsi-demo-v1.mp4
Stills only: uv run scripts/build.py stills 1,9,12,21,25,30,38,44,49
"""

import functools
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
import pov

root = Path(__file__).resolve().parent.parent
W, H, FPS, RATE = 1920, 1080, 30, 48000
PANEL = 608
SHIFT = 304
GOLD = (240, 185, 166)
AMBER = (255, 255, 255)
WHITE = (244, 244, 240)

RISE, RISE_FADE, MAP_GO, SPLIT, WAIT, GO, SHELF, CODA, CARD, END = 8.0, 13.2, 13.7, 21.7, 25.9, 30.4, 36.9, 43.8, 48.8, 53.8
MAP_KEYS = [(RISE_FADE, 9.0), (MAP_GO, 9.0), (SPLIT, 19.4), (WAIT, 23.46), (GO, 23.46), (SHELF, 29.75), (CODA, 32.73)]
WALK_KEYS = [(SPLIT, 6.0), (WAIT, 9.3), (GO, 11.5), (SHELF, 18.0)]
HAND_KEYS = [(SHELF, 24.5), (CODA, 30.0)]
C = 4.32
CAN_KEYS = [(25.0, 170, 35), (25.5, 150, 30), (26.0, 140, 30), (26.5, 150, 30), (27.0, 150, 80), (27.5, 150, 150), (28.0, 180, 165), (28.5, 190, 170), (29.0, 225, 165), (29.5, 210, 40)]
TIP_KEYS = [(25.6, 170, 460), (26.0, 170, 385), (26.5, 195, 330), (27.0, 135, 315), (27.25, 150, 200), (27.5, 165, 85), (28.0, 170, 150), (28.5, 185, 160), (29.0, 225, 160)]
GRAB = 28.6

VOICE = [
    (6.0, "actor-ask", "actor", "Hey Luotsi. Find me an energy drink."),
    (17.1, "a1-route", "luotsi", "Energy drink cooler. Thirty metres. I will guide you."),
    (22.6, "a2-forward", "luotsi", "Walk forward."),
    (24.3, "a3-left", "luotsi", "A little left."),
    (26.3, "a4-wait", "luotsi", "Wait. Someone is crossing."),
    (29.6, "a5-clear", "luotsi", "Clear. Go on."),
    (34.7, "a6-cooler", "luotsi", "The cooler is in front of you."),
    (37.2, "a7-shelf", "luotsi", "Top shelf. To the right."),
    (39.5, "a8-higher", "luotsi", "A little higher."),
    (42.1, "a9-got", "luotsi", "You have it."),
]
LENGTH = {"actor-ask": 2.4, "a1-route": 4.0, "a2-forward": 1.12, "a3-left": 1.36, "a4-wait": 2.24, "a5-clear": 1.6, "a6-cooler": 1.76, "a7-shelf": 2.0, "a8-higher": 1.52, "a9-got": 0.88}
TITLES = [(0.5, 2.7, "He cannot see this room."), (3.0, 5.2, "His glasses can.")]


def smooth(low, high, value):
    part = float(np.clip((value - low) / (high - low), 0, 1))

    return part * part * (3 - 2 * part)


def keyed(keys, t):
    return float(np.interp(t, [key[0] for key in keys], [key[1] for key in keys]))


def keyed2(keys, t):
    times = [key[0] for key in keys]

    return np.array([np.interp(t, times, [key[1] for key in keys]), np.interp(t, times, [key[2] for key in keys])]) * C


class Clip:
    def __init__(self, path, size=(W, H)):
        self.size = size
        self.process = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={FPS},scale={size[0]}:{size[1]}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE,
        )
        self.at = -1
        self.frame = None

    def get(self, index):
        while self.at < index:
            raw = self.process.stdout.read(self.size[0] * self.size[1] * 3)

            if len(raw) < self.size[0] * self.size[1] * 3:
                break

            self.frame = np.frombuffer(raw, np.uint8).reshape(self.size[1], self.size[0], 3)
            self.at += 1

        return self.frame


def source_frames(start, end):
    width, height = PANEL, H
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{start}", "-t", f"{end - start + 0.2}", "-i", str(root / "source/IMG_0527.MOV"), "-vf", f"fps={FPS},scale={width}:{height}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    ).stdout

    return np.frombuffer(raw, np.uint8).reshape(-1, height, width, 3)


@functools.lru_cache(maxsize=6)
def map_index(index):
    index = int(np.clip(index, 0, 711))
    path = root / (f"render/map3a/f-{index:05d}.png" if index <= 371 else f"render/map3b/f-{index - 372:05d}.png")

    return cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)


def blend(low, high, part):
    if part < 0.02:
        return low

    return cv2.addWeighted(low, 1 - part, high, part, 0)


def map_frame(film):
    position = (film - 9.0) * 30
    low = int(np.floor(position))

    return blend(map_index(low), map_index(low + 1), position - low)


@functools.lru_cache(maxsize=64)
def font(kind, size, weight=500):
    home = Path.home() / "Library/Fonts"
    path = home / ("GeistMono[wght].ttf" if kind == "mono" else "Inter-VariableFont_opsz,wght.ttf")
    face = ImageFont.truetype(str(path), size)

    try:
        face.set_variation_by_axes([weight] if kind == "mono" else [min(max(size, 14), 32), weight])
    except OSError:
        pass

    return face


class Film:
    def __init__(self):
        self.intro = Clip(root / "gen/t1-glasses-on-0526.mp4")
        self.rise = Clip(root / "gen/s3b-rise.mp4")
        self.coda = Clip(root / "gen/s10-coda.mp4")
        self.walk_frames = source_frames(6.0, 18.0)
        self.hand_frames = source_frames(24.5, 30.0)
        self.walk = pov.Walk(root / "gen/walk/prep.npz")
        ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
        distance = np.sqrt(((xs - W / 2) / (W / 2)) ** 2 + ((ys - H / 2) / (H / 2)) ** 2)
        self.vignette = (1 - 0.34 * np.clip(distance - 0.45, 0, 1) ** 1.6)[..., None]
        self.random = np.random.default_rng(7)
        self.card = cv2.GaussianBlur(map_index(207), (0, 0), 1.2)

    def source(self, frames, start, t):
        position = float(np.clip((t - start) * FPS, 0, len(frames) - 1.001))
        low = int(position)

        return blend(frames[low], frames[low + 1], position - low).astype(np.float32) / 255

    def panel(self, t):
        if t < SHELF:
            src = keyed(WALK_KEYS, t)
            wait = smooth(WAIT, WAIT + 0.4, t) * (1 - smooth(GO - 0.9, GO - 0.4, t))
            alpha = smooth(SPLIT + 0.5, SPLIT + 1.1, t) * (1 - smooth(SHELF - 1.0, SHELF - 0.3, t))
            image, (tx, _, metres) = pov.draw_route(self.source(self.walk_frames, 6.0, src), self.walk, src, wait=wait, alpha=alpha, pulse=np.sin(t * 5) * 0.5 + 0.5)

            return image, {"azimuth": float(np.clip((tx - PANEL / 2) / (PANEL / 2), -1, 1)), "metres": metres, "wait": wait}

        src = keyed(HAND_KEYS, t)
        image = self.source(self.hand_frames, 24.5, src)
        last = self.source(self.walk_frames, 6.0, 18.0)
        image = image * smooth(SHELF, SHELF + 0.3, t) + last * (1 - smooth(SHELF, SHELF + 0.3, t))

        return self.hand(image, src, t), {"hand": src}

    def hand(self, image, src, t):
        scale = PANEL / 1080
        can = keyed2(CAN_KEYS, src) * scale
        tip = keyed2(TIP_KEYS, src) * scale
        core = np.zeros(image.shape[:2], np.float32)
        show = smooth(25.0, 25.5, src)
        got = smooth(GRAB, GRAB + 0.25, src)
        fade = 1 - smooth(GRAB + 0.5, GRAB + 1.1, src)
        radius = int(34 + 5 * np.sin(t * 6) + 26 * got)
        cv2.circle(core, tuple(can.astype(int)), radius, 1.0, 3, cv2.LINE_AA)
        cv2.circle(core, tuple(can.astype(int)), 5, 1.0, -1, cv2.LINE_AA)

        if 25.7 < src < GRAB + 0.2:
            reach = smooth(25.7, 26.1, src) * (1 - got)
            gap = np.linalg.norm(can - tip)

            for step in np.arange(14, max(gap - radius, 14), 22):
                point = tip + (can - tip) * step / gap
                cv2.circle(core, tuple(point.astype(int)), 4, float(reach), -1, cv2.LINE_AA)

            cv2.circle(core, tuple(tip.astype(int)), 12, float(reach), 2, cv2.LINE_AA)

        core *= show * fade
        glow = cv2.GaussianBlur(core, (0, 0), 7) * 1.5 + cv2.GaussianBlur(core, (0, 0), 22)
        colour = np.array(GOLD, np.float32) / 255 * (1 - got) + np.array([0.75, 1.0, 0.8], np.float32) * got
        light = np.clip(core, 0, 1)[..., None] * (colour * 0.5 + 0.5) + glow[..., None] * colour

        return 1 - (1 - image) * (1 - np.clip(light, 0, 1))

    def split(self, t):
        amount = smooth(SPLIT, SPLIT + 0.8, t)
        world = map_frame(keyed(MAP_KEYS, t))
        info = {}

        if amount <= 0:
            return world, info, amount

        canvas = np.zeros_like(world)
        offset = int(round(SHIFT * amount))
        canvas[:, offset:] = world[:, : W - offset]
        image, info = self.panel(t)
        left = int(round(-PANEL * (1 - amount)))
        visible = (image[:, -left:] * 255).astype(np.uint8)
        canvas[:, : visible.shape[1]] = visible
        edge = visible.shape[1]
        canvas[:, edge : edge + 2] = (60, 50, 34)

        return canvas, info, amount

    def card_frame(self, t):
        part = (t - CARD) / (END - CARD)
        zoom = 1.06 + 0.05 * part
        matrix = cv2.getRotationMatrix2D((W * 0.52, H * 0.5), 0, zoom)

        return (cv2.warpAffine(self.card, matrix, (W, H), flags=cv2.INTER_LINEAR).astype(np.float32) * 0.42).astype(np.uint8)

    def picture(self, t):
        info, amount = {}, 0.0

        if t < RISE:
            base = self.intro.get(int(t * FPS))
        elif t < MAP_GO:
            base = self.rise.get(int((t - RISE) * FPS))
            base = blend(base, map_frame(9.0), smooth(RISE_FADE, MAP_GO, t))
        elif t < CODA:
            base, info, amount = self.split(t)
            base = blend(base, self.coda.get(0), smooth(CODA - 0.3, CODA, t))
        elif t < CARD:
            base = self.coda.get(int((t - CODA) * FPS))
        else:
            base = blend(self.coda.frame, self.card_frame(t), smooth(CARD, CARD + 0.6, t))

        grain = self.random.normal(0, 3.2, (H // 2, W // 2, 1)).astype(np.float32)
        graded = base.astype(np.float32) * self.vignette + cv2.resize(grain, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
        graded *= smooth(0, 0.6, t) * (1 - smooth(END - 0.8, END - 0.05, t))

        return np.clip(graded, 0, 255).astype(np.uint8), info, amount

    def frame(self, t):
        base, info, amount = self.picture(t)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        titles(draw, t)
        captions(draw, t)

        if amount > 0.98 and t < CODA - 0.3:
            hud(draw, t, info, smooth(SPLIT + 0.8, SPLIT + 1.3, t))

        if MAP_GO < t < SPLIT:
            label(draw, 64, 60, "LUOTSI MAP  ·  3D SCAN OF THE HALL", smooth(MAP_GO + 0.3, MAP_GO + 0.9, t) * (1 - smooth(SPLIT - 0.4, SPLIT, t)))

        if t >= CARD:
            card_text(draw, smooth(CARD + 0.5, CARD + 1.2, t) * (1 - smooth(END - 0.8, END - 0.1, t)))

        return np.asarray(Image.alpha_composite(Image.fromarray(base).convert("RGBA"), layer).convert("RGB"))


def label(draw, x, y, text, alpha, colour=GOLD, size=20, anchor="la"):
    if alpha > 0.01:
        draw.text((x, y), text, font=font("mono", size, 500), fill=(*colour, int(alpha * 235)), anchor=anchor)


def pill(draw, centre, y, text, face, colour, alpha, tag=None):
    if alpha <= 0.01:
        return

    width = draw.textlength(text, font=face)
    extra = draw.textlength(tag + "  ", font=font("mono", 22, 600)) if tag else 0
    left = centre - (width + extra) / 2
    draw.rounded_rectangle((left - 28, y - 32, left + width + extra + 28, y + 34), 14, fill=(6, 8, 14, int(190 * alpha)))

    if tag:
        draw.text((left, y + 1), tag, font=font("mono", 22, 600), fill=(*GOLD, int(255 * alpha)), anchor="lm")

    draw.text((left + extra, y), text, font=face, fill=(*colour, int(255 * alpha)), anchor="lm")


def titles(draw, t):
    for start, end, text in TITLES:
        alpha = smooth(start, start + 0.5, t) * (1 - smooth(end - 0.5, end, t))

        if alpha > 0.01:
            draw.text((W / 2 + 2, 912), text, font=font("inter", 62, 600), fill=(0, 0, 0, int(150 * alpha)), anchor="mm")
            draw.text((W / 2, 910), text, font=font("inter", 62, 600), fill=(*WHITE, int(255 * alpha)), anchor="mm")


def captions(draw, t):
    for start, name, who, text in VOICE:
        end = start + LENGTH[name] + 0.45
        alpha = smooth(start - 0.05, start + 0.15, t) * (1 - smooth(end - 0.25, end, t))

        if who == "actor":
            pill(draw, W / 2, 968, f"“{text}”", font("inter", 38, 500), WHITE, alpha)
        else:
            pill(draw, W / 2, 968, text, font("mono", 34, 500), WHITE, alpha, tag="LUOTSI")


def hud(draw, t, info, alpha):
    label(draw, 28, 30, "● GLASSES CAMERA", alpha, WHITE, 18)
    label(draw, 28, 58, "PATH DRAWN FOR THE VIEWER. HE HEARS IT.", alpha * 0.8, (190, 190, 186), 14)
    label(draw, W - 36, 30, "LUOTSI MAP  ·  LIVE POSITION", alpha, GOLD, 18, anchor="ra")

    if "metres" in info:
        wait = info["wait"]
        colour = tuple(int(GOLD[i] * (1 - wait) + AMBER[i] * wait) for i in range(3))
        cx, cy, radius = PANEL / 2, 905, 92
        draw.arc((cx - radius, cy - radius, cx + radius, cy + radius), 215, 325, fill=(*colour, int(120 * alpha)), width=3)
        angle = np.radians(-90 + info["azimuth"] * 50)
        px, py = cx + radius * np.cos(angle), cy + radius * np.sin(angle)

        if wait < 0.5:
            draw.ellipse((px - 11, py - 11, px + 11, py + 11), fill=(*colour, int(255 * alpha)))

        text = "WAIT" if wait > 0.5 else f"{info['metres']:.0f} m"
        draw.text((cx, cy - 22), text, font=font("mono", 40, 600), fill=(*colour, int(255 * alpha)), anchor="mm")
        label(draw, cx, cy + 14, "SPATIAL AUDIO CUE", alpha * 0.85, (200, 200, 196), 13, anchor="ma")
    elif "hand" in info:
        show = alpha * smooth(25.0, 25.5, info["hand"])
        got = info["hand"] > GRAB
        label(draw, PANEL / 2, 890, "CAN FOUND" if got else "HAND GUIDANCE", show, (190, 255, 205) if got else GOLD, 24, anchor="ma")
        label(draw, PANEL / 2, 924, "TONE RISES AS THE HAND GETS CLOSER", show * 0.8, (200, 200, 196), 13, anchor="ma")


def card_text(draw, alpha):
    if alpha <= 0.01:
        return

    draw.text((W / 2, 440), "Luotsi", font=font("inter", 150, 650), fill=(*WHITE, int(255 * alpha)), anchor="mm")
    draw.line((W / 2 - 60, 548, W / 2 + 60, 548), fill=(*GOLD, int(255 * alpha)), width=3)
    draw.text((W / 2, 600), "Indoor guidance for blind people, on Ray-Ban Meta glasses", font=font("inter", 40, 450), fill=(*WHITE, int(235 * alpha)), anchor="mm")
    label(draw, W / 2, 668, "JUNCTION 2026", alpha, GOLD, 22, anchor="ma")
    label(draw, W / 2, 1010, "REAL CAMERA FOOTAGE AND A REAL 3D SCAN. OPENING AND CLOSING SHOTS ARE AI-GENERATED FROM OUR PHOTOS. VOICES ARE SYNTHETIC.", alpha * 0.7, (170, 170, 166), 14, anchor="ma")


def sound(name):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(root / f"gen/audio/{name}.mp3"), "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"], capture_output=True, check=True).stdout

    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def put(bus, clip, t, gain=1.0, pan=0.0):
    start = int(t * RATE)
    clip = clip[: max(0, len(bus) - start)]
    angle = (pan + 1) * np.pi / 4
    bus[start : start + len(clip)] += clip * gain * np.array([np.cos(angle), np.sin(angle)], np.float32) * (1.414 if pan else 1.0)


def ramp(length, points):
    return np.interp(np.arange(length) / RATE, [p[0] for p in points], [p[1] for p in points]).astype(np.float32)[:, None]


def mix(walk, out):
    total = int(END * RATE)
    voice, effects = np.zeros((total, 2), np.float32), np.zeros((total, 2), np.float32)

    for start, name, who, _ in VOICE:
        put(voice, sound(name), start, 1.2 if who == "actor" else 1.5)

    put(effects, sound("fx-chime"), 5.5, 0.5)
    put(effects, sound("fx-riser"), RISE - 0.2, 0.36)
    put(effects, sound("fx-whoosh"), RISE_FADE - 0.9, 0.45)
    put(effects, sound("fx-whoosh"), SPLIT - 0.6, 0.35)
    put(effects, sound("fx-alert"), WAIT - 0.1, 0.5)
    put(effects, sound("fx-chime"), 41.9, 0.5)
    put(effects, sound("fx-can"), CODA + 1.6, 0.7)
    tick = sound("fx-tick")
    t = SPLIT + 1.1

    while t < SHELF - 1.2:
        src = keyed(WALK_KEYS, t)

        if not WAIT - 0.2 < t < GO - 0.5:
            azimuth = float(np.clip((walk.target(src)[0] - 540) / 540, -1, 1))
            put(effects, tick, t, 0.42, pan=azimuth * 0.9)

        t += 0.3 + 0.3 * walk.distance(src) / 24

    t = keyed([(b, a) for a, b in HAND_KEYS], 26.0)
    grab = keyed([(b, a) for a, b in HAND_KEYS], GRAB)

    while t < grab:
        src = keyed(HAND_KEYS, t)
        gap = float(np.linalg.norm(keyed2(CAN_KEYS, src) - keyed2(TIP_KEYS, src)))
        near = 1 - np.clip(gap / 1500, 0, 1)
        time = np.arange(int(0.07 * RATE)) / RATE
        pip = (np.sin(2 * np.pi * (520 + 780 * near) * time) * np.hanning(len(time)))[:, None].repeat(2, 1).astype(np.float32)
        put(effects, pip, t, 0.22)
        t += 0.34 - 0.2 * near

    hall = np.tile(sound("fx-hall"), (4, 1))[:total]
    hall = hall * ramp(total, [(0, 0), (0.8, 0.3), (RISE, 0.3), (RISE + 1.5, 0.0), (SPLIT, 0.0), (SPLIT + 1, 0.16), (CARD, 0.16), (CARD + 1, 0)])
    music = sound("music")[:total]
    music = np.pad(music, ((0, total - len(music)), (0, 0)))
    level = np.abs(voice).max(axis=1)
    window = int(0.35 * RATE)
    held = np.maximum.reduceat(np.pad(level, (0, window)), np.arange(0, total, window // 4))
    duck = np.interp(np.arange(total), np.arange(0, total, window // 4), np.convolve(held > 0.02, np.ones(7) / 7, mode="same"))
    music = music * (0.36 * (1 - 0.66 * duck))[:, None] * ramp(total, [(0, 0), (1.2, 1), (END - 3.5, 1), (END - 0.2, 0)])
    master = voice + effects * 0.8 + hall + music
    master /= max(1.0, float(np.abs(master).max()) / 0.95)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-i", "-", str(out)], input=master.astype(np.float32).tobytes(), check=True)


def main():
    film = Film()

    if sys.argv[1] == "stills":
        for t in sorted(float(value) for value in sys.argv[2].split(",")):
            Image.fromarray(film.frame(t)).save(root / f"gen/review/cut-{t:05.1f}.jpg", quality=88)

        return

    out = root / sys.argv[1]
    silent, wav = out.with_suffix(".silent.mp4"), out.with_suffix(".wav")
    mix(film.walk, wav)
    encoder = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", str(silent)],
        stdin=subprocess.PIPE,
    )

    for index in range(int(END * FPS)):
        encoder.stdin.write(film.frame(index / FPS).tobytes())

        if index % 150 == 0:
            print("frame", index, flush=True)

    encoder.stdin.close()
    encoder.wait()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-i", str(wav), "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(out)],
        check=True,
    )
    silent.unlink()
    print("done", out, flush=True)


main()
