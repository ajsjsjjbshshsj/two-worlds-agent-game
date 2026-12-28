"""Encode selected Blender frames and preserve the editable masters."""

import argparse
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
MEDIA = ROOT / "frontend/src/3d/assets/cinematics"
SOURCE = ROOT / "art-src/cinematics"
POSTERS = {"rail_join": 119, "homecoming": 206, "signal_lock": 137, "guide_ship": 158}
COLOR = [
    "-vf",
    "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
    "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
    "-pix_fmt",
    "yuv420p",
    "-colorspace",
    "bt709",
    "-color_primaries",
    "bt709",
    "-color_trc",
    "bt709",
]


def ffmpeg(*args):
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True
    )


def encode(shot, frames):
    MEDIA.mkdir(exist_ok=True, parents=True)
    prefix = MEDIA / shot
    original = [
        "-framerate",
        "24",
        "-i",
        str(frames / "frames/%04d.png"),
        "-an",
        "-map_metadata",
        "-1",
    ]
    ffmpeg(
        *original,
        *COLOR,
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-level",
        "3.1",
        "-preset",
        "medium",
        "-crf",
        "21",
        "-maxrate",
        "3000k",
        "-bufsize",
        "3000k",
        "-movflags",
        "+faststart",
        str(prefix.with_suffix(".mp4")),
    )
    ffmpeg(
        *original,
        *COLOR,
        "-c:v",
        "libvpx-vp9",
        "-crf",
        "29",
        "-b:v",
        "0",
        "-deadline",
        "good",
        "-cpu-used",
        "4",
        "-row-mt",
        "1",
        str(prefix.with_suffix(".webm")),
    )
    ffmpeg(
        "-i",
        str(frames / f"frames/{POSTERS[shot]:04d}.png"),
        "-map_metadata",
        "-1",
        "-frames:v",
        "1",
        str(prefix.with_suffix(".png")),
    )
    shutil.copyfile(frames / (shot + ".blend"), SOURCE / (shot + ".blend"))
    for extension in (".mp4", ".webm"):
        file = prefix.with_suffix(extension)
        if file.stat().st_size > 4 * 1024**2:
            raise ValueError(f"{file.name} exceeds 4 MiB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("shots", nargs="+", choices=POSTERS)
    args = parser.parse_args()
    for name in args.shots:
        encode(name, args.root / name)
