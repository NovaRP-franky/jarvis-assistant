"""Jarvis: a voice assistant. Say "Jarvis, <command>". Use --text to type instead."""
import argparse
import json
import os
import re
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from datetime import datetime

import requests

WAKE_RE = None
DEBUG = False
ASLEEP = False


def EVENT(kind, text=""):
    """UI hook; jarvis_ui.py replaces this to receive state/transcript events."""

SETTINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
DEFAULTS = {
    "user_name": "sir",              # what Jarvis calls you
    "assistant_name": "Jarvis",      # wake word / name
    "wake_aliases": "",              # extra mis-hearings, comma separated
    "voice": os.getenv("JARVIS_VOICE", "en-GB-RyanNeural"),
    "voice_speed": -5,               # percent, -50..50
    "voice_pitch": -5,               # Hz, -20..20
    "backend": os.getenv("JARVIS_BACKEND", "ollama"),   # ollama or openai
    "model": os.getenv("OLLAMA_MODEL", "llama3.2"),
    "openai_model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
    "personality": "witty and concise",
    "theme": "Arc Blue",
    "accent": "",                    # optional hex colour override, e.g. #ff8800
    "greet_on_start": True,
    "auto_update": True,             # check GitHub for new versions on start
    "playlists": {},                 # "name": "spotify / apple music playlist link"
    "custom_apps": {},               # "phrase": "path, url or command"
    "quick_buttons": [["What time is it", "Time"], ["What's the weather in London", "Weather"],
                      ["Tell me a joke", "Joke"], ["Go to sleep", "Sleep"]],
}
SETTINGS = dict(DEFAULTS)
BACKEND = OLLAMA_MODEL = OPENAI_MODEL = SYSTEM_PROMPT = TTS_VOICE = ""
USER_NAME = NAME = "Jarvis"
PLAYLISTS = {}
CUSTOM_APPS = {}


def load_settings():
    data = {}
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        pass
    SETTINGS.clear()
    SETTINGS.update(DEFAULTS)
    SETTINGS.update({k: v for k, v in data.items() if k in DEFAULTS})
    apply_settings()


def save_settings(new=None):
    if new:
        SETTINGS.update({k: v for k, v in new.items() if k in DEFAULTS})
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(SETTINGS, f, indent=2, ensure_ascii=False)
    apply_settings()


def apply_settings():
    global BACKEND, OLLAMA_MODEL, OPENAI_MODEL, SYSTEM_PROMPT, TTS_VOICE, USER_NAME, NAME, WAKE_RE, CUSTOM_APPS, PLAYLISTS
    s = SETTINGS
    BACKEND, OLLAMA_MODEL, OPENAI_MODEL = s["backend"], s["model"], s["openai_model"]
    TTS_VOICE = s["voice"]
    USER_NAME = (s["user_name"] or "sir").strip()
    NAME = (s["assistant_name"] or "Jarvis").strip()
    SYSTEM_PROMPT = (
        f"You are {NAME}, a voice assistant. Your personality: {s['personality']}. "
        f"Address the user as {USER_NAME}. Reply in one or two short spoken sentences, no markdown."
    )
    PLAYLISTS = {k.lower().strip(): v for k, v in (s["playlists"] or {}).items() if k.strip()}
    CUSTOM_APPS = {k.lower().strip(): v for k, v in (s["custom_apps"] or {}).items() if k.strip()}
    words = [NAME.lower()] + [a.strip().lower() for a in s["wake_aliases"].split(",") if a.strip()]
    if NAME.lower() == "jarvis":
        words += ["travis", "jarvas", "jervis", "charvis", "garvis", "service", "jarvi", "harvest"]
    alt = "|".join(re.escape(w) for w in dict.fromkeys(words))
    WAKE_RE = re.compile(r"(?:(?:hello|hey|hi|ok|okay|yo)[ ,]+)?\b(?:" + alt + r")\b[ ,.]*")


load_settings()

APPS = {
    "notepad": "notepad", "calculator": "calc", "chrome": "chrome",
    "edge": "msedge", "explorer": "explorer", "spotify": "spotify",
    "paint": "mspaint", "settings": "ms-settings:", "terminal": "wt",
    "vscode": "code", "code": "code",
}

_tts_lock = threading.Lock()
_engine = None
history = []



def _play_mp3(path):
    import ctypes
    mci = ctypes.windll.winmm.mciSendStringW
    mci('close jarvis', None, 0, 0)
    mci(f'open "{path}" type mpegvideo alias jarvis', None, 0, 0)
    mci('play jarvis wait', None, 0, 0)
    mci('close jarvis', None, 0, 0)


def _speak_neural(text):
    import asyncio
    import tempfile
    import edge_tts
    path = os.path.join(tempfile.gettempdir(), "jarvis_tts.mp3")
    asyncio.run(edge_tts.Communicate(text, TTS_VOICE, rate=f"{int(SETTINGS['voice_speed']):+d}%", pitch=f"{int(SETTINGS['voice_pitch']):+d}Hz").save(path))
    _play_mp3(path)


def speak(text):
    print(f"Jarvis: {text}")
    EVENT("jarvis", text)
    EVENT("state", "speaking")
    try:
        _speak_blocking(text)
    finally:
        EVENT("state", "sleeping" if ASLEEP else "listening")


def _speak_blocking(text):
    with _tts_lock:
        try:
            _speak_neural(text)
            return
        except Exception as e:
            print("(neural voice unavailable, using fallback:", e, ")")
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.setProperty("rate", 175)
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as e:
            print("(voice error:", e, ")")


# ---------- skills ----------
_start_apps = None


def _find_start_app(name):
    import difflib
    global _start_apps
    if _start_apps is None:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
             "Get-StartApps | ForEach-Object { $_.Name + '|' + $_.AppID }"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=0x08000000).stdout or ""
        _start_apps = [l.split("|", 1) for l in out.splitlines() if "|" in l]
    name = name.lower().strip(" .")
    if not name:
        return None
    exact = [a for a in _start_apps if a[0].lower() == name]
    partial = sorted((a for a in _start_apps if name in a[0].lower()), key=lambda a: len(a[0]))
    words = [a for a in _start_apps if all(w in a[0].lower() for w in name.split())]
    if exact or partial or words:
        return (exact or partial or words)[0]
    names = [a[0].lower() for a in _start_apps]
    close = difflib.get_close_matches(name, names, n=1, cutoff=0.7)
    return next(a for a in _start_apps if a[0].lower() == close[0]) if close else None


FOLDERS = {
    "downloads": "shell:Downloads", "documents": "shell:Personal",
    "pictures": "shell:My Pictures", "music": "shell:My Music",
    "videos": "shell:My Video", "desktop": "shell:Desktop",
    "this pc": "shell:MyComputerFolder", "recycle bin": "shell:RecycleBinFolder",
}
SITES = {
    "youtube": "youtube.com", "gmail": "mail.google.com", "google": "google.com",
    "netflix": "netflix.com", "twitter": "x.com", "reddit": "reddit.com",
    "github": "github.com", "facebook": "facebook.com", "instagram": "instagram.com",
    "amazon": "amazon.com", "twitch": "twitch.tv", "chatgpt": "chatgpt.com",
}


def _shell_start(target):
    import ctypes
    return ctypes.windll.shell32.ShellExecuteW(None, "open", target, None, None, 1) > 32


def open_app(name):
    import shutil
    key = re.sub(r"^(the|my)\s+", "", name.strip(" .?!").lower())
    key = re.sub(r"\s+(app|application|program)$", "", key)
    custom = CUSTOM_APPS.get(name.strip(" .?!").lower()) or CUSTOM_APPS.get(key)
    if custom:
        if re.match(r"https?://", custom):
            webbrowser.open(custom)
        elif not _shell_start(custom):
            subprocess.Popen(custom, shell=True)
        return f"Opening {name}."
    if key in FOLDERS:
        subprocess.Popen(["explorer.exe", FOLDERS[key]])
        return f"Opening {key}."
    app = _find_start_app(key)
    if app:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app[1]}"])
        return f"Opening {app[0]}."
    cmd = APPS.get(key, key)
    if shutil.which(cmd) or cmd.endswith(":"):
        subprocess.Popen(f'start "" "{cmd}"', shell=True)
        return f"Opening {name}."
    # App Paths registry / Run-dialog style names (e.g. "winword", "cmd")
    for cand in (cmd, cmd.replace(" ", "") + ".exe", cmd + ".exe"):
        if _shell_start(cand):
            return f"Opening {name}."
    site = SITES.get(key) or (key if re.fullmatch(r"[\w-]+\.[a-z]{2,}", key) else None)
    if site:
        webbrowser.open("https://" + site)
        return f"Opening {key}."
    return f"I couldn't find an app called {name}."

def web_search(query):
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))
    return f"Searching for {query}."


def play_music(query):
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    return f"Looking up {query} on YouTube."


MUSIC_PS = r"""
param([string]$App, [string]$Item = '')
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$AE = [Windows.Automation.AutomationElement]
function Find-Win {
    $AE::RootElement.FindAll('Children', [Windows.Automation.Condition]::TrueCondition) |
        ? { $_.Current.Name -like "*$App*" } | select -First 1
}
$w = $null
for ($i = 0; $i -lt 40 -and -not $w; $i++) { $w = Find-Win; if (-not $w) { Start-Sleep -Milliseconds 500 } }
if (-not $w) { 'nowindow'; exit }
try { $w.SetFocus() } catch {}
Start-Sleep -Milliseconds 1500
function Press($el) {
    $o = $null
    if ($el.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern, [ref]$o)) { $o.Invoke(); return $true }
    if ($el.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern, [ref]$o)) { $o.Select(); return $true }
    return $false
}
if ($Item) {
    $all = $w.FindAll('Descendants', [Windows.Automation.Condition]::TrueCondition)
    $hit = $all | ? { $_.Current.Name -eq $Item -and $_.Current.ControlType.ProgrammaticName -eq 'ControlType.ListItem' } | select -First 1
    if (-not $hit) { $hit = $all | ? { $_.Current.Name -like "*$Item*" -and $_.Current.ControlType.ProgrammaticName -eq 'ControlType.ListItem' } | select -First 1 }
    if (-not $hit) { 'notfound'; exit }
    [void](Press $hit)
    Start-Sleep -Seconds 2
}
$btn = $null
for ($i = 0; $i -lt 10 -and -not $btn; $i++) {
    $all = $w.FindAll('Descendants', [Windows.Automation.Condition]::TrueCondition)
    $btn = $all | ? { $_.Current.AutomationId -eq 'PlayButtonElement' } | select -First 1
    if (-not $btn) { $btn = $all | ? { $_.Current.Name -eq 'Play' -and $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button' -and $_.Current.AutomationId -ne 'TransportControl_PlayPauseStop' } | select -First 1 }
    if (-not $btn) { Start-Sleep -Milliseconds 700 }
}
if ($btn -and (Press $btn)) { 'playing' } else { 'noplay' }
"""


def _music_ui(app, item=""):
    """Click Play in the Apple Music / Spotify desktop app (optionally on a named sidebar playlist)."""
    path = os.path.join(os.environ.get("TEMP", "."), "jarvis_musicctl.ps1")
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(MUSIC_PS)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path, "-App", app, "-Item", item],
                       capture_output=True, text=True, timeout=90, creationflags=0x08000000)
    return (r.stdout or "").strip().splitlines()[-1] if (r.stdout or "").strip() else ""


def _link_to_uri(link):
    link = link.strip()
    if m := re.match(r"https?://open\.spotify\.com/(?:intl-\w+/)?(playlist|album|artist|track|show)/(\w+)", link):
        return f"spotify:{m.group(1)}:{m.group(2)}", "Spotify"
    if link.startswith("spotify:"):
        return link, "Spotify"
    if "music.apple.com" in link:
        return "musics://" + re.sub(r"^\w+://", "", link), "Apple Music"
    return link, None


def play_playlist(name, service=None):
    name = name.strip(" .?!")
    link = PLAYLISTS.get(name.lower())
    if link:
        uri, app = _link_to_uri(link)
        app = app or ("Spotify" if (service or "").startswith("spot") else "Apple Music")
        os.startfile(uri)
        ok = _music_ui(app)
        return f"Playing {name} on {app}." if ok == "playing" else f"I've opened {name} on {app}, but you may need to press play."
    if (service or "").startswith("spot"):
        os.startfile("spotify:search:" + urllib.parse.quote(name))
        return f"Searching Spotify for {name}. Add its link in settings if you want me to start it automatically."
    open_app("apple music")
    ok = _music_ui("Apple Music", name)
    if ok == "playing":
        return f"Playing {name} on Apple Music."
    if ok == "notfound":
        webbrowser.open("https://music.apple.com/search?term=" + urllib.parse.quote(name))
        return f"I couldn't find a playlist called {name} in your Apple Music library."
    return "I couldn't control Apple Music."


def play_on_service(query, service):
    if service.startswith("spot"):
        os.startfile("spotify:search:" + urllib.parse.quote(query))
        return f"Searching Spotify for {query}."
    os.startfile("musics://music.apple.com/search?term=" + urllib.parse.quote(query))
    return f"Searching Apple Music for {query}."


def weather(city):
    try:
        r = requests.get(f"https://wttr.in/{urllib.parse.quote(city)}?format=%l:+%C,+%t,+wind+%w", timeout=8)
        return r.text.strip()
    except Exception:
        return "I couldn't reach the weather service."


def set_reminder(amount, unit, what):
    seconds = int(amount) * (3600 if unit.startswith("hour") else 60 if unit.startswith("min") else 1)
    threading.Timer(seconds, lambda: speak(f"Reminder: {what}")).start()
    return f"Okay, I'll remind you to {what} in {amount} {unit}."


def time_in(place):
    from zoneinfo import ZoneInfo, available_timezones
    city = place.strip(" ?.").replace(" ", "_").lower()
    for tz in sorted(available_timezones()):
        if tz.lower().rsplit("/", 1)[-1] == city:
            now = datetime.now(ZoneInfo(tz))
            return now.strftime(f"It's %I:%M %p in {place.strip(' ?.').title()}.")
    return f"I don't know the time zone for {place}."


MEDIA_KEYS = {"next": 0xB0, "prev": 0xB1, "playpause": 0xB3, "mute": 0xAD, "down": 0xAE, "up": 0xAF}


def media_key(name, times=1):
    import ctypes
    for _ in range(times):
        ctypes.windll.user32.keybd_event(MEDIA_KEYS[name], 0, 1, 0)
        ctypes.windll.user32.keybd_event(MEDIA_KEYS[name], 0, 3, 0)


def media_control(c):
    """System media keys: control YouTube (in Chrome/Edge), Apple Music, Spotify, etc."""
    if len(c.split()) > 6:
        return None
    if re.search(r"\b(?:next|skip|forward)\b", c) and re.search(r"\b(?:song|track|video|one|music|skip)\b", c):
        media_key("next")
        return "Skipping to the next one."
    if re.search(r"\b(?:previous|last|back|rewind)\b", c) and re.search(r"\b(?:song|track|video|one|music|go back)\b", c):
        media_key("prev")
        return "Going back."
    if re.fullmatch(r"(?:please )?(?:pause|resume|unpause|continue|play|stop)(?: the)?(?: music| song| video| it| playback)?(?: please)?", c):
        media_key("playpause")
        return "Done."
    if re.search(r"\bvolume up\b|\b(?:louder|turn it up|turn up the volume)\b", c):
        media_key("up", 5)
        return "Volume up."
    if re.search(r"\bvolume down\b|\b(?:quieter|turn it down|turn down the volume)\b", c):
        media_key("down", 5)
        return "Volume down."
    if re.fullmatch(r"(?:un)?mute(?: it| the sound| the volume)?", c):
        media_key("mute")
        return "Done."
    return None


def handle_skill(cmd):
    """Return a reply if a built-in skill matches, else None."""
    c = cmd.lower().strip()
    if reply := media_control(c.strip(" .!?")):
        return reply
    if m := re.match(r"(?:open|launch|start) (.+)", c):
        return open_app(m.group(1))
    if m := re.match(r"(?:search|google|look up)(?: for)? (.+)", c):
        return web_search(m.group(1))
    if m := re.match(r"play (?:my |the |our )?(.+?) playlist(?: on (spotify|apple music))?$", c):
        return play_playlist(m.group(1), m.group(2))
    if m := re.match(r"play (.+?) on (spotify|apple music)$", c):
        return play_on_service(m.group(1), m.group(2))
    if m := re.match(r"play (.+)", c):
        return play_music(m.group(1))
    if m := re.match(r"(?:what's|what is|how's)? ?the weather(?: like)?(?: in (.+))?", c):
        return weather(m.group(1) or "")
    if m := re.match(r"remind me to (.+?) in (\d+) (second|minute|hour)s?", c):
        return set_reminder(m.group(2), m.group(3), m.group(1))
    if m := re.search(r"time (?:is it )?in (.+)", c):
        return time_in(m.group(1))
    if "time" in c and len(c) < 25:
        return datetime.now().strftime("It's %I:%M %p.")
    if "date" in c and len(c) < 25:
        return datetime.now().strftime("Today is %A, %B %d.")
    words = c.split()
    wants_sleep = (
        len(words) <= 5
        and re.search(r"\bsleep\b", c)
        and not re.match(r"(?:how|what|why|when|do|does|is|can|did)\b", c)
    ) or re.fullmatch(r"(?:go to |goto |scott to )?(?:stand ?by|be quiet|stop listening|shut up)(?: now)?(?: please)?", c)
    if wants_sleep:
        global ASLEEP
        ASLEEP = True
        return f"Going to sleep. Say {NAME} when you need me."
    if c in ("exit", "quit", "goodbye", "shut down"):
        raise SystemExit
    return None


# ---------- brain ----------
def ask_llm(text):
    history.append({"role": "user", "content": text})
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + history[-12:]
    try:
        if BACKEND == "openai":
            r = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
                json={"model": OPENAI_MODEL, "messages": msgs}, timeout=60)
            reply = r.json()["choices"][0]["message"]["content"]
        else:
            r = requests.post(
                "http://localhost:11434/api/chat",
                json={"model": OLLAMA_MODEL, "messages": msgs, "stream": False}, timeout=120)
            reply = r.json()["message"]["content"]
    except Exception as e:
        reply = f"My brain is offline: {e}"
    history.append({"role": "assistant", "content": reply})
    return reply


def respond(cmd):
    EVENT("user", cmd)
    EVENT("state", "thinking")
    try:
        reply = handle_skill(cmd) or ask_llm(cmd)
    except SystemExit:
        raise
    except Exception as e:
        print("Command error:", repr(e))
        reply = "Sorry, something went wrong with that."
    speak(reply)


# ---------- input ----------
RATE = 16000


def record_phrase(threshold, wait=None, max_seconds=10):
    """Record until speech ends (energy-based). Returns int16 bytes or None."""
    import numpy as np
    import sounddevice as sd
    block = int(RATE * 0.1)
    frames, started, silent, waited = [], False, 0, 0
    with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=block) as stream:
        while True:
            data, _ = stream.read(block)
            loud = np.abs(data).mean() > threshold
            if loud:
                started, silent = True, 0
            if started:
                frames.append(data.copy())
                silent += 0 if loud else 1
                if silent > 8 or len(frames) > max_seconds * 10:
                    break
            else:
                waited += 1
                if wait and waited > wait * 10:
                    return None
    return np.concatenate(frames).tobytes()


def transcribe(rec, pcm):
    import speech_recognition as sr
    try:
        return rec.recognize_google(sr.AudioData(pcm, RATE, 2)).lower()
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print("Speech service error:", e)
        return ""


def listen_loop():
    import numpy as np
    import sounddevice as sd
    import speech_recognition as sr
    rec = sr.Recognizer()
    block = sd.rec(int(RATE * 1.5), samplerate=RATE, channels=1, dtype="int16", blocking=True)
    levels = np.abs(block[: len(block) // 1600 * 1600].reshape(-1, 1600)).mean(axis=1)
    ambient = float(np.median(levels))
    threshold = min(max(ambient * 4, 25), 150)
    print(f"Mic ambient level {ambient:.0f}, speech threshold {threshold:.0f}")
    if SETTINGS["greet_on_start"]:
        speak(f"{NAME} online. Say {NAME}, then your command.")
    else:
        EVENT("state", "listening")
    while True:
        try:
            pcm = record_phrase(threshold)
            heard = transcribe(rec, pcm)
            if DEBUG:
                print("Heard:", repr(heard))
            if not heard:
                continue
            print("Heard:", heard)
            wake = WAKE_RE.match(heard)
            if not wake:
                continue
            global ASLEEP
            if ASLEEP:
                ASLEEP = False
                EVENT("state", "listening")
            cmd = heard[wake.end():].strip(" ,.")
            if not cmd:
                greeting = heard.startswith(("hello", "hi", "hey"))
                speak(f"Hello, {USER_NAME}. How can I help?" if greeting else "Yes?")
                pcm = record_phrase(threshold, wait=6)
                cmd = transcribe(rec, pcm) if pcm else ""
            if cmd:
                respond(cmd)
        except SystemExit:
            raise
        except Exception as e:
            print("Listener error (continuing):", repr(e))
            EVENT("state", "listening")


def text_loop():
    speak(f"{NAME} online. Type a command.")
    while True:
        respond(input("> "))


if __name__ == "__main__":
    if sys.stdout is None:  # launched headless via pythonw at startup
        sys.stdout = sys.stderr = open(os.path.join(os.path.dirname(__file__), "jarvis.log"), "a", buffering=1)
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", action="store_true", help="type instead of speak")
    ap.add_argument("--device", type=int, help="input device index (see --list-devices)")
    ap.add_argument("--list-devices", action="store_true")
    ap.add_argument("--debug", action="store_true", help="print everything heard")
    args = ap.parse_args()
    DEBUG = args.debug
    if args.list_devices:
        import sounddevice as sd
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0:
                print(i, d["name"])
        raise SystemExit
    if args.device is not None:
        import sounddevice as sd
        sd.default.device = (args.device, None)
    try:
        text_loop() if args.text else listen_loop()
    except (SystemExit, KeyboardInterrupt):
        speak("Goodbye.")
