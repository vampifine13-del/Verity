"""Настройки и память Verity (всё лежит в папке data рядом с программой)."""
import json, os, threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
DATA.mkdir(exist_ok=True)
_lock = threading.RLock()


class Store:
    def __init__(self, name, default):
        self.path = DATA / name
        try:
            self.d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.d = default
        if isinstance(default, dict):
            for k, v in default.items():
                self.d.setdefault(k, v)

    def save(self):
        with _lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.d, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)


config = Store("config.json", {
    "api_key": "",
    "models": ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
    "voice": "ru-RU-DmitryNeural",
    "wake": False,
    "style": "Бодрый",
    "speak": True,
    "anchor": None,
})
if config.d["models"][0] == "gemini-3.5-flash-lite" and len(config.d["models"]) == 3:  # старый порядок
    config.d["models"] = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
if config.d["voice"] == "ru-RU-SvetlanaNeural":  # настройка из первой версии
    config.d["voice"] = "ru-RU-DmitryNeural"
memory = Store("memory.json", {"facts": [], "apps": {}, "history": []})
reminders = Store("reminders.json", [])
