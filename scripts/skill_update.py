"""Release checks and installation for the ARTCLAW Skill. No API credentials."""
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile
from concurrent.futures import Future
from contextlib import contextmanager
from pathlib import Path

MANIFEST_URL = "https://raw.githubusercontent.com/ArtClaw1/artclaw-skill/main/manifest.json"
ARCHIVE_URL = "https://github.com/ArtClaw1/artclaw-skill/archive/refs/heads/main.zip"
CHECK_INTERVAL = 24 * 60 * 60
MANIFEST_BUDGET = 2
ARCHIVE_BUDGET = 6


def version(manifest):
    value = manifest.get("version") if isinstance(manifest, dict) else None
    if (not isinstance(value, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value)
            or manifest.get("name") != "artclaw-creative-suite"):
        raise ValueError("Invalid ARTCLAW Skill manifest")
    return tuple(map(int, value.split(".")))


def _fetch(url, timeout, limit):
    import requests

    with requests.get(url, timeout=timeout, stream=True) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError("Skill download exceeds size limit")
        return bytes(data)


def _download(url, limit, automatic, budget):
    if not automatic:
        return _fetch(url, (15, 120), limit)

    # A requests timeout only bounds inactivity. A late download must never
    # delay authentication or change files after the caller has moved on.
    result = Future()

    def read():
        try:
            result.set_result(_fetch(url, (2, budget), limit))
        except Exception as exc:  # noqa: BLE001 - Propagate worker errors to the caller.
            result.set_exception(exc)

    threading.Thread(target=read, daemon=True).start()
    return result.result(timeout=budget)


def manifest_digest(manifest):
    """Detect local metadata edits without hashing the digest itself."""
    update = dict(manifest["update"])
    update.pop("manifestSha256", None)
    data = json.dumps(dict(manifest, update=update), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def validate_release(manifest):
    hashes = manifest.get("update", {}).get("files")
    required = {"SKILL.md", "__init__.py", "scripts/artclaw.py",
                "scripts/workflow_client.py", "scripts/skill_update.py"}
    if not isinstance(hashes, dict) or not required.issubset(hashes):
        raise ValueError("Missing release checksums")
    for name in hashes:
        if (not re.fullmatch(r"[a-zA-Z0-9_./-]+", name) or name == "manifest.json"
                or any(part.startswith(".") or not part for part in name.split("/"))):
            raise ValueError(f"Invalid release path: {name}")
    if manifest["update"].get("manifestSha256") != manifest_digest(manifest):
        raise ValueError("Invalid manifest checksum")
    return hashes


def _release_files(remote, automatic):
    hashes = validate_release(remote)
    limit = 8 * 1024 * 1024
    data = _download(ARCHIVE_URL, limit, automatic, ARCHIVE_BUDGET)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > limit:
            raise ValueError("Skill archive exceeds size limit")
        prefix = "artclaw-skill-main/"
        manifest = archive.read(prefix + "manifest.json")
        if json.loads(manifest) != remote:
            raise ValueError("Release changed during download. Check again.")
        files = {}
        for name, digest in hashes.items():
            content = archive.read(prefix + name)
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError(f"Invalid release checksum for {name}")
            files[name] = content
        files["manifest.json"] = manifest  # Commit the version last.
        return files


def _install(root, files, current, automatic, dry_run):
    added, modified = [], []
    changes = {}
    for name, data in files.items():
        dest = root / name
        if dest.resolve() != dest or dest.is_symlink():
            raise ValueError(f"Refusing to update a linked path: {name}")
        if dest.exists():
            old = dest.read_bytes()
            if old == data:
                continue
            if automatic and name != "manifest.json":
                expected = current.get("update", {}).get("files", {}).get(name)
                if hashlib.sha256(old).hexdigest() != expected:
                    return {"status": "local_changes"}
            modified.append(name)
        else:
            added.append(name)
        changes[dest] = data

    if changes and not dry_run:
        # Stage everything on the same filesystem. Restore originals on write failure.
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            staged = {}
            for i, (dest, data) in enumerate(changes.items()):
                dest.parent.mkdir(parents=True, exist_ok=True)
                src = Path(tmp) / str(i)
                src.write_bytes(data)
                backup = None
                if dest.exists():
                    shutil.copymode(dest, src)
                    backup = src.with_suffix(".bak")
                    shutil.copy2(dest, backup)
                staged[dest] = (src, backup)
            installed = {}
            try:
                for dest, (src, backup) in staged.items():
                    os.replace(src, dest)
                    installed[dest] = backup
            except OSError:
                for dest, backup in reversed(installed.items()):
                    if backup is None:
                        dest.unlink()
                    else:
                        os.replace(backup, dest)
                raise

    return {"status": "dry_run" if dry_run else "updated", "added": added,
            "modified": modified, "unchanged_count": len(files) - len(changes)}


@contextmanager
def _lock(state):
    state.mkdir(parents=True, exist_ok=True)
    lock = state / "lock"
    # Recover from a process killed during an earlier check.
    if lock.exists() and time.time() - lock.stat().st_mtime > 3600:
        lock.rmdir()
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError("Another Skill update is in progress") from None
    try:
        yield
    finally:
        lock.rmdir()


def run(root, state_dir, *, automatic=False, check_only=False, dry_run=False):
    key = hashlib.sha256(os.fsencode(root)).hexdigest()[:16]
    state = state_dir / "updates" / key
    with _lock(state):
        checked = state / "checked"
        if automatic:
            if checked.exists() and 0 <= time.time() - checked.stat().st_mtime < CHECK_INTERVAL:
                return None
            checked.touch()

        current = json.loads((root / "manifest.json").read_bytes())
        remote = json.loads(_download(MANIFEST_URL, 128 * 1024, automatic, MANIFEST_BUDGET))
        local, latest = version(current), version(remote)
        result = {"current_version": current["version"], "latest_version": remote["version"]}
        if latest < local or (latest == local and (automatic or check_only)):
            return None if automatic else dict(result, status="up_to_date")
        if check_only:
            return dict(result, status="major_available" if latest[0] > local[0] else "available")

        notified = state / "notified"
        if automatic and latest[0] > local[0]:
            result["status"] = "major_available"
        elif automatic and current["update"].get("manifestSha256") != manifest_digest(current):
            result["status"] = "local_changes"
        else:
            files = _release_files(remote, automatic)
            result.update(_install(root, files, current, automatic, dry_run))
        if automatic and result["status"] != "updated":
            notice = result["status"] + ":" + remote["version"]
            if notified.exists() and notified.read_text() == notice:
                return None
            notified.write_text(notice)
        return result
