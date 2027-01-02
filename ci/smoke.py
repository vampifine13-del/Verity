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
for _ in range(2):  # свернуть и развернуть: правый край не должен ехать
    app.start, app.moved = (0, 0, 0, 0), False
    app.release(None)
    app.root.update()
    assert abs(app.root.winfo_x() + app.root.winfo_width() - app.right) <= 2, "смайлик уехал"
app.set_key()
app.root.update()
app.root.clipboard_clear()
app.root.clipboard_append("test-key-123")
app.paste_key()
assert app.key_entry.get() == "test-key-123", "кнопка вставки"
app.key_entry.delete(0, "end")
event = type("E", (), {"keycode": 86, "widget": app.key_entry})()
assert verity.ctrl_keys(event) == "break"
app.root.update()
assert app.key_entry.get() == "test-key-123", "Ctrl+V"
app.key_window.destroy()
import time, threading

def on_screen():
    app.root.update()
    return app.root.winfo_viewable() and 0 <= app.root.winfo_x() < app.root.winfo_screenwidth() and app.root.winfo_y() >= 0

# клик мимо окна не двигает его, клик по нему отодвигает и потом возвращает
aside = verity.make_step_aside(app)
app.place()
aside(5, 900)()
assert on_screen()
done = []
def click_on_verity():
    back = aside(app.box[0] + 5, app.box[1] + 5)
    done.append("away")
    time.sleep(0.5)
    back()
    done.append("back")
worker = threading.Thread(target=click_on_verity)
worker.start()
seen_away = False
while worker.is_alive():
    app.root.update()
    seen_away = seen_away or app.root.winfo_x() < -1000
    time.sleep(0.02)
time.sleep(0.2)
app.root.update()
assert seen_away and on_screen(), "окно не отъехало или не вернулось"

# после обычной просьбы смайлик остаётся на экране
import brain as _brain
verity.APP = app
verity.brain.ask = lambda text: "Сделал."
verity.audio.say = lambda text: None
verity.handle("открой блокнот")
for _ in range(20):
    app.root.update()
    time.sleep(0.1)
assert on_screen() and app.text.cget("text") == "Сделал.", "смайлик пропал после просьбы"
app.keep_on_top()
assert on_screen()
print("смайлик не пропадает")

# цикл управления с поддельным Gemini: действие -> снимок экрана -> ответ
import json, brain, tools, requests
import audio as audio_module
from core import config
config.d["api_key"] = "x"
sent = []
replies = [{"functionCall": {"name": "scroll", "args": {"direction": "down"}}}, {"text": "Готово."}]
class Reply:
    ok, status_code, text = True, 200, ""
    def __init__(self, part): self.part = part
    def json(self): return {"candidates": [{"content": {"role": "model", "parts": [self.part]}}]}
def fake_post(url, json=None, **kw):
    sent.append(repr(json["contents"]))
    return Reply(replies.pop(0))
brain.HTTP.post = fake_post
assert brain.Brain().ask("прокрути вниз") == "Готово."
assert "inlineData" in sent[1] and "Прокрутил" in sent[1], "нет снимка экрана после действия"
print("управление и снимок экрана работают")
verity.toggle_mic()
app.poll()
app.root.update()
assert verity.mic_on.is_set() and app.mic_label.winfo_ismapped(), "микрофон не включился"
assert verity.command_from("открой блокнот") == "открой блокнот"
verity.toggle_mic()
app.poll()
app.root.update()
assert not verity.mic_on.is_set() and not app.mic_label.winfo_ismapped()
assert verity.command_from("открой блокнот") is None

# простая команда должна стоить один запрос
sent.clear()
replies.append({"functionCall": {"name": "add_reminder", "args": {"text": "чай", "in_minutes": 60}}})
assert brain.Brain().ask("напомни про чай через час").startswith("Напомню") and len(sent) == 1
print("микрофон и быстрые команды работают")
# конец фразы находится и в тишине, и при постоянном шуме
for noise in (30, 900):
    d = audio_module.Detector()
    levels = [noise] * 10 + [noise * 2 + 3000] * 15 + [noise] * 30
    seen = []
    def blocks():
        for i, level in enumerate(levels):
            seen.append(i)
            yield b"x", level
    assert d.phrase(blocks()), noise
    assert seen[-1] < 35, ("фраза не закончилась вовремя", noise, seen[-1])

verity.toggle_mic()
verity.show_level(2000, 500, True)
for _ in range(3):
    app.poll()
assert "Слышу тебя" in app.mic_label.cget("text")
verity.toggle_mic()
app.poll()

# долгий запрос: виден счётчик секунд
app.started("открой блокнот")
app.working -= 12
app.poll()
assert "Думаю… 12 с" in app.text.cget("text") and "Esc" in app.text.cget("text")
app.answered("Готово.")

# Gemini молчит: не висим, а говорим об этом
def silent(*a, **kw):
    raise requests.Timeout()
brain.HTTP.post = silent
assert "не отвечает" in brain.Brain().ask("привет")
print("статус микрофона и защита от зависаний работают")
# шахматы: доска открывается, Verity отвечает на ход и подсказывает
import local, chess
tools.chess_ui, tools.chess_is_open = verity.make_chess_ui(app)

def in_background(fn):
    out = []
    worker = threading.Thread(target=lambda: out.append(fn()))
    worker.start()
    while worker.is_alive():
        app.poll()
        app.root.update()
        time.sleep(0.02)
    return out[0]

def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.poll()
        app.root.update()
        time.sleep(0.02)

said = []
verity.audio.say = said.append
assert "Играем" in in_background(lambda: local.handle("Верити, давай в шахматы!"))
assert tools.chess_is_open()
game_window = [w for w in app.root.winfo_children() if w.winfo_class() == "Toplevel"]
assert game_window, "нет окна шахмат"
import chess_game, gc
game = [o for o in gc.get_objects() if isinstance(o, chess_game.ChessWindow)][0]
began = time.time()
game.tap(chess.E2)
game.tap(chess.E4)
while len(game.board.move_stack) < 2 and time.time() - began < 10:
    pump(0.05)
assert len(game.board.move_stack) == 2, "Verity не сделал ход"
print(f"ответный ход за {time.time() - began:.2f} с:", game.status.cget("text"))
assert in_background(lambda: local.handle("подскажи")) == "Смотрю."
pump(2)
assert game.hint_move in game.board.legal_moves and "Ходи так" in said[-1]
print(said[-1])
game.w.geometry("+0+0")
pump(1)
from PIL import ImageGrab
x, y = game.w.winfo_rootx(), game.w.winfo_rooty()
ImageGrab.grab((x, y, x + game.w.winfo_width(), y + game.w.winfo_height())).save("chess.png")
game.close()
app.root.update()
assert not tools.chess_is_open()

# простые команды без Gemini
assert local.handle("сделай потише") in local.DONE
assert local.handle("открой то чего нет на компьютере") is None
assert local.handle("напиши в чате привет") is None
print("шахматы и быстрые команды работают")
# голос: настоящая озвучка через интернет (сервер Microsoft иногда отказывает - это не ошибка сборки)
from core import DATA
for style in audio_module.STYLES:
    config.d["style"] = style
    try:
        began = time.time()
        audio_module.synthesize("Привет, друг!", DATA / "voice.mp3")
        assert (DATA / "voice.mp3").stat().st_size > 1000
        print(f"голос {style}: ок за {time.time() - began:.1f} с")
    except Exception as e:
        print(f"голос {style}: не проверен ({type(e).__name__}: {e})")

# простая болтовня - почти без размышлений, сложная задача - с ними
levels = []
def record_post(url, json=None, **kw):
    levels.append(json["generationConfig"]["thinkingConfig"]["thinkingLevel"])
    return Reply({"text": "Ок."})
brain.HTTP.post = record_post
brain.Brain().ask("как дела")
brain.Brain().ask("реши задачу по математике")
assert levels == ["minimal", "medium"], levels
print("уровни размышлений верные")
app.root.destroy()
assert verity.key_down(verity.HOTKEY) is False

import audio, wave
from core import DATA
try:
    audio.music.play(str(DATA / "net.mp3"), wait=5)
    raise SystemExit("нет файла, а звук якобы пошёл")
except RuntimeError as e:
    print("ошибка звука видна:", str(e)[:150])
wav = DATA / "beep.wav"
with wave.open(str(wav), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)
try:
    audio.music.play(str(wav), wait=10)
    print("звук играет")
except RuntimeError as e:
    assert "Устройство вывода" in str(e), e  # на сервере может не быть колонок
    print("на сервере нет колонок:", e)
audio.music.stop()
print("OK")
