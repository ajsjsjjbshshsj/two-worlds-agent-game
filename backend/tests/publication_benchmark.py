"""Measure real HTTP over loopback with versioned local test publications."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx

from tests.contracts.support import Platform, ok
from tests.identity_support import unique_email
from tests.restart_support import config, register, until
from twoworlds.content.publication import PublicationStore


def measured(call, samples, name, *args, **kwargs):
    start = perf_counter()
    result = call(*args, **kwargs)
    samples.setdefault(name, []).append(round((perf_counter() - start) * 1000, 2))
    return result


def benchmark(root, count):
    env, address = config(
        root,
        "sqlite",
        signal_content=True,
        tide_content=True,
        starline_echo_content=True,
        starline_survey_content=True,
    )
    samples = {}
    env["TWOWORLDS_SHOW_UNRELEASED"] = "true"
    with (
        (root / "console.log").open("wb") as log,
        httpx.Client(base_url=address, timeout=30, trust_env=False) as client,
    ):
        start = perf_counter()
        with subprocess.Popen(
            [sys.executable, "-m", "tests.restart_support", str(root)],
            stdout=log,
            stderr=subprocess.STDOUT,
            env=env,
        ) as process:

            def ready():
                assert process.poll() is None
                try:
                    return client.get("/health/ready").is_success
                except httpx.ConnectError:
                    return False

            try:
                until(ready)
                samples["cold_process_to_ready"] = [
                    round((perf_counter() - start) * 1000, 2)
                ]

                def get(name, url, **kwargs):
                    return ok(measured(client.get, samples, name, url, **kwargs))

                assert len(get("scripts_first", "/api/scripts")) == 6
                for _ in range(count):
                    get("scripts", "/api/scripts")
                a, b = [
                    register(client, root, unique_email(), role) for role in ("A", "B")
                ]
                game = Platform(client, lambda: None)
                for _ in range(count):
                    _, _, pair = game.pair(a, b)
                    save = measured(game.save, samples, "create_save", a, pair)
                    save = measured(
                        game.accept,
                        samples,
                        "command",
                        a,
                        save,
                        "inspect",
                        {"target": "maintenance_log"},
                    )
                    path = f"/api/saves/{save['id']}"
                    get("read_save", path, headers=a.headers)
                    media = measured(
                        client.get,
                        samples,
                        "media",
                        path + "/media/old_tower",
                        headers=a.headers,
                    )
                    assert media.status_code == 200 and media.content.startswith(
                        b"\x89PNG"
                    )
            finally:
                process.terminate()
                process.wait(timeout=15)
    store = PublicationStore(root / "releases")
    store.catalog()
    start = perf_counter()
    for _ in range(100):
        store.catalog()
    samples["catalog_x100"] = [round((perf_counter() - start) * 1000, 2)]
    return samples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=15)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(benchmark(Path(directory), args.count), indent=2))


if __name__ == "__main__":
    main()
