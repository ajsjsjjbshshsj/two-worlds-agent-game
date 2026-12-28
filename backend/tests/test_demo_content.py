"""Local demo bundle generation and strict mode isolation."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from twoworlds.content.packaged import packaged_content
from twoworlds.content.publication import PublicationStore
from twoworlds.demo_content import (
    MARKER,
    DemoContentError,
    generate_demo_content,
    main,
    verify_demo_content,
)
from twoworlds.playtest import PlaytestConfigurationError, create_playtest_app
from twoworlds.server import ServerConfigurationError, create_server_app

ROOT = Path(__file__).resolve().parents[2]


def test_generate_bundle_uses_real_rules_and_synthetic_approved_media(tmp_path):
    root = tmp_path / "demo"
    manifest = generate_demo_content(root)
    assert manifest["mode"] == MARKER
    assert verify_demo_content(root) == manifest
    assert {item["id"] for item in manifest["stories"]} == {"lighthouse", "starline"}
    assert [(s["id"], s["version"], s["media"]) for s in manifest["stories"]] == [
        ("lighthouse", "1.0.0", 28),
        ("lighthouse", "1.2.0", 28),
        ("starline", "1.0.0", 25),
        ("starline", "1.2.0", 25),
    ]
    registry = json.loads((root / "releases/registry.json").read_text("utf-8"))
    assert registry["format"] == "twoworlds-publications-v1"
    releases = list((root / "releases").glob("*/*/release.json"))
    assert len(releases) == 4
    for path in releases:
        release = json.loads(path.read_text("utf-8"))
        assert release["reviewed_by"] == "automated test fixture only"
        assert release["media"]
        assert all("test-only" in item["license_evidence"] for item in release["media"])
    for relative, digest in manifest["files"].items():
        import hashlib

        assert hashlib.sha256((root / relative).read_bytes()).hexdigest() == digest
    # Formal packaged registry stays empty; no draft or formal file was changed.
    with packaged_content() as content:
        assert content.catalog() == ()


def test_demo_story_versions_bind_their_own_rules_and_media(tmp_path):
    root = tmp_path / "demo"
    generate_demo_content(root)
    store = PublicationStore(root / "releases")
    old = store.load("starline", "1.0.0")
    survey = store.load("starline", "1.2.0")
    assert old.starline_s02 is old.starline_s03 is None
    assert survey.starline_s02 and survey.starline_s03
    old_lighthouse = store.load("lighthouse", "1.0.0")
    lighthouse = store.load("lighthouse", "1.2.0")
    assert old_lighthouse.lighthouse_l03 is old_lighthouse.lighthouse_tide is None
    assert lighthouse.lighthouse_l03 and lighthouse.lighthouse_tide
    for story in (old, survey, old_lighthouse, lighthouse):
        story_id, version = story.metadata.id, story.metadata.content_version
        authored = json.loads(
            (
                ROOT
                / f"backend/src/twoworlds/content/scripts/{story_id}/{version}.json"
            ).read_text("utf-8")
        )
        demo = json.loads(
            (root / f"scripts/{story_id}/{version}.json").read_text("utf-8")
        )
        assert {k: v for k, v in demo.items() if k != "media"} == {
            k: v for k, v in authored.items() if k != "media"
        }
        assert {asset.id for asset in story.media} == {
            item["id"] for item in authored["media"]
        }
        for asset in story.media:
            assert asset.path.startswith(f"{story_id}/{version}/")
            raw = store.read_media(story_id, version, asset.id)
            assert raw.startswith(b"\x89PNG" if asset.kind == "image" else b"RIFF")


def test_integrity_tamper_is_rejected(tmp_path):
    root = tmp_path / "demo"
    generate_demo_content(root)
    media = next((root / "releases").rglob("*.png"))
    media.write_bytes(media.read_bytes() + b"tampered")
    with pytest.raises(DemoContentError, match="integrity"):
        verify_demo_content(root)


def test_force_only_replaces_a_generated_bundle(tmp_path):
    root = tmp_path / "demo"
    generate_demo_content(root)
    with pytest.raises(DemoContentError):
        generate_demo_content(root)
    generate_demo_content(root, force=True)
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("user data", encoding="utf-8")
    with pytest.raises(DemoContentError):
        generate_demo_content(foreign, force=True)
    assert (foreign / "keep.txt").read_text("utf-8") == "user data"


def test_demo_server_loads_explicit_bundle_and_keeps_cookie_auth(tmp_path):
    root = tmp_path / "demo"
    generate_demo_content(root)
    app = create_server_app(
        {
            "TWOWORLDS_MODE": "demo",
            "TWOWORLDS_STORAGE_BACKEND": "sqlite",
            "TWOWORLDS_SQLITE_PATH": str(tmp_path / "demo.sqlite"),
            "TWOWORLDS_ALLOWED_ORIGINS": "http://localhost:8080",
            "TWOWORLDS_EMAIL_MODE": "console",
            "TWOWORLDS_AI_MODE": "demo",
            "TWOWORLDS_SHOW_UNRELEASED": "true",
            "TWOWORLDS_DEMO_PUBLICATION_ROOT": str(root / "releases"),
        }
    )
    with TestClient(app) as client:
        response = client.get("/api/scripts")
        assert response.status_code == 200
        assert {(item["id"], item["content_version"]) for item in response.json()} == {
            ("lighthouse", "1.0.0"),
            ("lighthouse", "1.2.0"),
            ("starline", "1.0.0"),
            ("starline", "1.2.0"),
        }
        for item in response.json():
            assert (
                item["estimated_minutes"]
                == {"1.0.0": 10, "1.2.0": 15}[item["content_version"]]
            )
        assert client.get("/api/me").status_code == 401


def test_production_rejects_local_demo_root():
    with pytest.raises(ServerConfigurationError, match="forbidden in production"):
        create_server_app(
            {
                "TWOWORLDS_MODE": "production",
                "TWOWORLDS_DEMO_PUBLICATION_ROOT": "/demo-content/releases",
            }
        )


def test_playtest_rejects_local_demo_root_before_any_connection():
    with pytest.raises(PlaytestConfigurationError, match="forbidden in Playtest"):
        create_playtest_app(
            {
                "TWOWORLDS_MODE": "playtest",
                "TWOWORLDS_DEMO_PUBLICATION_ROOT": "/demo-content/releases",
            }
        )


def test_cli_generates_and_reports_test_only(tmp_path, capsys):
    root = tmp_path / "demo"
    assert main([str(root)]) == 0
    output = capsys.readouterr().out
    assert MARKER in output
    assert all(
        label in output
        for label in (
            "lighthouse 1.0.0",
            "lighthouse 1.2.0",
            "starline 1.0.0",
            "starline 1.2.0",
        )
    )
