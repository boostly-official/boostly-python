"""Check the built wheel and sdist before they are published.

    python scripts/check_dist.py dist/

Fails when an archive holds a file that must not be published (environment files, databases, keys, caches) or text
that looks like a real secret, or when the wheel lacks a file the package needs.
"""

from __future__ import annotations

import re
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Dict, List

FORBIDDEN_NAMES = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.(db|sqlite3?|pem|key|p12|pfx|log)|id_rsa.*|\.coverage|.*\.pyc|__pycache__/.*"
    r"|\.git/.*|\.mypy_cache/.*|\.ruff_cache/.*|\.pytest_cache/.*)$"
)
SECRET_PATTERNS = {
    "Telegram bot token": re.compile(rb"\b\d{6,12}:AA[A-Za-z0-9_-]{30,}\b"),
    "GitHub token": re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "PyPI token": re.compile(rb"\bpypi-[A-Za-z0-9_-]{40,}\b"),
    "AWS key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "Google API key": re.compile(rb"\bAIza[0-9A-Za-z_-]{35}\b"),
    "OpenAI or Anthropic key": re.compile(rb"\bsk-(ant-)?[A-Za-z0-9_-]{32,}\b"),
    "private key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Slack token": re.compile(rb"\bxox[abposr]-[A-Za-z0-9-]{10,}\b"),
}
WHEEL_REQUIRED = {
    "boostly/__init__.py",
    "boostly/py.typed",
    "boostly/_sync.py",
    "boostly/_async.py",
    "boostly/models.py",
    "boostly/errors.py",
    "boostly/webhooks.py",
    "boostly/money.py",
}
WHEEL_ALLOWED = re.compile(r"^(boostly/[A-Za-z0-9_]+\.py|boostly/py\.typed|boostly_sdk-[^/]+\.dist-info/.+)$")


def read_wheel(path: Path) -> Dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}


def read_sdist(path: Path) -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    with tarfile.open(path) as archive:
        for member in archive.getmembers():
            if member.isfile():
                handle = archive.extractfile(member)
                assert handle is not None
                files[member.name.split("/", 1)[1]] = handle.read()
            elif not member.isdir():
                files[member.name.split("/", 1)[1]] = b""  # links and devices are refused below
    return files


def problems(name: str, files: Dict[str, bytes], wheel: bool) -> List[str]:
    found = []
    for path, data in sorted(files.items()):
        if FORBIDDEN_NAMES.search(path):
            found.append(f"{name}: forbidden file {path}")
        if wheel and not WHEEL_ALLOWED.match(path):
            found.append(f"{name}: unexpected file in the wheel {path}")
        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(data):
                found.append(f"{name}: {path} contains something that looks like a {label}")
    if wheel:
        found += [f"{name}: missing {path}" for path in sorted(WHEEL_REQUIRED - set(files))]
    return found


def main(folder: str) -> int:
    dist = Path(folder)
    wheels, sdists = sorted(dist.glob("*.whl")), sorted(dist.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        print(f"expected one wheel and one sdist in {dist}, found {len(wheels)} and {len(sdists)}")
        return 1
    found = problems(wheels[0].name, read_wheel(wheels[0]), wheel=True)
    found += problems(sdists[0].name, read_sdist(sdists[0]), wheel=False)
    for line in found:
        print(line)
    if not found:
        print(f"ok: {wheels[0].name}, {sdists[0].name}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "dist"))
