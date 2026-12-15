"""Self-update of the packaged window from this project's GitHub releases.

A release carries `RadioSwap-update.zip`: RadioSwap.exe and whatever changed under `_internal/radioswap`.
It is checked against the SHA-256 GitHub reports for it before anything is replaced. A running exe cannot be
overwritten on Windows but can be renamed, so the old one is set aside and removed at the next start.
"""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import urllib.request
import zipfile

VERSION = "0.3.2"
REPO = "ThiagoTodeschini/radio-swap-vi"
ASSET = "RadioSwap-update.zip"
LIMIT = 80 << 20


def _number(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _get(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "RadioSwap", "Accept": "application/octet-stream"
                                               if "/assets/" in url else "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        b = r.read(limit + 1)
    if len(b) > limit:
        raise ValueError("the download is larger than expected")
    return b


def check(url=None):
    """{version, url, sha256} of a newer release with an update file, or None."""
    rel = json.loads(_get(url or f"https://api.github.com/repos/{REPO}/releases/latest", 4 << 20))
    if _number(rel["tag_name"]) <= _number(VERSION):
        return None
    for a in rel.get("assets", []):
        digest = a.get("digest") or ""
        if a["name"] == ASSET and digest.startswith("sha256:"):
            return dict(version=rel["tag_name"].lstrip("v"), url=a["url"], sha256=digest[7:])
    return None


def apply(new, here):
    """Downloads, checks and puts the update in place. The caller restarts."""
    b = _get(new["url"], LIMIT)
    if hashlib.sha256(b).hexdigest() != new["sha256"]:
        raise ValueError("the download does not match its checksum")
    files = {}
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        for i in z.infolist():
            if i.is_dir():
                continue
            if i.filename != "RadioSwap.exe" and not re.fullmatch(r"(_internal/radioswap|_internal/radioswap/data)/[\w.\-]+|LEIA-ME\.txt", i.filename):
                raise ValueError(f"unexpected file in the update: {i.filename}")
            files[i.filename] = z.read(i)
    if not files.get("RadioSwap.exe", b"").startswith(b"MZ"):
        raise ValueError("the update has no program in it")
    moved = []
    try:
        for name, data in files.items():
            path = os.path.join(here, *name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".new", "wb") as f:
                f.write(data)
        for name in files:
            path = os.path.join(here, *name.split("/"))
            if os.path.exists(path):
                os.replace(path, path + ".old")
                moved.append(path)
            os.replace(path + ".new", path)
    except OSError:
        for path in moved:
            os.replace(path + ".old", path)
        raise


def tidy(here):
    for dp, _, names in os.walk(here):
        for n in names:
            if n.endswith((".old", ".new")):
                try:
                    os.remove(os.path.join(dp, n))
                except OSError:
                    pass


def restart():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen([sys.executable], cwd=os.path.dirname(sys.executable), env=env, close_fds=True)
