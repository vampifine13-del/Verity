"""Всё, что Verity умеет делать с ноутбуком."""
import base64, ctypes, difflib, io, json, os, subprocess, sys, threading, time, uuid, webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus
from core import DATA, memory, reminders
from audio import music, NOWIN

WIN = sys.platform == "win32"


def confirm(text):
    """Окно Да/Нет для опасных действий. Решает только пользователь."""
    if not WIN:
        return False
    # YESNO | ICONWARNING | DEFBUTTON2 | TOPMOST
    return ctypes.windll.user32.MessageBoxW(0, text, "Verity: подтверждение", 0x4 | 0x30 | 0x100 | 0x40000) == 6


# ---------- приложения ----------
_apps = None


def installed_apps():
    """Имя -> как запустить (меню Пуск, Store и ярлыки рабочего стола)."""
    global _apps
    if _apps is not None:
        return _apps
    found = {}
    if WIN:
        ps = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                                 encoding="utf-8", timeout=30, creationflags=NOWIN).stdout
            data = json.loads(out)
            for a in data if isinstance(data, list) else [data]:
                found[a["Name"]] = "shell:AppsFolder\\" + a["AppID"]
        except Exception as e:
            print("StartApps:", e)
        for desk in (Path.home() / "Desktop", Path.home() / "OneDrive/Desktop", Path("C:/Users/Public/Desktop")):
            if desk.is_dir():
                for f in desk.iterdir():
                    if f.suffix.lower() in (".lnk", ".url", ".exe"):
                        found.setdefault(f.stem, str(f))
    _apps = found
    return found


def _launch(target):
    if target.startswith("shell:"):
        subprocess.Popen(["explorer.exe", target])
    elif "://" in target:
        os.startfile(target)
    else:
        os.startfile(target, cwd=str(Path(target).parent))


def open_app(name):
    key = name.strip().lower()
    saved = memory.d["apps"].get(key)
    if saved:
        _launch(saved)
        return f"Запустил по памяти: {saved}"
    apps = installed_apps()
    low = {n.lower(): n for n in apps}
    low.update({n.lower().replace("ё", "е"): n for n in apps})
    hits = [low[key]] if key in low else [n for l, n in low.items() if key in l]
    if not hits:
        hits = [low[l] for l in difflib.get_close_matches(key, low, 3, 0.6)]
    if len(hits) == 1 or (hits and hits[0].lower() == key):
        _launch(apps[hits[0]])
        memory.d["apps"][key] = apps[hits[0]]
        memory.save()
        return f"Запустил {hits[0]}"
    if hits:
        return "Нашлось несколько, уточни у пользователя и вызови снова с точным именем: " + ", ".join(hits[:8])
    return "Не найдено. Попробуй find_program или другое название (например, английское)."


def find_program(name):
    """Ищет exe/ярлыки на дисках (для лаунчеров вне меню Пуск)."""
    key, out, deadline = name.lower(), [], time.time() + 25
    skip = {"windows", "$recycle.bin", "system volume information", "node_modules", ".git"}
    roots = [Path.home(), Path("D:/"), Path("C:/Program Files"), Path("C:/Program Files (x86)")]
    for root in roots:
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.lower() not in skip]
            for f in files:
                if key in f.lower() and f.lower().endswith((".exe", ".lnk")):
                    out.append(os.path.join(folder, f))
            if len(out) >= 10 or time.time() > deadline:
                return out or "Не успел найти"
    return out or "Ничего не нашёл"


def remember_app(alias, path):
    if not path.lower().startswith(("steam://", "roblox://", "minecraft://")):
        if not Path(path).is_file() or Path(path).suffix.lower() not in (".exe", ".lnk", ".url"):
            return "Можно запомнить только существующий exe или ярлык"
        if not confirm(f"Запомнить и запускать по словам «{alias}» этот файл?\n\n{path}"):
            return "Пользователь не разрешил"
    memory.d["apps"][alias.strip().lower()] = path
    memory.save()
    return "Запомнил"


def close_app(process_name):
    if not confirm(f"Закрыть {process_name}? Несохранённое пропадёт."):
        return "Пользователь отменил"
    if not process_name.lower().endswith(".exe"):
        process_name += ".exe"
    r = subprocess.run(["taskkill", "/IM", process_name, "/F"], capture_output=True, creationflags=NOWIN)
    return "Закрыл" if r.returncode == 0 else "Такой процесс не найден"


# ---------- интернет и YouTube ----------
def open_website(url):
    if "://" not in url:
        url = "https://" + url
    if not url.lower().startswith(("http://", "https://")):
        return "Открываю только http/https"
    webbrowser.open(url)
    return "Открыл"


def _ydl(**extra):
    import yt_dlp
    return yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 15, "retries": 2, **extra})


def _find_video(query, latest_from_channel=False):
    with _ydl(extract_flat=True) as y:
        first = y.extract_info(f"ytsearch1:{query}", download=False)["entries"][0]
        if latest_from_channel and first.get("channel_url"):
            with _ydl(extract_flat=True, noplaylist=False, playlistend=1) as c:
                first = c.extract_info(first["channel_url"] + "/videos", download=False)["entries"][0]
    return first


def play_in_background(query, latest_from_channel=False):
    fmt = "bestaudio[protocol^=http]/bestaudio/best"
    url = None
    try:
        if latest_from_channel:
            v = _find_video(query, True)
            url = v.get("url") or v.get("webpage_url")
        with _ydl(format=fmt) as y:  # поиск и ссылка на звук за один заход
            info = y.extract_info(url or f"ytsearch1:{query}", download=False)
        if "entries" in info:
            info = info["entries"][0]
        url = info.get("webpage_url") or url
        music.play(info["url"], info.get("http_headers"), info.get("title"))
    except Exception as e:
        # прямой поток не открылся: скачиваем во временный файл и играем его
        print("stream:", e)
        for old in DATA.glob("track.*"):
            try:
                old.unlink()
            except OSError:
                pass
        with _ydl(format=fmt, outtmpl=str(DATA / "track.%(ext)s"), overwrites=True,
                  max_filesize=200 * 1024 * 1024) as y:
            info = y.extract_info(url or f"ytsearch1:{query}", download=True)
        if "entries" in info:
            info = info["entries"][0]
        files = [f for f in DATA.glob("track.*") if f.suffix != ".part"]
        if not files:
            raise RuntimeError("не удалось скачать звук (возможно, видео слишком длинное)")
        music.play(str(files[0]), title=info.get("title"))
    return f"Играет в фоне: {info.get('title')}"


def open_youtube(query, latest_from_channel=False):
    v = _find_video(query, latest_from_channel)
    music.stop()
    webbrowser.open(v.get("url") or "https://youtube.com/results?search_query=" + quote_plus(query))
    return f"Открыл на экране: {v.get('title')}"


def music_control(action, volume=None):
    if action == "stop":
        music.stop()
    elif action in ("pause", "resume"):
        music.paused = action == "pause"
    elif action == "volume" and volume is not None:
        music.volume = max(0, min(100, volume)) / 100
    return "Готово"


def open_roblox(place_id=None):
    if place_id and not str(place_id).isdigit():
        return "place_id должен быть числом"
    os.startfile(f"roblox://placeId={place_id}" if place_id else "roblox://")
    return "Запускаю Roblox"


# ---------- напоминания и память ----------
def add_reminder(text, when=None, in_minutes=None):
    if in_minutes is not None:
        t = datetime.now() + timedelta(minutes=float(in_minutes))
    else:
        t = datetime.strptime(when, "%Y-%m-%d %H:%M")
        if t < datetime.now() - timedelta(minutes=1):
            return "Это время уже прошло, уточни у пользователя"
    reminders.d.append({"id": uuid.uuid4().hex[:6], "text": text, "at": t.isoformat(timespec="seconds")})
    reminders.save()
    return f"Напомню {t:%d.%m в %H:%M}"


def list_reminders():
    return reminders.d or "Напоминаний нет"


def delete_reminder(id):
    reminders.d[:] = [r for r in reminders.d if r["id"] != id]
    reminders.save()
    return "Удалил"


def remember(fact):
    memory.d["facts"] = (memory.d["facts"] + [fact])[-200:]
    memory.save()
    return "Запомнил"


def forget(text):
    memory.d["facts"] = [f for f in memory.d["facts"] if text.lower() not in f.lower()]
    memory.save()
    return "Забыл"


# ---------- экран, мышь, клавиатура ----------
def _gui():
    import pyautogui
    pyautogui.FAILSAFE = True  # мышь в левый верхний угол = аварийный стоп
    return pyautogui


def look_at_screen():
    from PIL import ImageGrab
    img = ImageGrab.grab()
    img.thumbnail((1280, 1280))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=65)
    return {"_image": base64.b64encode(buf.getvalue()).decode(),
            "note": "Скриншот приложен. Координаты для click: от 0 до 1000."}


def click(x, y, double=False):
    g = _gui()
    w, h = g.size()
    px, py = int(x / 1000 * w), int(y / 1000 * h)
    back = step_aside(px, py)
    try:
        g.click(px, py, clicks=2 if double else 1, interval=0.1)
    finally:
        back()
    return "Кликнул"


def _terminal_active():
    if not WIN:
        return False
    u = ctypes.windll.user32
    hwnd = u.GetForegroundWindow()
    cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, cls, 256)
    u.GetWindowTextW(hwnd, title, 256)
    text = f"{cls.value} {title.value}".lower()
    marks = ("consolewindowclass", "cascadia", "powershell", "командная строка", "command prompt", "терминал")
    return any(m in text for m in marks) or title.value.strip().lower() in ("выполнить", "run")


def _own_window():
    """Активно ли сейчас окно самой Verity (тогда печатать нельзя: текст уйдёт ей)."""
    if not WIN:
        return False
    u = ctypes.windll.user32
    pid = ctypes.c_ulong()
    u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value == os.getpid()


def type_text(text, press_enter=False):
    if _own_window():
        return "Не напечатано: активна сама Verity. Сначала кликни по нужному полю."
    if _terminal_active() and not confirm(f"Напечатать это в командном окне?\n\n{text}"):
        return "Пользователь отменил"
    import pyperclip
    g = _gui()
    old = pyperclip.paste()
    pyperclip.copy(text)  # так работает и русский текст
    g.hotkey("ctrl", "v")
    time.sleep(0.3)
    pyperclip.copy(old)
    if press_enter:
        g.press("enter")
    return "Напечатал"


def press_keys(keys):
    parts = [k.strip().lower() for k in keys.split("+")]
    risky = "delete" in parts or "win" in parts and "r" in parts or parts == ["alt", "f4"]
    if risky and not confirm(f"Нажать {keys}?"):
        return "Пользователь отменил"
    if "enter" in parts and _terminal_active() and not confirm("Нажать Enter в командном окне?"):
        return "Пользователь отменил"
    _gui().hotkey(*parts)
    return "Нажал"


def wait(seconds):
    time.sleep(min(float(seconds), 30))
    return "Подождал"


def power(action):
    cmds = {"sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            "shutdown": ["shutdown", "/s", "/t", "30"],
            "restart": ["shutdown", "/r", "/t", "30"],
            "cancel": ["shutdown", "/a"]}
    if action not in cmds:
        return "Неизвестное действие"
    if action != "cancel" and not confirm(f"Выполнить: {action}?"):
        return "Пользователь отменил"
    subprocess.Popen(cmds[action], creationflags=NOWIN)
    return "Выполняю"


# ---------- шахматы (окно подключает verity.py) ----------
chess_ui = lambda action: "Шахматы недоступны"
chess_is_open = lambda: False


def start_chess():
    return chess_ui("start")


def chess_hint():
    return chess_ui("hint")


def knows_app(name):
    return name in memory.d["apps"] or name in {n.lower().replace("ё", "е") for n in installed_apps()}


# ---------- открыть и написать ----------
def _window_title():
    if not WIN:
        return ""
    u = ctypes.windll.user32
    buf = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(u.GetForegroundWindow(), buf, 256)
    return buf.value


def ask_chatgpt(text):
    webbrowser.open("https://chatgpt.com/?q=" + quote_plus(text))
    for _ in range(40):  # ждём, пока откроется вкладка
        time.sleep(0.5)
        if "chatgpt" in _window_title().lower():
            break
    else:
        return "Открыл ChatGPT, но его окно не активно. Посмотри на экран: если запрос не отправлен, кликни по полю и нажми enter."
    time.sleep(4)
    _gui().press("enter")  # если сайт уже отправил сам, Enter в пустом поле ничего не делает
    return "Открыл ChatGPT и нажал Enter. Проверь на экране, что запрос отправился."


# ---------- управление окнами ----------
def scroll(direction, times=3):
    _gui().scroll((-300 if direction == "down" else 300) * max(1, min(int(times), 10)))
    return "Прокрутил"


def focus_window(title):
    import pygetwindow
    for w in pygetwindow.getAllWindows():
        if title.lower() in w.title.lower():
            if w.isMinimized:
                w.restore()
            _gui().press("alt")  # без этого Windows может не отдать фокус
            w.activate()
            return f"Переключился на «{w.title}»"
    titles = [t for t in pygetwindow.getAllTitles() if t.strip()]
    return "Такого окна нет. Открыты: " + "; ".join(titles[:15])


def confirm_action(description):
    if confirm(f"Verity хочет сделать:\n\n{description}\n\nРазрешить?"):
        return "Пользователь разрешил"
    return "Пользователь НЕ разрешил. Не делай этого."


def open_and_type(target, text, press_enter=False):
    if "." in target and " " not in target:
        opened = open_website(target)
    else:
        opened = open_app(target)
        if not opened.startswith("Запустил"):
            return opened
    time.sleep(7)
    if _own_window():
        return f"{opened}, но новое окно не стало активным. Кликни по нужному полю и вызови type_text."
    typed = type_text(text, press_enter)
    return (f"{opened}. {typed}. Активное окно: «{_window_title()}». Проверь look_at_screen, что текст в нужном поле; "
            "если нет, кликни по полю и вызови type_text.")


# ---------- описания для Gemini ----------
def _d(fn, desc, req=(), **props):
    d = {"name": fn.__name__, "description": desc}
    if props:
        d["parameters"] = {"type": "OBJECT", "required": list(req),
                           "properties": {k: {"type": v} for k, v in props.items()}}
    FUNCS[fn.__name__] = fn
    return d


FUNCS = {}
S, N, I, B = "STRING", "NUMBER", "INTEGER", "BOOLEAN"
DECLARATIONS = [
    _d(open_app, "Запустить приложение или игру по названию", ["name"], name=S),
    _d(find_program, "Найти exe/ярлык на дисках, если open_app не нашёл", ["name"], name=S),
    _d(remember_app, "Запомнить, где лежит программа (alias - как её называет пользователь)", ["alias", "path"], alias=S, path=S),
    _d(close_app, "Закрыть процесс", ["process_name"], process_name=S),
    _d(start_chess, "Открыть доску и играть с пользователем в шахматы"),
    _d(chess_hint, "Подсказать пользователю лучший ход в открытой шахматной партии"),
    _d(ask_chatgpt, "Открыть ChatGPT, отправить ему запрос и нажать Enter. Картинки/фото тоже: text='Сгенерируй фото: ...'", ["text"], text=S),
    _d(scroll, "Прокрутить колёсиком: direction = up|down", ["direction"], direction=S, times=I),
    _d(focus_window, "Переключиться на открытое окно по части названия", ["title"], title=S),
    _d(confirm_action, "Спросить у пользователя разрешение перед отправкой сообщения человеку, покупкой или удалением", ["description"], description=S),
    _d(open_and_type, "Открыть сайт или приложение и напечатать там текст. target - адрес сайта или название программы", ["target", "text"], target=S, text=S, press_enter=B),
    _d(open_website, "Открыть сайт на экране", ["url"], url=S),
    _d(play_in_background, "Музыка или видео с YouTube в фоне (только звук, без окон). latest_from_channel=true - последнее видео канала", ["query"], query=S, latest_from_channel=B),
    _d(open_youtube, "Открыть видео YouTube на экране (когда просят открыть/показать)", ["query"], query=S, latest_from_channel=B),
    _d(music_control, "Управление фоновой музыкой: action = stop|pause|resume|volume (0-100)", ["action"], action=S, volume=I),
    _d(open_roblox, "Запустить Roblox, можно сразу игру по place_id", place_id=S),
    _d(add_reminder, "Напоминание: when='YYYY-MM-DD HH:MM' или in_minutes", ["text"], text=S, when=S, in_minutes=N),
    _d(list_reminders, "Список напоминаний"),
    _d(delete_reminder, "Удалить напоминание по id", ["id"], id=S),
    _d(remember, "Запомнить факт или вкус пользователя", ["fact"], fact=S),
    _d(forget, "Забыть факты, содержащие текст", ["text"], text=S),
    _d(look_at_screen, "Посмотреть на экран"),
    _d(click, "Клик по точке экрана (координаты 0-1000)", ["x", "y"], x=N, y=N, double=B),
    _d(type_text, "Напечатать текст в активном окне", ["text"], text=S, press_enter=B),
    _d(press_keys, "Нажать клавиши, например 'enter' или 'ctrl+t'", ["keys"], keys=S),
    _d(wait, "Подождать, пока загрузится программа", ["seconds"], seconds=N),
    _d(power, "Питание: sleep|shutdown|restart|cancel", ["action"], action=S),
]


# после этих действий модель сразу получает снимок экрана (и сколько секунд перед ним ждать)
SEE_AFTER = {"click": 0.7, "type_text": 0.7, "press_keys": 0.7, "scroll": 0.4, "focus_window": 0.5,
             "open_app": 2.5, "open_website": 2.5, "open_and_type": 1, "ask_chatgpt": 2, "open_roblox": 3}
stop = threading.Event()  # пользователь просит остановиться
step_aside = lambda x, y: lambda: None  # отодвинуть окно Verity, если клик попадает в него; возвращает "вернуть"


current = ""  # что Verity делает прямо сейчас (показывается на панели)
STEPS = {"open_app": "запускаю программу", "find_program": "ищу программу", "play_in_background": "ищу песню",
         "open_youtube": "ищу видео", "open_website": "открываю сайт", "ask_chatgpt": "пишу в ChatGPT",
         "open_and_type": "открываю и печатаю", "look_at_screen": "смотрю на экран", "click": "кликаю",
         "type_text": "печатаю", "press_keys": "нажимаю клавиши", "wait": "жду загрузку"}


def run(name, args):
    fn = FUNCS.get(name)
    if not fn:
        return f"Нет такой функции: {name}"
    if stop.is_set():
        return "Остановлено пользователем"
    global current
    current = STEPS.get(name, "")
    try:
        result = fn(**(args or {}))
    except Exception as e:
        if type(e).__name__ == "FailSafeException":
            stop.set()
        result = f"Ошибка: {type(e).__name__}: {e}"
    if name != "look_at_screen":  # в журнал, чтобы было видно, что он делал на самом деле
        print(f"{datetime.now():%H:%M:%S} {name}({args}) -> {str(result)[:400]}", flush=True)
    if name in SEE_AFTER and not stop.is_set():
        try:
            time.sleep(SEE_AFTER[name])
            result = {**look_at_screen(), "done": result}
        except Exception as e:
            print("screen:", e, flush=True)
    return result
