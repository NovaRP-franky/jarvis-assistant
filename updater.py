"""Auto-updater: pulls the latest Jarvis files from GitHub when a newer version is published."""
import ast
import base64
import hashlib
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

# Public half of the author's signing key. Updates not signed by the matching private key are rejected.
PUB_N = int("e43986dc32989db96dabfcf0b39ae7e840625a36f54451880cb6df43de6997c18338207eb3d71cc24d0662108cd8cf479f04f9e837eeb4e92388713341df1b735f070c20870b7d8361fd1c5a38fb5da5e2391868d7b2bd8fb3be119ad51d29940020860c7805a2241f490c80bc739df7517ace1e1dc39c8e2968d3bbeaccd7c4bdaa1a0611b83e9ffdc33b055c396038a53a61c2ed6560a6ff869d4204c75c0a4cba6549a11f8b56f0531c9960c20fbcfe910b1deff551040f98672d24edb5214d82881804d080706ba3617cdc6b7dcdf7c6572096c89285dd80ffade1ae9e61d516507c0b87163f07de3840cd701655553ee3335d9a47985f03d52ff81be5c9f62a5aa5953f9510b2ba60022235b738937fd4c222d25e33741e2fe6fd7d8bce09e90a8bde039c41fdf1b154ef6c6cde3efb61425fc2b85e44dc9ca4e8fc098e16237634947754ce51acfb45a423eb00dc20b9000b08bd7ca5b4b5b19f9a25ff246f471866911be21843dea0bcc8b4c8b9e42f01ea2062befcdbed23c4f4e351", 16)
PUB_E = 65537


def _verify(data, sig):
    k = (PUB_N.bit_length() + 7) // 8
    if len(sig) != k:
        return False
    em = pow(int.from_bytes(sig, "big"), PUB_E, PUB_N).to_bytes(k, "big")
    prefix = bytes.fromhex("3031300d060960864801650304020105000420")
    t = prefix + hashlib.sha256(data).digest()
    return em == b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t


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
        raw = _get("version.json")
        if not _verify(raw, base64.b64decode(_get("version.sig").strip())):
            print("Update rejected: bad signature")
            return None
        manifest = json.loads(raw.decode("utf-8-sig"))
        remote = int(manifest["version"])
        if remote <= local_version():
            return None
        files = [f for f in manifest["files"] if "/" not in f and "\\" not in f and not f.startswith(".")]
        tmp = tempfile.mkdtemp(prefix="jarvis_update_")
        for name in files:
            data = _get(name)
            if hashlib.sha256(data).hexdigest() != manifest["hashes"][name]:
                raise ValueError("hash mismatch for " + name)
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
