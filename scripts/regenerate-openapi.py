#!/usr/bin/env python3
"""Regenerate an app's OpenAPI cache, and its frontend's API client.

Picks a free port, starts the app's backend, waits for each of its OpenAPI
documents, stops the backend and writes them to the backend's `openapi-cache/`,
and to each app that has a copy of one (`COPIES`) or a part of it (`PARTS`), since its
page calls that API too.
With `--frontend` it then runs `pnpm generate:api:build` in the app's frontend,
which generates the client from the cache.

We poll a document itself rather than `/health/readyz`: the readiness probe
can sit at HTTP 503 indefinitely when a non-critical dependency is degraded in
the local dev environment, even though the OpenAPI endpoint itself is perfectly
usable, and the documents are all we need.

An app is a folder of `apps/` with a `backend/`, started with `uv run dev`, and
its documents' addresses are in `DOCUMENTS`. Its database must already be migrated
(`kc project setup` does that); this script adds no one-shot prepare step.

Usage:
    scripts/regenerate-openapi.py --frontend     # today's app, apps/projects/
    scripts/regenerate-openapi.py --app core
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
APPS_DIR = ROOT / "apps"
LOG_DIR = ROOT / "logs"

DOCUMENTS = {
    "core": {
        "external.json": "/api/core/docs/openapi.json",
        "ui.json": "/api/core/ui/docs/openapi.json",
    },
    "projects": {
        "openapi.json": "/api/projects/docs/openapi.json",
        "external.json": "/api/projects/docs/external/openapi.json",
    },
}
"""Where each app's backend answers its OpenAPI documents, by the app's folder in
apps/ and by the file in `openapi-cache/` that each is written to."""

COPIES = {"core": {"ui.json": ["projects/frontend/openapi-core/ui.json"]}}
"""The copies of a document that other apps have, by the same two keys, each by its path
in apps/: the page of today's app signs in by the API of Core's own screen."""

PARTS = {
    "projects": {"openapi.json": ["core/frontend/src/exceptions/projects-api.json"]}
}
"""The parts of a document that other apps have, by the same two keys, each by its path
in apps/: Core's page calls today's app for a few things. A part names its calls itself,
and each is written anew with the schemas that it needs. To have one more, add its address
and its method there by hand, `"/api/...": {"get": {}}`, and run this script."""

READY_TIMEOUT_S = 120

STRINGIFY = """
const document = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(document, null, 2));
"""


def pick_free_port() -> int:
    with socket.socket() as s:
        s.bind(("", 0))
        return s.getsockname()[1]


def wait_for_document(
    path: str, port: int, dev_proc: subprocess.Popen[bytes], timeout_s: int
) -> bytes:
    """Poll the OpenAPI document at `path` until it returns 200 or the deadline expires,
    and return what it answered.

    Fails fast if the backend process has exited.
    """
    url = f"http://localhost:{port}{path}"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        rc = dev_proc.poll()
        if rc is not None:
            raise RuntimeError(
                f"Backend exited before becoming ready (exit code {rc}). "
                f"See {LOG_DIR / 'regenerate-openapi-backend.log'}"
            )
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if 200 <= resp.status < 300:
                    return resp.read()
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(1)
    raise RuntimeError(
        f"Backend did not become ready on port {port} within {timeout_s}s "
        f"(polled {url}). See {LOG_DIR / 'regenerate-openapi-backend.log'}"
    )


def stop_backend(dev_proc: subprocess.Popen[bytes]) -> None:
    if dev_proc.poll() is not None:
        return
    try:
        os.killpg(dev_proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        dev_proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(dev_proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        dev_proc.wait(timeout=5)


def start_backend(backend_dir: Path, port: int, log_path: Path) -> subprocess.Popen[bytes]:
    env = {**os.environ, "PORT": str(port)}
    log_file = open(log_path, "wb")
    try:
        return subprocess.Popen(
            ["uv", "run", "dev"],
            cwd=backend_dir,
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except Exception:
        log_file.close()
        raise


def part_of(document: bytes, part_file: Path) -> bytes:
    """The document with the calls alone that the file has now, as they are described in
    the document, and with the schemas that they need."""
    whole = json.loads(document)
    paths: dict[str, Any] = {}
    for path, methods in json.loads(part_file.read_text())["paths"].items():
        for method in methods:
            call = whole["paths"].get(path, {}).get(method)
            if call is None:
                raise RuntimeError(
                    f"{method.upper()} {path} is in {part_file.relative_to(ROOT)}, and in "
                    "the backend's API no longer"
                )
            paths.setdefault(path, {})[method] = call
    schemas = whole["components"]["schemas"]
    needed: set[str] = set()
    to_read: list[Any] = [paths]
    while to_read:
        named = re.findall(r'"#/components/schemas/([^"]+)"', json.dumps(to_read.pop()))
        to_read += [schemas[name] for name in set(named) - needed]
        needed |= set(named)
    return json.dumps(
        {
            "openapi": whole["openapi"],
            "info": whole["info"],
            "paths": paths,
            "components": {
                "schemas": {name: each for name, each in schemas.items() if name in needed}
            },
        }
    ).encode()


def write_cache(document: bytes, cache_file: Path) -> None:
    """Write the document as the frontends' own fetch (`scripts/fetch-openapi.js`)
    writes it, by JSON.stringify, so that neither rewrites the other's file."""
    text = subprocess.run(
        ["node", "-e", STRINGIFY], input=document, stdout=subprocess.PIPE, check=True
    ).stdout
    cache_file.parent.mkdir(exist_ok=True)
    cache_file.write_bytes(text)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--app",
        choices=sorted(DOCUMENTS),
        default="projects",
        help="The app, by its folder in apps/ (default: %(default)s)",
    )
    parser.add_argument(
        "--frontend", action="store_true", help="Regenerate the frontend's API client too"
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=READY_TIMEOUT_S,
        help="Seconds to wait for backend readiness (default: %(default)s)",
    )
    args = parser.parse_args()

    app_dir = APPS_DIR / args.app
    cache_dir = app_dir / "backend" / "openapi-cache"
    LOG_DIR.mkdir(exist_ok=True)
    backend_log = LOG_DIR / "regenerate-openapi-backend.log"

    port = pick_free_port()
    print(f"Starting the backend of {args.app} on port {port} (log: {backend_log})", flush=True)
    dev_proc = start_backend(app_dir / "backend", port, backend_log)
    try:
        documents = {
            name: wait_for_document(path, port, dev_proc, args.timeout)
            for name, path in DOCUMENTS[args.app].items()
        }
    finally:
        stop_backend(dev_proc)
    written: list[tuple[Path, bytes]] = []
    for name, document in documents.items():
        copies = COPIES.get(args.app, {}).get(name, [])
        parts = [APPS_DIR / part for part in PARTS.get(args.app, {}).get(name, [])]
        written += [(file, document) for file in [cache_dir / name, *(APPS_DIR / copy for copy in copies)]]
        written += [(part, part_of(document, part)) for part in parts]
    for file, document in written:
        write_cache(document, file)
        print(f"Wrote {file.relative_to(ROOT)}", flush=True)

    if args.frontend:
        print("pnpm generate:api:build", flush=True)
        return subprocess.run(
            ["pnpm", "generate:api:build"], cwd=app_dir / "frontend"
        ).returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
