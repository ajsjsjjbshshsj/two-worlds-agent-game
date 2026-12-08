"""Paint four original scene plates for T17.3.6.6-R4.1.

Run from the repository root with the system Python that has Pillow:

    python art-src/tools/generate_scene_plates.py

This file is the source. It writes PNGs and art-src/candidates/r4.1-manifest.json.
No third-party pixels, fonts, or metadata chunks are embedded.
Blender is not used; these plates do not replace the v002 GLB scenes.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import random

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend/src/3d/assets/candidates"
MANIFEST = ROOT / "art-src/candidates/r4.1-manifest.json"
SIZE = (1280, 720)
TOOL = f"Pillow {Image.__version__} / generate_scene_plates.py"


def clamp(value: float) -> int:
    return max(0, min(255, int(value)))


def mix(color, other, amount: float):
    return tuple(clamp(a + (b - a) * amount) for a, b in zip(color, other, strict=True))


def noise_field(seed: int, sky, ground, horizon: float):
    rng = random.Random(seed)
    pixels = []
    for y in range(SIZE[1]):
        band = math.sin(y * 0.037) * 10 + math.sin(y * 0.011) * 6
        height = y / SIZE[1]
        for x in range(SIZE[0]):
            grain = (rng.random() - 0.5) * 18
            streak = math.sin(x * 0.02 + y * 0.008) * 8
            base = sky if height < horizon else ground
            toward = ground if height < horizon else sky
            blend = 0 if abs(height - horizon) > 0.08 else 1 - abs(height - horizon) / 0.08
            color = mix(base, toward, blend * 0.55)
            pixels.append(
                tuple(clamp(channel + band + grain + streak) for channel in color)
            )
    image = Image.new("RGB", SIZE)
    image.putdata(pixels)
    return image


def glow(image, center, radius, color):
    overlay = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    pixels = overlay.load()
    x0, y0 = center
    span = int(radius)
    for y in range(max(0, y0 - span), min(SIZE[1], y0 + span)):
        for x in range(max(0, x0 - span), min(SIZE[0], x0 + span)):
            distance = math.hypot(x - x0, y - y0) / span
            if distance < 1:
                pixels[x, y] = (*color, int(150 * (1 - distance) ** 2))
    image.alpha_composite(overlay)


def point(start, end, amount):
    return (
        start[0] + (end[0] - start[0]) * amount,
        start[1] + (end[1] - start[1]) * amount,
    )


def rain(draw, seed: int, count: int, color):
    rng = random.Random(seed)
    for _ in range(count):
        x = rng.randrange(SIZE[0])
        y = rng.randrange(40, SIZE[1] - 20)
        length = rng.randint(8, 18)
        draw.line((x, y, x + 2, y + length), fill=color, width=1)


def starline_platform():
    image = noise_field(12041, (28, 42, 58), (22, 24, 27), 0.58).convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")
    draw.polygon([(0, 470), (1280, 440), (1280, 720), (0, 720)], fill=(16, 20, 24, 235))
    far = (780, 430)
    near_left = (240, 690)
    near_right = (1100, 650)
    for step in range(14):
        amount = 0.2 + step / 16
        if 0.55 < amount < 0.68:
            continue
        left = point(far, near_left, amount)
        right = point(far, near_right, amount)
        draw.line((*left, *right), fill=(74, 62, 52, 255), width=max(3, int(11 * amount)))
    draw.line((*far, *near_left), fill=(132, 106, 80, 255), width=4)
    draw.line(
        (far[0] + 16, far[1] + 8, near_left[0] + 26, near_left[1] + 12),
        fill=(154, 122, 88, 255),
        width=4,
    )
    draw.line((*far, *near_right), fill=(132, 106, 80, 255), width=4)
    draw.line(
        (far[0] - 16, far[1] + 8, near_right[0] - 26, near_right[1] + 12),
        fill=(154, 122, 88, 255),
        width=4,
    )
    draw.line((*point(far, near_right, 0.52), 1200, 690), fill=(112, 90, 68, 255), width=4)
    draw.rectangle((40, 530, 380, 690), fill=(36, 40, 46, 255))
    draw.rectangle((118, 270, 164, 550), fill=(58, 62, 68, 255))
    draw.rectangle((248, 370, 286, 550), fill=(78, 68, 56, 255))
    draw.rectangle((232, 370, 360, 438), fill=(48, 46, 44, 255))
    draw.rectangle((250, 470, 470, 530), fill=(58, 52, 46, 255))
    glow(image, (141, 250), 86, (214, 164, 96))
    draw = ImageDraw.Draw(image, "RGBA")
    draw.ellipse((130, 238, 152, 260), fill=(236, 196, 132, 255))
    rain(draw, 77, 140, (170, 186, 196, 70))
    return image


def starline_cab():
    image = noise_field(22017, (16, 28, 34), (12, 16, 20), 0.46)
    draw = ImageDraw.Draw(image, "RGBA")
    draw.polygon([(180, 80), (1100, 80), (1000, 430), (280, 430)], fill=(18, 32, 38, 255))
    draw.polygon([(360, 150), (920, 160), (860, 390), (420, 390)], fill=(24, 36, 42, 255))
    draw.line([(640, 390), (640, 170)], fill=(70, 96, 104, 80), width=8)
    for radius in (30, 60, 96):
        draw.arc((640 - radius, 250 - radius, 640 + radius, 250 + radius), 200, 340, fill=(92, 168, 150, 180), width=3)
    draw.rectangle((0, 430, 1280, 720), fill=(28, 36, 40, 255))
    draw.polygon([(0, 430), (1280, 430), (1280, 500), (0, 520)], fill=(42, 48, 52, 255))
    for index, color in enumerate(((186, 122, 64), (78, 150, 138), (214, 176, 104))):
        left = 360 + index * 190
        draw.rounded_rectangle((left, 500, left + 150, 640), 16, fill=(20, 26, 30, 255))
        draw.ellipse((left + 45, 545, left + 105, 605), fill=color)
    draw.arc((180, 90, 1100, 760), 200, 340, fill=(150, 164, 170, 90), width=6)
    rain(draw, 91, 70, (140, 160, 168, 50))
    return image


def lighthouse_tower():
    image = noise_field(31011, (32, 48, 62), (18, 40, 48), 0.62).convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")
    draw.polygon([(0, 500), (1280, 470), (1280, 720), (0, 720)], fill=(16, 42, 52, 235))
    for crest in range(6):
        y = 540 + crest * 18
        draw.arc((-40 + crest * 20, y, 1320, y + 80), 200, 340, fill=(120, 168, 176, 110), width=3)
    draw.polygon([(560, 560), (620, 210), (700, 210), (760, 560)], fill=(150, 146, 138, 255))
    draw.rectangle((600, 150, 720, 214), fill=(92, 78, 60, 255))
    draw.rectangle((628, 168, 692, 198), fill=(236, 206, 150, 255))
    glow(image, (660, 182), 92, (232, 196, 130))
    draw = ImageDraw.Draw(image, "RGBA")
    draw.rectangle((520, 500, 820, 575), fill=(74, 62, 48, 255))
    draw.rectangle((470, 430, 560, 560), fill=(48, 44, 40, 255))
    rain(draw, 55, 180, (176, 190, 198, 80))
    return image


def lighthouse_observatory():
    image = noise_field(41029, (18, 32, 48), (14, 22, 30), 0.5)
    draw = ImageDraw.Draw(image, "RGBA")
    draw.polygon([(140, 70), (1140, 90), (1040, 470), (220, 450)], fill=(12, 24, 36, 255))
    draw.polygon([(300, 150), (980, 170), (900, 400), (360, 390)], fill=(28, 48, 64, 255))
    draw.line([(180, 80), (430, 430)], fill=(150, 170, 180, 80), width=2)
    draw.line([(250, 460), (1040, 150)], fill=(232, 196, 130, 90), width=4)
    draw.rectangle((0, 450, 1280, 720), fill=(24, 30, 36, 255))
    draw.rounded_rectangle((160, 500, 460, 660), 18, fill=(32, 36, 42, 255))
    draw.ellipse((210, 530, 300, 620), fill=(196, 146, 78, 255))
    draw.ellipse((320, 530, 410, 620), fill=(120, 156, 176, 255))
    draw.rounded_rectangle((760, 520, 1120, 660), 12, fill=(16, 28, 34, 255))
    for index in range(4):
        draw.rectangle((800 + index * 70, 560, 850 + index * 70, 630), outline=(96, 140, 132, 255), width=3)
    return image


PLATES = (
    (
        "starline.scene.a.platform_plate",
        "starline",
        "a",
        "survey/boarding/decision/completed",
        "frontend/src/3d/assets/candidates/starline-a-platform.png",
        starline_platform,
        "冷蓝灰站台、暖色站灯、锈蚀钢轨和雨雾。种子 12041。",
    ),
    (
        "starline.scene.b.cab_plate",
        "starline",
        "b",
        "survey/boarding/decision/completed",
        "frontend/src/3d/assets/candidates/starline-b-cab.png",
        starline_cab,
        "青灰驾驶室、青绿声呐弧和暖色指示灯。种子 22017。",
    ),
    (
        "lighthouse.scene.a.tower_plate",
        "lighthouse",
        "a",
        "calibration/repair/decision/completed",
        "frontend/src/3d/assets/candidates/lighthouse-a-tower.png",
        lighthouse_tower,
        "风雨海岸、灯塔剪影和小范围灯室暖光。种子 31011。",
    ),
    (
        "lighthouse.scene.b.observatory_plate",
        "lighthouse",
        "b",
        "calibration/repair/decision/completed",
        "frontend/src/3d/assets/candidates/lighthouse-b-observatory.png",
        lighthouse_observatory,
        "观测站窗框、两枚滤光玻璃和远处细光束。种子 41029。",
    ),
)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    assets = []
    for asset_id, script, role, scenes, relative, paint, parameters in PLATES:
        image = paint().convert("RGB")
        if image.size != SIZE:
            raise RuntimeError(asset_id)
        path = ROOT / relative
        image.save(path, format="PNG", optimize=True)
        raw = path.read_bytes()
        if raw.startswith(b"\x89PNG") is False or b"tEXt" in raw or b"iTXt" in raw:
            raise RuntimeError(f"{asset_id} has unexpected PNG metadata")
        assets.append(
            {
                "asset_id": asset_id,
                "script": script,
                "role": role,
                "scenes": scenes,
                "file": relative,
                "source": "原创程序化场景底图，仅由本脚本和 Pillow 绘制",
                "author": "Codex · TwoWorlds T17.3.6.6-R4.1",
                "license": "内部候选，正式发行和商业使用待权利人签核",
                "rights_evidence": "生成脚本、固定种子和输出 PNG 同批保存；无导入图片、字体或音源",
                "scope": "公开环境底图，可被下载；不含谜题答案或角色私人记录",
                "review": "production_candidate",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "resolution": f"{SIZE[0]}x{SIZE[1]}",
                "parameters": parameters,
                "generation_tool": TOOL,
            }
        )
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(
        json.dumps(
            {
                "revision": "r4.1",
                "review_status": "production_candidate",
                "blender": "not_used",
                "tool": TOOL,
                "assets": assets,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(assets)} plates with {TOOL}")


if __name__ == "__main__":
    main()
