"""Проверка сборки на настоящей Windows: всё импортируется, окно открывается."""
import os, subprocess, sys
from pathlib import Path

app_dir = Path(sys.argv[1]).resolve() / "app"
sys.path.insert(0, str(app_dir))
os.environ["PATH"] = str(app_dir.parent / "lib" / "bin") + os.pathsep + os.environ["PATH"]

import importlib
for m in "tkinter numpy PIL.ImageTk sounddevice imageio_ffmpeg yt_dlp edge_tts speech_recognition pyautogui pyperclip".split():
    print("import", m, flush=True)
    importlib.import_module(m)
import imageio_ffmpeg, speech_recognition
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-version"], check=True, capture_output=True)
subprocess.run(["deno", "--version"], check=True)
speech_recognition.AudioData(b"\0\0" * 16000, 16000, 2).get_flac_data()

import tools, verity
assert tools.installed_apps(), "список приложений пуст"
assert "Напомню" in tools.add_reminder("проверка", in_minutes=60)
app = verity.App()
app.root.update()
assert verity.IMAGE.exists() and app.photo
app.root.destroy()
print("OK")
