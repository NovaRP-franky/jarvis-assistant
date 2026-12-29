"""Jarvis HUD: animated arc-reactor UI around the jarvis.py voice engine."""
import math
import os
import queue
import re
import random
import sys
import subprocess
import threading
import time
import tkinter as tk

import jarvis

BG = "#04070d"
PANEL = "#0a111c"
PANEL_2 = "#101a29"
TEXT = "#d8ecf8"
MUTED = "#6f8499"
THEMES = {
    "Arc Blue": ("#19d3ff", "#ffb42e", "#4dffb8"),
    "Stark Gold": ("#ffc933", "#ff6a2e", "#fff2a8"),
    "Emerald": ("#3dff9a", "#e8ff3d", "#9affd0"),
    "Crimson": ("#ff4d5e", "#ffb42e", "#ff9aa5"),
    "Violet": ("#b46bff", "#ffb42e", "#e0b8ff"),
    "Ice White": ("#e8f4ff", "#ffb42e", "#9fe9ff"),
}
VOICES = [
    "en-GB-RyanNeural", "en-GB-ThomasNeural", "en-GB-SoniaNeural", "en-GB-LibbyNeural",
    "en-US-GuyNeural", "en-US-DavisNeural", "en-US-AriaNeural", "en-US-JennyNeural",
    "en-AU-WilliamNeural", "en-AU-NatashaNeural", "en-IE-ConnorNeural", "en-IN-PrabhatNeural",
]
STATES = {}


def build_states():
    name = jarvis.SETTINGS["theme"]
    listen, think, speak = THEMES.get(name, THEMES["Arc Blue"])
    accent = jarvis.SETTINGS["accent"].strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        listen, speak = accent, mix(accent, "#ffffff", 0.45)
    STATES.clear()
    STATES.update({
        "listening": (listen, "LISTENING", 1.0),
        "thinking": (think, "PROCESSING", 3.5),
        "speaking": (speak, "SPEAKING", 2.0),
        "offline": ("#ff5a5a", "OFFLINE", 0.2),
        "sleeping": ("#6b7f99", "ASLEEP", 0.15),
    })

def mix(c1, c2, f):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * f) for i in range(3))


def parse_pairs(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


class Settings:
    """Settings window: edits settings.json and applies changes live."""

    def __init__(self, hud):
        from tkinter import ttk
        self.hud = hud
        s = jarvis.SETTINGS
        w = self.win = tk.Toplevel(hud.root)
        w.title("Jarvis settings")
        w.configure(bg=PANEL)
        w.geometry("560x600+%d+%d" % (hud.root.winfo_rootx() + 60, hud.root.winfo_rooty() + 30))
        w.transient(hud.root)
        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure("TNotebook", background=PANEL, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL_2, foreground=TEXT, padding=(16, 7), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", "#1c3a55")])
        style.configure("TCombobox", fieldbackground=PANEL_2, background=PANEL_2, foreground="#ffffff",
                        arrowcolor=TEXT, borderwidth=0)
        style.configure("Horizontal.TScale", background=PANEL, troughcolor=PANEL_2)
        nb = ttk.Notebook(w)
        nb.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        self.v = {}

        def page(title):
            f = tk.Frame(nb, bg=PANEL, padx=16, pady=12)
            nb.add(f, text=title)
            f.columnconfigure(1, weight=1)
            return f

        def label(f, row, text, hint=""):
            tk.Label(f, text=text, bg=PANEL, fg=TEXT, font=("Segoe UI", 10)).grid(row=row, column=0, sticky="nw", pady=(8, 0))
            if hint:
                tk.Label(f, text=hint, bg=PANEL, fg=MUTED, font=("Segoe UI", 8), justify="left",
                         wraplength=250).grid(row=row + 1, column=0, columnspan=2, sticky="w")

        def entry(f, row, key, text, hint=""):
            label(f, row, text, hint)
            var = tk.StringVar(value=str(s[key]))
            tk.Entry(f, textvariable=var, bg=PANEL_2, fg="#ffffff", insertbackground="#ffffff", relief="flat",
                     font=("Segoe UI", 10)).grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=(8, 0), ipady=4)
            self.v[key] = var

        def combo(f, row, key, text, values, hint=""):
            label(f, row, text, hint)
            var = tk.StringVar(value=str(s[key]))
            ttk.Combobox(f, textvariable=var, values=values).grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=(8, 0))
            self.v[key] = var

        def slider(f, row, key, text, lo, hi, hint=""):
            label(f, row, text, hint)
            var = tk.IntVar(value=int(s[key]))
            ttk.Scale(f, from_=lo, to=hi, variable=var, command=lambda _v, x=var: x.set(round(float(_v)))
                      ).grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=(8, 0))
            self.v[key] = var

        g = page("General")
        entry(g, 0, "user_name", "What I call you", "e.g. sir, boss, Alex")
        entry(g, 2, "assistant_name", "My name (wake word)", "Say this to wake me. Try a name speech recognition hears easily.")
        entry(g, 4, "wake_aliases", "Extra wake-word spellings", "Comma separated words I should also answer to, e.g. travis, service")
        entry(g, 6, "personality", "Personality", "e.g. witty and concise, formal butler, sarcastic")
        for r, (key, text) in enumerate((("greet_on_start", "Speak a greeting when I start"),
                                         ("auto_update", "Automatically install updates"))):
            self.v[key] = tk.BooleanVar(value=bool(s[key]))
            tk.Checkbutton(g, text=text, variable=self.v[key], bg=PANEL, fg=TEXT, selectcolor=PANEL_2,
                           activebackground=PANEL, activeforeground=TEXT).grid(
                row=8 + r, column=0, columnspan=2, sticky="w", pady=(14 if r == 0 else 2, 0))

        vo = page("Voice")
        combo(vo, 0, "voice", "Voice", VOICES, "Any Microsoft Edge neural voice name works.")
        slider(vo, 2, "voice_speed", "Speed", -40, 40)
        slider(vo, 3, "voice_pitch", "Pitch", -20, 20)
        tk.Button(vo, text="Test voice", command=self.test_voice, bg="#1c3a55", fg="#ffffff", relief="flat",
                  padx=14, pady=5).grid(row=4, column=0, sticky="w", pady=16)

        lk = page("Look")
        combo(lk, 0, "theme", "Colour theme", list(THEMES))
        entry(lk, 1, "accent", "Custom accent colour", "Optional hex such as #ff8800. Overrides the theme.")

        ad = page("Apps and buttons")
        tk.Label(ad, text="Custom apps / sites (one per line:  phrase = path or URL)", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 10)).grid(row=0, column=0, columnspan=2, sticky="w")
        self.apps = tk.Text(ad, height=7, bg=PANEL_2, fg="#ffffff", insertbackground="#ffffff", relief="flat",
                            font=("Consolas", 10))
        self.apps.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 2))
        self.apps.insert("1.0", "\n".join(f"{k} = {v}" for k, v in s["custom_apps"].items()))
        tk.Label(ad, text="e.g.  my game = C:\\Games\\game.exe     school = https://classroom.google.com",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).grid(row=2, column=0, columnspan=2, sticky="w")
        tk.Label(ad, text="Quick buttons (one per line:  Label = what to say)", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 10)).grid(row=3, column=0, columnspan=2, sticky="w", pady=(14, 0))
        self.btns = tk.Text(ad, height=6, bg=PANEL_2, fg="#ffffff", insertbackground="#ffffff", relief="flat",
                            font=("Consolas", 10))
        self.btns.grid(row=4, column=0, columnspan=2, sticky="ew", pady=4)
        self.btns.insert("1.0", "\n".join(f"{lab} = {cmd}" for cmd, lab in s["quick_buttons"]))

        br = page("Brain")
        combo(br, 0, "backend", "AI engine", ["ollama", "openai"], "ollama runs locally and free. openai needs OPENAI_API_KEY set.")
        entry(br, 2, "model", "Ollama model", "e.g. llama3.2, llama3.2:1b, mistral (must be pulled first)")
        entry(br, 4, "openai_model", "OpenAI model")

        bar = tk.Frame(w, bg=PANEL)
        bar.pack(fill="x", padx=12, pady=(0, 12))
        for text, cmd, bg in (("Save", self.save, "#1c6a8a"), ("Cancel", w.destroy, PANEL_2),
                              ("Reset to defaults", self.reset, PANEL_2)):
            tk.Button(bar, text=text, command=cmd, bg=bg, fg="#ffffff", relief="flat", padx=16, pady=6,
                      activebackground="#2a4a66", activeforeground="#ffffff").pack(side="right" if text != "Reset to defaults" else "left", padx=4)

    def collect(self):
        out = {k: v.get() for k, v in self.v.items()}
        out["custom_apps"] = parse_pairs(self.apps.get("1.0", "end"))
        out["quick_buttons"] = [[cmd, lab] for lab, cmd in parse_pairs(self.btns.get("1.0", "end")).items()]
        return out

    def test_voice(self):
        saved = dict(jarvis.SETTINGS)
        jarvis.SETTINGS.update({k: v for k, v in self.collect().items() if k in ("voice", "voice_speed", "voice_pitch")})
        jarvis.apply_settings()

        def run():
            jarvis._speak_blocking(f"Hello {jarvis.USER_NAME}. This is how I sound.")
            jarvis.SETTINGS.update(saved)
            jarvis.apply_settings()
        threading.Thread(target=run, daemon=True).start()

    def save(self):
        jarvis.save_settings(self.collect())
        self.hud.apply_look()
        self.win.destroy()

    def reset(self):
        jarvis.save_settings(dict(jarvis.DEFAULTS))
        self.hud.apply_look()
        self.win.destroy()


class HUD:
    def __init__(self, minimized=False):
        self.q = queue.Queue()
        self.state = "listening"
        self.t = 0.0
        self.level = 0.0
        build_states()
        self.cur = STATES["listening"][0]
        self.root = tk.Tk()
        self.root.title("J.A.R.V.I.S.")
        self.root.configure(bg=BG)
        self.root.geometry("1000x620")
        self.root.minsize(820, 540)
        self.particles = [[random.uniform(0, 360), random.uniform(120, 215), random.uniform(0.2, 1.2),
                           random.uniform(1, 2.4)] for _ in range(46)]

        left = tk.Frame(self.root, bg=BG)
        left.grid(row=0, column=0, sticky="ns", padx=(14, 6), pady=14)
        self.canvas = tk.Canvas(left, width=460, height=560, bg=BG, highlightthickness=0)
        self.canvas.pack()

        right = tk.Frame(self.root, bg=BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 16), pady=14)
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        head = tk.Frame(right, bg=BG)
        head.grid(row=0, column=0, sticky="ew")
        self.title = tk.Label(head, text="", bg=BG, fg=TEXT, font=("Segoe UI Semibold", 20))
        self.title.pack(side="left")
        self.pill = tk.Label(head, text="", bg=PANEL_2, fg="#19d3ff", font=("Segoe UI Semibold", 10), padx=14, pady=5)
        self.pill.pack(side="right")
        gear = tk.Label(head, text="\u2699", bg=PANEL_2, fg=TEXT, font=("Segoe UI Symbol", 14), padx=10, pady=2,
                        cursor="hand2")
        gear.pack(side="right", padx=(0, 8))
        gear.bind("<Button-1>", lambda _e: Settings(self))

        box = tk.Frame(right, bg=PANEL, highlightthickness=1, highlightbackground="#16263a")
        box.grid(row=1, column=0, sticky="nsew", pady=(12, 10))
        self.log = tk.Text(box, bg=PANEL, fg=TEXT, font=("Segoe UI", 11), wrap="word", relief="flat",
                           state="disabled", padx=14, pady=12, cursor="arrow", spacing1=2, spacing3=2,
                           highlightthickness=0)
        sb = tk.Scrollbar(box, command=self.log.yview, troughcolor=PANEL, bg=PANEL_2, relief="flat", bd=0, width=10)
        self.log.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        self.log.tag_config("who_j", foreground="#19d3ff", font=("Segoe UI Semibold", 9), lmargin1=6, spacing1=12)
        self.log.tag_config("who_u", foreground=MUTED, font=("Segoe UI Semibold", 9), justify="right",
                            rmargin=6, spacing1=12)
        self.log.tag_config("jarvis", foreground=TEXT, background="#0f2236", lmargin1=14, lmargin2=14,
                            rmargin=90, spacing1=3, spacing3=6)
        self.log.tag_config("user", foreground="#ffffff", background="#1c3a55", justify="right",
                            lmargin1=90, lmargin2=90, rmargin=14, spacing1=3, spacing3=6)
        self.hint = tk.Label(box, text="Say \"Jarvis\" followed by a command, or type below.",
                             bg=PANEL, fg=MUTED, font=("Segoe UI", 10))
        self.hint.place(relx=0.5, rely=0.5, anchor="center")

        self.chips = tk.Frame(right, bg=BG)
        self.chips.grid(row=2, column=0, sticky="ew")

        bar = tk.Frame(right, bg=PANEL_2, highlightthickness=1, highlightbackground="#16263a")
        bar.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.entry = tk.Entry(bar, bg=PANEL_2, fg="#ffffff", insertbackground="#19d3ff", relief="flat",
                              font=("Segoe UI", 12))
        self.entry.pack(side="left", fill="x", expand=True, ipady=9, padx=(12, 0))
        self.entry.bind("<Return>", self.submit)
        send = tk.Label(bar, text="  \u27a4  ", bg=PANEL_2, fg="#19d3ff", font=("Segoe UI", 14), cursor="hand2")
        send.pack(side="right")
        send.bind("<Button-1>", self.submit)
        self.entry.focus_set()
        self.send = send
        self.apply_look()

        jarvis.EVENT = lambda kind, text="": self.q.put((kind, text))
        threading.Thread(target=self.voice_loop, daemon=True).start()
        self.root.after(33, self.tick)
        threading.Thread(target=self.update_loop, daemon=True).start()
        if minimized:
            self.root.iconify()

    def apply_look(self):
        build_states()
        acc = STATES["listening"][0]
        self.title.config(text=".".join(jarvis.NAME.upper()) + ".")
        self.root.title(jarvis.NAME)
        self.hint.config(text=f"Say \"{jarvis.NAME}\" followed by a command, or type below.")
        self.log.tag_config("who_j", foreground=acc)
        self.entry.config(insertbackground=acc)
        self.send.config(fg=acc)
        for w in self.chips.winfo_children():
            w.destroy()
        for cmd, label in jarvis.SETTINGS["quick_buttons"]:
            b = tk.Label(self.chips, text=label, bg=PANEL_2, fg=mix(acc, "#ffffff", 0.4), font=("Segoe UI", 9),
                         padx=12, pady=4, cursor="hand2")
            b.pack(side="left", padx=(0, 8))
            b.bind("<Button-1>", lambda _e, c=cmd: self.quick(c))
            b.bind("<Enter>", lambda _e, w=b: w.config(bg="#1a2b40"))
            b.bind("<Leave>", lambda _e, w=b: w.config(bg=PANEL_2))

    def update_loop(self):
        import updater
        time.sleep(20)
        while True:
            if jarvis.SETTINGS.get("auto_update", True):
                result = updater.check_and_update()
                if result:
                    version, notes = result
                    self.q.put(("jarvis", f"Updated to version {version}. {notes} Restarting now.".replace("  ", " ")))
                    time.sleep(4)
                    self.q.put(("restart", ""))
                    return
            time.sleep(6 * 3600)

    def restart(self):
        try:
            _lock.close()
        except Exception:
            pass
        subprocess.Popen([sys.executable, os.path.abspath(__file__)] + [a for a in sys.argv[1:] if a != "--minimized"],
                         creationflags=0x08000000)
        os._exit(0)

    def voice_loop(self):
        try:
            jarvis.listen_loop()
        except SystemExit:
            self.q.put(("quit", ""))
        except Exception as e:
            self.q.put(("state", "offline"))
            self.q.put(("jarvis", f"Voice input stopped: {e}. You can still type."))

    def quick(self, text):
        threading.Thread(target=self.run_command, args=(text,), daemon=True).start()

    def submit(self, _event=None):
        text = self.entry.get().strip()
        self.entry.delete(0, "end")
        if text:
            self.quick(text)

    def run_command(self, text):
        jarvis.ASLEEP = False
        try:
            jarvis.respond(text)
        except SystemExit:
            self.q.put(("quit", ""))

    def append(self, who, text):
        self.hint.place_forget()
        self.log.config(state="normal")
        self.log.insert("end", ("YOU" if who == "user" else "JARVIS") + "\n", "who_u" if who == "user" else "who_j")
        self.log.insert("end", f" {text} \n", who)
        self.log.config(state="disabled")
        self.log.see("end")

    def drain(self):
        while not self.q.empty():
            kind, text = self.q.get_nowait()
            if kind == "state":
                self.state = text
            elif kind in ("user", "jarvis"):
                self.append(kind, text)
            elif kind == "restart":
                self.restart()
            elif kind == "quit":
                self.root.destroy()
                sys.exit(0)

    def tick(self):
        self.drain()
        self.t += 0.033
        self.draw()
        self.root.after(33, self.tick)

    def draw(self):
        c, t = self.canvas, self.t
        target, label, speed = STATES.get(self.state, STATES["listening"])
        self.cur = mix(self.cur, target, 0.15)
        color = self.cur
        self.pill.config(text="\u25cf  " + label, fg=color)
        c.delete("all")
        cx, cy = 230, 215

        # soft glow: concentric discs fading into the background
        for i in range(14, 0, -1):
            r = 60 + i * 11
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=mix(BG, color, 0.012 * (15 - i)), outline="")

        # orbiting particles
        for p in self.particles:
            p[0] = (p[0] + p[2] * speed * 0.6) % 360
            a = math.radians(p[0])
            x, y = cx + p[1] * math.cos(a), cy + p[1] * math.sin(a)
            c.create_oval(x - p[3], y - p[3], x + p[3], y + p[3], fill=mix(BG, color, 0.55), outline="")

        # rings
        for r, w, f in ((200, 1, 0.35), (186, 2, 0.6), (150, 1, 0.3), (92, 1, 0.45)):
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=mix(BG, color, f), width=w)

        # rotating arc segments
        for i, (r, w, d) in enumerate(((172, 6, 1), (135, 4, -1), (112, 8, 1))):
            for k in range(3):
                start = (t * 60 * speed * d + k * 120 + i * 40) % 360
                c.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=70, style="arc",
                             outline=color, width=w)

        # tick marks
        for k in range(72):
            a = math.radians(k * 5 - t * 8 * speed)
            r1, r2 = 205, (216 if k % 6 == 0 else 210)
            c.create_line(cx + r1 * math.cos(a), cy + r1 * math.sin(a), cx + r2 * math.cos(a),
                          cy + r2 * math.sin(a), fill=mix(BG, color, 0.8 if k % 6 == 0 else 0.4))

        # core
        beat = 0.08 * math.sin(t * 10) if self.state == "speaking" else 0.025 * math.sin(t * 2)
        core = 62 * (1 + beat)
        c.create_oval(cx - core, cy - core, cx + core, cy + core, outline=color, width=3)
        c.create_oval(cx - core + 9, cy - core + 9, cx + core - 9, cy + core - 9, outline=mix(BG, color, 0.5), width=1)
        inner = core * 0.5
        c.create_oval(cx - inner, cy - inner, cx + inner, cy + inner, fill=color, outline="")
        c.create_oval(cx - inner * 0.45, cy - inner * 0.45, cx + inner * 0.45, cy + inner * 0.45,
                      fill=mix(color, "#ffffff", 0.7), outline="")

        # waveform
        amp = {"speaking": 1.0, "thinking": 0.45, "listening": 0.18, "sleeping": 0.04, "offline": 0.02}.get(self.state, 0.2)
        self.level += (amp - self.level) * 0.12
        by = 470
        n = 41
        for k in range(n):
            x = 30 + k * (400 / (n - 1))
            env = math.sin(math.pi * k / (n - 1))
            if self.state == "thinking":
                v = max(0.0, math.sin(t * 6 - k * 0.45)) * 0.9 + 0.1
            else:
                v = 0.35 + 0.65 * abs(math.sin(t * 7 + k * 0.7) * math.sin(t * 3.1 + k * 0.23))
            h = 3 + 30 * self.level * v * (0.35 + 0.65 * env)
            c.create_line(x, by - h, x, by + h, fill=mix(BG, color, 0.35 + 0.65 * min(1, h / 24)), width=3, capstyle="round")

        # clock
        now = time.localtime()
        c.create_text(cx, 528, text=time.strftime("%H:%M", now), fill=TEXT, font=("Segoe UI Light", 26))
        c.create_text(cx, 552, text=time.strftime("%A, %d %B", now).upper(), fill=MUTED, font=("Segoe UI", 9))

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if sys.stdout is None:
        sys.stdout = sys.stderr = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "jarvis.log"), "a", buffering=1)
    jarvis.DEBUG = "--debug" in sys.argv
    import socket
    _lock = socket.socket()
    try:
        _lock.bind(("127.0.0.1", 48653))
    except OSError:
        sys.exit(0)  # Jarvis is already running
    HUD(minimized="--minimized" in sys.argv).run()
