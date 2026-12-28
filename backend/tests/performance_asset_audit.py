"""Compare measured assets with the reviewed ledger. Run from backend after the Vite build."""

import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import wave

from tests.save_support import make_publications
from twoworlds.content.packaged import PackagedContent

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "frontend/src/3d/assets"
SOURCE = ROOT / "art-src/starline/1.2.0/survey/manifest.json"
CANDIDATES = ROOT / "art-src/candidates/r4.1-manifest.json"
CINEMATICS = ROOT / "art-src/cinematics/manifest.json"
LEDGER = ROOT / "docs/reports/t17-3-6-6/asset-ledger.csv"
PRIVATE_MARKERS = (
    "track_1",
    "track_2",
    "track_3",
    "blue_double",
    "站台检修",
    "列车功率",
    "rescue_detour",
    "return_station",
)
VERSION = "1.2.0"


def measure(path):
    raw = path.read_bytes()
    fields = dict(
        bytes=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
        format=path.suffix[1:],
        resolution="",
        fps="",
        duration_s="",
        audio_codec="",
    )
    if path.suffix == ".png":
        assert raw.startswith(b"\x89PNG\r\n\x1a\n")
        fields["resolution"] = "%dx%d" % struct.unpack(">II", raw[16:24])
    elif path.suffix in {".webm", ".mp4"}:
        info = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_streams",
                    "-show_format",
                    "-of",
                    "json",
                    str(path),
                ]
            )
        )
        # Reject subtitle attachments, audio and any other extra tracks.
        (video,) = info["streams"]
        assert (
            video["codec_name"] == ("vp9" if path.suffix == ".webm" else "h264")
            and video["codec_type"] == "video"
        )
        if path.parent.name == "cinematics":
            assert video["pix_fmt"] == "yuv420p"
            assert (
                video["color_space"]
                == video["color_primaries"]
                == video["color_transfer"]
                == "bt709"
            )
            assert video["r_frame_rate"] == "24/1"
            assert (video["width"], video["height"]) == (1280, 720)
            assert len(raw) <= 4 * 1024**2
            if path.suffix == ".mp4":
                assert 0 < raw.find(b"moov") < raw.find(b"mdat")
        fields.update(
            resolution=f"{video['width']}x{video['height']}",
            fps=video["r_frame_rate"],
            duration_s=info["format"]["duration"],
            audio_codec="silent",
        )
    elif path.suffix == ".wav":
        with wave.open(str(path)) as sound:
            fields.update(
                duration_s=sound.getnframes() / sound.getframerate(),
                audio_codec=f"PCM {sound.getsampwidth() * 8}bit {sound.getframerate()}Hz mono",
            )
            assert sound.getnchannels() == 1
    return fields


def cinematic_rows():
    manifest = json.loads(CINEMATICS.read_text("utf-8"))
    assert manifest["review"] == "production_candidate"
    for shot in manifest["shots"]:
        assert {Path(entry["file"]).suffix for entry in shot["assets"]} == {
            ".blend",
            ".mp4",
            ".webm",
            ".png",
            ".json",
        }
        for entry in shot["assets"]:
            path = ROOT / entry["file"]
            metrics = measure(path)
            assert (metrics["sha256"], metrics["bytes"]) == (
                entry["sha256"],
                entry["bytes"],
            )
            if path.suffix in {".mp4", ".webm"}:
                assert float(metrics["duration_s"]) == shot["duration"]
            elif path.suffix == ".png":
                assert metrics["resolution"] == "1280x720"
            elif path.suffix == ".json":
                words = json.loads(path.read_text("utf-8"))
                assert words["duration"] == shot["duration"]
                assert words["altText"] and words["text"] and words["title"]
                end = 0
                for cue in words["captions"]:
                    assert end <= cue["start"] < cue["end"] <= shot["duration"]
                    assert 0 < len(cue["text"]) <= 24
                    end = cue["end"]
                assert end > 0
                assert all(
                    marker not in path.read_text("utf-8") for marker in PRIVATE_MARKERS
                )
                metrics["duration_s"] = shot["duration"]
            yield (
                path,
                dict(
                    asset_id=f"r42.{shot['id']}.{path.suffix[1:]}",
                    script=shot["script"],
                    role="a/b",
                    scenes=shot["scene"],
                    file=entry["file"],
                    source=f"Original Blender {manifest['blender']} Eevee / FFmpeg {manifest['ffmpeg']}",
                    author=manifest["author"],
                    license=manifest["license"],
                    proof=f"art-src/cinematics/{shot['id']}.blend; art-src/cinematics/render.py",
                    scope="internal cinematic review / shared, no private data; no external assets",
                    review=manifest["review"],
                    **metrics,
                ),
            )


def inventory(temp):
    rows = []
    reviewed_public = set()
    packaged = PackagedContent(ROOT / "backend/src/twoworlds/content")
    published = {(meta.id, meta.content_version) for meta in packaged.catalog()}
    for entry in json.loads(SOURCE.read_text("utf-8"))["assets"]:
        path = ROOT / entry["file"]
        metrics = measure(path)
        assert (
            metrics["sha256"] == entry["sha256"] and metrics["bytes"] == entry["bytes"]
        )
        if path.is_relative_to(ART):
            reviewed_public.add(path)
        rows.append(
            dict(
                asset_id=entry["asset_id"],
                script="starline",
                role=entry["asset_id"].split(".")[2],
                scenes="survey/boarding",
                file=entry["file"],
                source=entry["source"],
                author=entry["author"],
                license=entry["license"],
                proof=entry["rights_evidence"],
                scope=entry["scope"],
                review="internal prototype",
                **metrics,
            )
        )
    _, publish = make_publications(temp)
    for story, clip, video_scenes, poster_scenes in (
        (
            "lighthouse",
            "lighthouse",
            "repair/decision",
            "calibration/repair/decision/completed",
        ),
        ("starline", "track", "survey (preview)/boarding", "boarding"),
    ):
        for suffix, scenes in (
            ("-study.webm", video_scenes),
            ("-study-poster.png", poster_scenes),
        ):
            path = ART / (clip + suffix)
            reviewed_public.add(path)
            rows.append(
                dict(
                    asset_id=path.stem,
                    script=story,
                    role="a/b",
                    scenes=scenes,
                    file=path.relative_to(ROOT).as_posix(),
                    source="Original geometric study / first frame",
                    author="TwoWorlds project; individual signature pending",
                    license="Release not signed",
                    proof="PR #77" if story == "lighthouse" else "PR #71 / #76",
                    scope="internal review",
                    review="publicly downloadable prototype",
                    **measure(path),
                )
            )

        source = ROOT / f"backend/src/twoworlds/content/scripts/{story}/{VERSION}.json"
        # A new delivery needs its own byte and rights review before this ledger can describe it.
        assert (story, VERSION) not in published, "Review newly published media"
        assert not any(
            item.file_present for item in packaged.audit_draft(story, VERSION)
        ), "Review newly supplied draft media"
        publish(identifier=story, version=VERSION, source_version=VERSION)
        for item in json.loads(source.read_text("utf-8"))["media"]:
            extension = "png" if item["kind"] == "image" else "wav"
            relative = f"{story}/{VERSION}/{item['id']}.{extension}"
            path = temp / "drafts" / story / VERSION / "assets" / relative
            rows.append(
                dict(
                    asset_id=item["id"],
                    script=story,
                    role=item["audience"],
                    scenes="/".join(item["scene_ids"]),
                    file="test-fixture:" + relative,
                    source=item["source"],
                    author="TwoWorlds test fixture",
                    license=item["license"],
                    proof="backend/tests/save_support.py",
                    scope="isolated automated test",
                    review="formal file absent; metrics describe synthetic fixture",
                    **measure(path),
                )
            )
    for entry in json.loads(CANDIDATES.read_text("utf-8"))["assets"]:
        path = ROOT / entry["file"]
        raw = path.read_bytes()
        assert entry["review"] == "production_candidate"
        for marker in PRIVATE_MARKERS:
            assert marker.encode() not in raw, marker
        assert b"tEXt" not in raw and b"iTXt" not in raw and b"zTXt" not in raw
        metrics = measure(path)
        assert (
            metrics["sha256"] == entry["sha256"]
            and metrics["bytes"] == entry["bytes"]
            and metrics["resolution"] == entry["resolution"] == "1280x720"
        )
        reviewed_public.add(path)
        rows.append(
            dict(
                asset_id=entry["asset_id"],
                script=entry["script"],
                role=entry["role"],
                scenes=entry["scenes"],
                file=entry["file"],
                source=entry["source"],
                author=entry["author"],
                license=entry["license"],
                proof=entry["rights_evidence"],
                scope=entry["scope"],
                review=entry["review"],
                **metrics,
            )
        )
    for path, row in cinematic_rows():
        rows.append(row)
        if path.is_relative_to(ART):
            reviewed_public.add(path)
    assert reviewed_public == {p for p in ART.rglob("*") if p.is_file()}
    return rows


def check_public_bundle(rows, temp, bundle, dist):
    icons = {
        "pwa/" + name
        for name in (
            "apple-touch-icon.png",
            "icon-192.png",
            "icon-512.png",
            "maskable-512.png",
        )
    }
    shell = icons | {"pwa/offline.js", "pwa/offline.css"}
    public = ROOT / "frontend/public"
    assert {
        p.relative_to(public).as_posix() for p in public.rglob("*") if p.is_file()
    } == shell | {"pwa/LICENSE.txt", "favicon.ico"}
    candidates = [row for row in rows if row["review"] == "production_candidate"]
    assert not any(row["review"] == "approved" for row in rows)
    cinematic_captions = [
        json.loads((ROOT / row["file"]).read_text("utf-8"))
        for row in candidates
        if row["file"].endswith(".json")
    ]
    caption_markers = [
        caption["text"].encode()
        for sheet in cinematic_captions
        for caption in sheet["captions"]
    ]
    candidate_media = [
        row for row in candidates if row["file"].endswith((".png", ".mp4", ".webm"))
    ]
    candidate_payloads = [(ROOT / row["file"]).read_bytes() for row in candidate_media]
    released_media = {
        row["sha256"]
        for row in rows
        if row["file"].startswith("frontend/src/3d/assets/")
        and row["review"] != "production_candidate"
    }
    observed_media = set()
    blobs = []
    fixture_bytes = {
        path.read_bytes()
        for path in (temp / "drafts").rglob("*")
        if path.suffix in {".png", ".wav"}
    }
    for path in dist.rglob("*"):
        if path.is_file():
            blobs.append((path, path.read_bytes()))
    for path, raw in blobs:
        if path.parent == dist / "assets" and path.suffix in {".js", ".css"}:
            assert not any(base64.b64encode(blob) in raw for blob in fixture_bytes), (
                "Embedded private fixture in app shell"
            )
        elif path.parent == dist / "assets":
            observed_media.add(hashlib.sha256(raw).hexdigest())
    expected = set(released_media)
    if bundle in {"candidates", "cinematics"}:
        expected.update(
            row["sha256"]
            for row in candidate_media
            if bundle == "cinematics" or "/cinematics/" not in row["file"]
        )
    else:
        for path, raw in blobs:
            for payload in candidate_payloads:
                assert payload not in raw, path
                assert base64.b64encode(payload) not in raw, path
    assert observed_media == expected, "Unexpected or missing bundled media"
    for marker in caption_markers:
        assert any(marker in raw for _, raw in blobs) == (bundle == "cinematics")
    worker_path = dist / "sw.js"
    worker = worker_path.read_text("utf-8")
    assert all(
        payload not in worker_path.read_bytes() for payload in candidate_payloads
    )
    config, _ = json.JSONDecoder().raw_decode(worker.rsplit("const config = ", 1)[1])
    paths = {entry["path"] for entry in config["resources"]}
    for entry in config["resources"]:
        path = entry["path"]
        digest = base64.b64encode(hashlib.sha256((dist / path).read_bytes()).digest())
        assert entry["integrity"] == "sha256-" + digest.decode(), path
        assert not any(
            marker in (dist / path).read_bytes() for marker in caption_markers
        ), path
    required = shell | {"offline.html", "manifest.webmanifest"}
    assert required <= paths
    for path in paths - required:
        assert Path(path).parent.as_posix() == "assets" and Path(path).suffix in {
            ".js",
            ".css",
        }, path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-ledger", action="store_true")
    parser.add_argument(
        "--bundle", choices=("default", "candidates", "cinematics"), default="default"
    )
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    dist = args.dist or ROOT / "frontend/dist"
    with TemporaryDirectory() as directory:
        temp = Path(directory)
        rows = inventory(temp)
        check_public_bundle(rows, temp, args.bundle, dist)
    out = io.StringIO()
    writer = csv.DictWriter(out, ["version", *rows[0]], lineterminator="\n")
    writer.writeheader()
    writer.writerows(dict(version=VERSION, **row) for row in rows)
    if args.write_ledger:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        LEDGER.write_text(out.getvalue(), encoding="utf-8", newline="\n")
    else:
        assert LEDGER.read_text("utf-8") == out.getvalue(), (
            "Asset ledger differs; review bytes and rights before updating"
        )
    print(f"Verified {len(rows)} ledger entries and the {args.bundle} bundle at {dist}")


if __name__ == "__main__":
    main()
