"""Auto-updater: pulls the latest Jarvis files from GitHub when a newer version is published."""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO = "NovaRP-franky/jarvis-assistant"
BASE = f"https://raw.githubusercontent.com/{REPO}/main/"
HERE = os.path.dirname(os.path.abspath(__file__))


def _get(name):
    req = urllib.request.Request(f"{BASE}{name}?t={int(time.time())}", headers={"User-Agent": "jarvis-updater"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def local_version():
    try:
        with open(os.path.join(HERE, "version.json"), encoding="utf-8-sig") as f:
            return int(json.load(f).get("version", 0))
    except (OSError, ValueError):
        return 0


def check_and_update():
    """Returns (version, notes) if an update was installed, otherwise None. Never raises."""
    try:
        manifest = json.loads(_get("version.json").decode("utf-8-sig"))
        remote = int(manifest["version"])
        if remote <= local_version():
            return None
        files = [f for f in manifest["files"] if "/" not in f and "\\" not in f and not f.startswith(".")]
        tmp = tempfile.mkdtemp(prefix="jarvis_update_")
        for name in files:
            data = _get(name)
            if name.endswith(".py"):
                ast.parse(data.decode("utf-8"))  # refuse to install a broken script
            with open(os.path.join(tmp, name), "wb") as f:
                f.write(data)

        req_new, req_old = os.path.join(tmp, "requirements.txt"), os.path.join(HERE, "requirements.txt")
        if os.path.exists(req_new) and (not os.path.exists(req_old) or open(req_new, "rb").read() != open(req_old, "rb").read()):
            subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install", "-q",
                            "--disable-pip-version-check", "-r", req_new],
                           capture_output=True, creationflags=0x08000000, timeout=600)

        backup = os.path.join(HERE, "_previous")
        shutil.rmtree(backup, ignore_errors=True)
        os.makedirs(backup)
        for name in files:
            old = os.path.join(HERE, name)
            if os.path.exists(old):
                shutil.copy2(old, backup)
            shutil.copy2(os.path.join(tmp, name), old)
        with open(os.path.join(HERE, "version.json"), "w", encoding="utf-8") as f:
            json.dump({"version": remote}, f)
        shutil.rmtree(tmp, ignore_errors=True)
        return remote, manifest.get("notes", "")
    except Exception as e:
        print("Update check failed:", repr(e))
        return None
