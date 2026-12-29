JARVIS - a voice assistant for Windows
======================================

INSTALL
1. Unzip this folder anywhere.
2. Double-click  Install-Jarvis.bat
   It installs Python and Ollama if you don't have them (needs internet and
   about 2 GB for the AI model), creates a Jarvis shortcut on your desktop,
   and starts Jarvis.
3. If Windows asks, allow microphone access.

USE
Start Jarvis from the desktop shortcut (or press Ctrl+Alt+J).
Say "Jarvis" followed by a command:
  - "Jarvis, what's the time in Tokyo"
  - "Jarvis, open Spotify" (any installed app)
  - "Jarvis, search for best pizza near me"
  - "Jarvis, play some jazz"          (opens a YouTube search)
  - "Jarvis, what's the weather in London"
  - "Jarvis, remind me to stretch in 10 minutes"
  - "Jarvis, go to sleep"              (ignores everything until you say "Jarvis")
  - "Hello Jarvis"                     (greeting)
  - "Jarvis, goodbye"                  (quits)
Anything else is answered by the local AI. You can also type into the window.

CUSTOMISE
Click the gear icon in the Jarvis window. You can change:
  - what Jarvis calls you, his name / wake word, and his personality
  - the voice, speed and pitch (with a Test button)
  - the colour theme or your own accent colour
  - your own app/website shortcuts (e.g. "school = https://classroom.google.com")
  - the quick buttons, and which AI model is used
Changes apply straight away and are saved in  %USERPROFILE%\Jarvis\settings.json
(delete that file to go back to defaults).

MUSIC PLAYLISTS
Say "Jarvis, play my <name> playlist" to start a playlist from your Apple Music library.
For Spotify, add playlists to settings.json, e.g. "playlists": {"gym": "https://open.spotify.com/playlist/..."}
then say "play my gym playlist". Also: "play <song> on spotify / apple music".

AUTO-UPDATE
Jarvis checks for new versions each time it starts (and every 6 hours) and installs them
automatically, then restarts. Turn it off with the gear icon > Automatically install updates.
Updates are digitally signed by the author and verified before installing, so nothing\r\nelse can push code to your PC. Your settings are never touched by updates.

NOTES
- Speech recognition uses Google's free web service, so audio is sent to
  Google and you need internet. The AI itself runs locally via Ollama.
- The voice uses Microsoft's online neural voice; offline it falls back to the
  built-in Windows voice.
- Settings (environment variables): JARVIS_VOICE (e.g. en-GB-ThomasNeural),
  OLLAMA_MODEL (default llama3.2), JARVIS_BACKEND=openai with OPENAI_API_KEY
  to use OpenAI instead of Ollama.
- If something misbehaves, look at  %USERPROFILE%\Jarvis\jarvis.log
- To start with Windows: put a copy of the Jarvis desktop shortcut in
  the folder opened by pressing Win+R and typing  shell:startup
- To uninstall: Start menu > search "Uninstall Jarvis" (or double-click\r\n  Uninstall-Jarvis.bat). It removes Jarvis, its shortcuts and startup entry,\r\n  and optionally the AI model and Ollama.

MANUAL INSTALL (if the installer fails)
  Install Python 3.12+ and Ollama, then:
    ollama pull llama3.2
    pip install -r requirements.txt
    python jarvis_ui.py

