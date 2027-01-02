"""Verity: смайлик в правом верхнем углу, панель слева. Запуск: Verity.exe"""
import ctypes, os, queue, shutil, sys, threading, time, tkinter as tk
from datetime import datetime
from tkinter import filedialog
from pathlib import Path

# модули программы и deno (нужен yt-dlp)
_here = Path(__file__).resolve().parent
sys.path.insert(0, str(_here))
os.environ["PATH"] = str(_here.parent / "lib" / "bin") + os.pathsep + os.environ.get("PATH", "")

from PIL import Image, ImageTk
import audio
import chess_game
import local
import tools
from brain import Brain
from core import BASE, config, reminders

YELLOW, LIGHT, INK, KEY = "#ffd71a", "#fff0a6", "#141414", "#010203"
SIZE = 190  # размер смайлика в пикселях
HOTKEY = 0x52  # клавиша R (в русской раскладке на ней «К»)
IMAGE = BASE / "verity.png"
brain, events, quit_flag, mic_on = Brain(), queue.Queue(), threading.Event(), threading.Event()
APP = None
busy = threading.Semaphore(1)  # занят, пока выполняет прошлую просьбу


def ctrl_keys(e):
    """Tk узнаёт Ctrl+V только в английской раскладке, поэтому смотрим на код клавиши."""
    action = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>"}.get(e.keycode)
    if action:
        e.widget.event_generate(action)
        return "break"
    if e.keycode == 65:
        e.widget.select_range(0, "end")
        return "break"


class App:
    def __init__(self):
        self.root = r = tk.Tk()
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=KEY)
        if sys.platform == "win32":
            r.attributes("-transparentcolor", KEY)
        # запоминаем правый край: смайлик не прыгает, когда панель сворачивается
        self.right, self.y = config.d["anchor"] or (r.winfo_screenwidth() - 20, 20)
        r.bind_class("Entry", "<Control-KeyPress>", ctrl_keys)  # Ctrl+V и в русской раскладке
        self.right = max(SIZE + 20, min(self.right, r.winfo_screenwidth()))
        self.y = max(0, min(self.y, r.winfo_screenheight() - SIZE - 10))

        self.face = tk.Canvas(r, width=SIZE, height=SIZE, bg=KEY, highlightthickness=0)
        self.face.pack(side="right", anchor="n")
        self.draw_face()
        self.panel = tk.Frame(r, bg=YELLOW, padx=10, pady=10)
        self.text = tk.Label(self.panel, text="Привет, друг! Я Verity. Подержи R, и я тебя выслушаю.", bg=YELLOW, fg=INK,
                             wraplength=300, justify="left", font=("Segoe UI", 12, "bold"), anchor="w")
        self.text.pack(fill="x")
        self.entry = tk.Entry(self.panel, bg=LIGHT, fg=INK, insertbackground=INK, relief="flat",
                              font=("Segoe UI", 12), width=32)
        self.entry.pack(fill="x", pady=(8, 0), ipady=4)
        self.entry.bind("<Return>", self.send)
        self.working = None  # с какого момента думает
        self.mic_label = tk.Label(self.panel, text="● Микрофон включён", bg=INK, fg=YELLOW,
                                  font=("Segoe UI", 10, "bold"), pady=3)
        self.panel.pack(side="right", anchor="n", padx=(0, 6), pady=(SIZE // 7, 0))

        self.face.bind("<ButtonPress-1>", self.press)
        self.face.bind("<B1-Motion>", self.drag)
        self.face.bind("<ButtonRelease-1>", self.release)
        for widget in (self.face, self.panel, self.text, self.entry):
            widget.bind("<Button-3>", lambda e: self.menu())
        self.place()
        r.after(100, self.poll)
        r.after(1000, self.keep_on_top)

    def place(self):
        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        self.box = (self.right - w, self.y, w, h)  # где мы на экране (читают другие потоки)
        self.root.geometry(f"+{self.right - w}+{self.y}")

    def draw_face(self):
        c = self.face
        c.delete("all")
        if IMAGE.exists():
            img = Image.open(IMAGE).convert("RGBA")
            img.thumbnail((SIZE - 8, SIZE - 8))
            # полупрозрачные края делаем чёткими, чтобы не было каймы
            img.putalpha(img.getchannel("A").point(lambda a: 255 if a > 128 else 0))
            self.photo = ImageTk.PhotoImage(img)
            c.create_image(SIZE // 2, SIZE // 2, image=self.photo)
        else:  # временный значок, пока нет своей картинки
            c.create_oval(10, 10, SIZE - 10, SIZE - 10, fill=YELLOW, outline="")
            c.create_text(SIZE // 2, SIZE // 2, text="V", fill=INK, font=("Segoe UI", SIZE // 3, "bold"))

    def press(self, e):
        self.start = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())
        self.moved = False

    def drag(self, e):
        dx, dy = e.x_root - self.start[0], e.y_root - self.start[1]
        if abs(dx) + abs(dy) > 4:
            self.moved = True
            x, self.y = self.start[2] + dx, self.start[3] + dy
            self.right = x + self.root.winfo_width()
            self.root.geometry(f"+{x}+{self.y}")
            self.box = (x, self.y, self.root.winfo_width(), self.root.winfo_height())

    def release(self, e):
        if self.moved:
            config.d["anchor"] = [self.right, self.y]
            config.save()
            return
        if self.panel.winfo_ismapped():  # обычный клик сворачивает панель
            self.panel.pack_forget()
        else:
            self.panel.pack(side="right", anchor="n", padx=(0, 6), pady=(SIZE // 7, 0))
        self.place()

    def show(self, text):
        self.text.config(text=text)
        if not self.panel.winfo_ismapped():
            self.panel.pack(side="right", anchor="n", padx=(0, 6), pady=(SIZE // 7, 0))
        self.place()

    def send(self, _=None):
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end")
            handle(text)

    def menu(self):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="Вставить API-ключ Gemini", command=self.set_key)
        m.add_command(label="Выбрать картинку Verity (PNG)", command=self.pick_image)
        for key, label in (("wake", "Слушать без кнопки («Верити, ...»)"), ("speak", "Отвечать голосом")):
            mark = "✓ " if config.d[key] else "   "
            m.add_command(label=mark + label, command=lambda k=key: self.toggle(k))
        voices = tk.Menu(m, tearoff=0)
        for name in audio.STYLES:
            mark = "✓ " if config.d["style"] == name else "   "
            voices.add_command(label=mark + name, command=lambda n=name: self.set_style(n))
        m.add_cascade(label="Голос", menu=voices)
        m.add_command(label="Остановить музыку", command=audio.music.stop)
        m.add_separator()
        m.add_command(label="Выход", command=self.close)
        m.tk_popup(*self.root.winfo_pointerxy())

    def set_style(self, name):
        config.d["style"] = name
        config.save()
        threading.Thread(target=audio.say, args=("Привет, друг! Вот так я теперь звучу.",), daemon=True).start()

    def toggle(self, key):
        config.d[key] = not config.d[key]
        config.save()

    def set_key(self):
        """Большое окно для ключа: Ctrl+V или кнопка «Вставить»."""
        w = tk.Toplevel(self.root, bg=YELLOW, padx=20, pady=20)
        w.title("Verity: API-ключ Gemini")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        tk.Label(w, text="Вставь ключ из aistudio.google.com", bg=YELLOW, fg=INK,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w")
        entry = tk.Entry(w, show="•", width=44, bg=LIGHT, fg=INK, insertbackground=INK, relief="flat",
                         font=("Segoe UI", 16))
        entry.pack(fill="x", pady=12, ipady=8)
        status = tk.Label(w, text="", bg=YELLOW, fg=INK, font=("Segoe UI", 11))

        def paste():
            try:
                text = w.clipboard_get().strip()
            except tk.TclError:
                status.config(text="В буфере пусто. Сначала скопируй ключ.")
                return
            entry.delete(0, "end")
            entry.insert(0, text)
            status.config(text=f"Вставлено символов: {len(text)}")

        def save(_=None):
            key = entry.get().strip()
            if not key:
                status.config(text="Поле пустое.")
                return
            config.d["api_key"] = key
            config.save()
            w.destroy()
            self.show("Ключ сохранён. Скажи что-нибудь!")

        row = tk.Frame(w, bg=YELLOW)
        row.pack(fill="x")
        for label, cmd, side in (("Вставить", paste, "left"), ("Сохранить", save, "right")):
            tk.Button(row, text=label, command=cmd, bg=INK, fg=YELLOW, relief="flat", padx=20, pady=6,
                      font=("Segoe UI", 13, "bold")).pack(side=side)
        status.pack(anchor="w", pady=(10, 0))
        entry.bind("<Return>", save)
        w.update_idletasks()
        w.geometry(f"+{(w.winfo_screenwidth() - w.winfo_reqwidth()) // 2}+{w.winfo_screenheight() // 3}")
        w.focus_force()
        entry.focus_set()
        self.key_window, self.key_entry, self.paste_key = w, entry, paste

    def pick_image(self):
        path = filedialog.askopenfilename(filetypes=[("Картинки", "*.png *.jpg *.jpeg *.webp")])
        if path:
            Image.open(path).convert("RGBA").save(IMAGE)
            self.draw_face()

    def move_away(self, away):
        """Уезжает за край экрана на время клика и возвращается (фокус окон не меняется)."""
        if away:
            self.root.geometry("+-4000+-4000")
            self.root.update_idletasks()
        else:
            self.place()

    def keep_on_top(self):
        """Другие окна могут перекрыть смайлик: раз в секунду поднимаем его, не забирая фокус."""
        if sys.platform == "win32":
            user = ctypes.windll.user32
            hwnd = user.GetAncestor(self.root.winfo_id(), 2)
            # HWND_TOPMOST; SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
            user.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1), 0, 0, 0, 0, 0x1 | 0x2 | 0x10)
        self.root.after(1000, self.keep_on_top)

    def mic(self, on):
        if on:
            self.mic_label.pack(fill="x", pady=(8, 0))
            self.show(f"Я весь внимание! Говори.\nМикрофон: {audio.microphone_name()}")
        else:
            self.mic_label.pack_forget()
            self.show("Микрофон выключен.")

    def status(self, text):
        if mic_on.is_set():
            self.mic_label.config(text=text)

    def started(self, said):
        self.working, self.said = time.time(), said

    def answered(self, text):
        self.working = None
        self.show(text)

    def poll(self):
        while not events.empty():
            event = events.get()
            if isinstance(event, tuple):
                self.mic(event[1])
            elif callable(event):
                event()
            else:
                self.show(event)
        if self.working:
            seconds = int(time.time() - self.working)
            line = f"«{self.said[:80]}»\nДумаю… {seconds} с" + (f" ({tools.current})" if tools.current else "")
            if seconds > 10:
                line += "\nДержи Esc, чтобы отменить"
            if self.text.cget("text") != line:
                self.show(line)
        self.root.after(100, self.poll)

    def close(self):
        quit_flag.set()
        audio.music.stop()
        self.root.destroy()


def handle(text):
    def work():
        with busy:
            events.put(lambda: APP.started(text))
            tools.current = ""
            try:
                answer = local.handle(text)  # простое - сразу, без интернет-модели
            except Exception as e:
                print("local:", e, flush=True)
                answer = None
            answer = answer or brain.ask(text)
            events.put(lambda: APP.answered(answer))
            audio.say(answer)
    threading.Thread(target=work, daemon=True).start()


def key_down(code):
    return sys.platform == "win32" and bool(ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000)


def make_step_aside(app):
    def step_aside(x, y):
        left, top = app.box[0], app.box[1]
        if not (left <= x <= left + app.box[2] and top <= y <= top + app.box[3]):
            return lambda: None
        moved = threading.Event()
        events.put(lambda: (app.move_away(True), moved.set()))
        moved.wait(2)
        time.sleep(0.1)
        return lambda: events.put(lambda: app.move_away(False))
    return step_aside


def make_chess_ui(app):
    window = [None]

    def is_open():
        return window[0] is not None and window[0][1]

    def ui(action):
        """Вызывается из рабочего потока, окно меняет только поток интерфейса."""
        done, answer = threading.Event(), []

        def on_ui():
            try:
                game = window[0][0] if window[0] else None
                if game is None or not game.alive():
                    if action == "hint":
                        answer.append("Сначала начни партию: скажи «давай в шахматы».")
                        return
                    game = chess_game.ChessWindow(app.root, events.put,
                                                  lambda t: threading.Thread(target=audio.say, args=(t,), daemon=True).start())
                    window[0] = [game, True]
                    game.w.bind("<Destroy>", lambda e: window.__setitem__(0, None) if e.widget is game.w else None)
                game.w.deiconify()
                game.w.lift()
                if action == "hint":
                    game.hint()
                    answer.append("Смотрю.")
                else:
                    answer.append("Играем! Ты белыми, твой ход, друг.")
            except Exception as e:
                answer.append(f"Не получилось открыть шахматы: {e}")
            finally:
                done.set()

        events.put(on_ui)
        done.wait(15)
        return answer[0] if answer else "Шахматы не открылись"

    return ui, is_open


def escape_loop():
    """Подержать Esc = остановить то, что Verity сейчас делает."""
    while not quit_flag.is_set():
        time.sleep(0.1)
        began = time.time()
        while key_down(0x1B) and time.time() - began < 0.7:
            time.sleep(0.05)
        if time.time() - began >= 0.7 and key_down(0x1B):
            tools.stop.set()
            events.put("Останавливаюсь.")
            while key_down(0x1B):
                time.sleep(0.1)


def toggle_mic():
    if mic_on.is_set():
        mic_on.clear()
    else:
        audio.shut_up()
        mic_on.set()
    events.put(("mic", mic_on.is_set()))
    if sys.platform == "win32":
        import winsound
        threading.Thread(target=winsound.Beep, args=(880 if mic_on.is_set() else 440, 120), daemon=True).start()


def hotkey_loop():
    """Подержал R полсекунды - микрофон включён, ещё раз - выключен. Обычный набор текста не мешает."""
    while not quit_flag.is_set():
        time.sleep(0.03)
        if not key_down(HOTKEY) or key_down(0x11) or key_down(0x12):  # не Ctrl+R и не Alt+R
            continue
        began = time.time()
        while key_down(HOTKEY) and time.time() - began < 0.4:
            time.sleep(0.02)
        if not key_down(HOTKEY):
            continue
        toggle_mic()
        while key_down(HOTKEY):
            time.sleep(0.05)


def command_from(said):
    """Что из услышанного выполнять (или None)."""
    low = said.lower()
    wake = next((w for w in ("верити", "верите", "вэрити", "verity") if w in low), None)
    if wake:
        return said[low.index(wake) + len(wake):].strip(" ,.!")
    if not mic_on.is_set():
        return None
    # пока играет музыка, в микрофон попадают слова песни: без имени только короткие команды
    if audio.music.title and not low.startswith(("стоп", "пауза", "тише", "громче", "выключи", "останови", "продолжи")):
        return None
    return said


def show_status(text):
    events.put(lambda: APP.status(text))


def show_level(level, limit, started):
    """Полоска громкости: видно, что микрофон живой и что Verity слышит."""
    bars = min(10, int(level / limit * 4))
    meter = "▮" * bars + "▯" * (10 - bars)
    if started:
        show_status(f"● Слышу тебя  {meter}")
    elif level < 5:
        show_status("✖ Микрофон молчит: проверь его в Windows")
    else:
        show_status(f"● Слушаю  {meter}")


def listen_loop():
    awaiting = 0
    while not quit_flag.is_set():
        try:
            on = mic_on.is_set()
            if not (on or config.d["wake"]):
                time.sleep(0.1)
                continue
            if audio.speaking.is_set() or not busy.acquire(blocking=False):
                show_status("… Отвечаю, подожди" if audio.speaking.is_set() else "… Занят, пока не слушаю")
                time.sleep(0.2)
                continue
            busy.release()
            pcm = audio.record_phrase(quit_flag, start_timeout=20, cancel=lambda: mic_on.is_set() != on,
                                      on_level=show_level)
            if not pcm:
                continue
            show_status("… Распознаю")
            began = time.time()
            said = audio.recognize(pcm)
            print(f"распознано за {time.time() - began:.1f} с: {len(pcm) / 32000:.1f} с звука -> {said!r}", flush=True)
            if not said:
                if on:
                    events.put("Ой, не разобрал. Повтори чуть громче?")
                continue
            command = command_from(said)
            if command is None and time.time() < awaiting:
                command = said
            if command:
                awaiting = 0
                handle(command)
                time.sleep(0.3)
            elif command == "":
                awaiting = time.time() + 8
                events.put("Да, друг?")
            elif on:
                events.put(f"Услышал «{said[:60]}», но играет музыка. Скажи «Верити, …»")
        except Exception as e:
            events.put(f"Микрофон/распознавание: {e}")
            print("MIC:", e, flush=True)
            time.sleep(3)


def reminder_loop():
    while not quit_flag.is_set():
        now = datetime.now()
        due = [r for r in list(reminders.d) if datetime.fromisoformat(r["at"]) <= now]
        for r in due:
            reminders.d.remove(r)
            reminders.save()
            msg = "Напоминаю: " + r["text"]
            events.put("⏰ " + msg)
            if sys.platform == "win32":
                import winsound
                winsound.MessageBeep()
            audio.say(msg)
        time.sleep(5)


if __name__ == "__main__":
    if sys.platform == "win32":
        ctypes.windll.user32.SetProcessDPIAware()
        ctypes.windll.kernel32.CreateMutexW(None, False, "VerityAssistant")
        if ctypes.windll.kernel32.GetLastError() == 183:
            sys.exit()  # уже запущена
        sys.stdout = sys.stderr = open(BASE / "data" / "log.txt", "a", encoding="utf-8", buffering=1)
    app = APP = App()
    tools.step_aside = make_step_aside(app)
    tools.chess_ui, tools.chess_is_open = make_chess_ui(app)
    threading.Thread(target=tools.installed_apps, daemon=True).start()  # список программ заранее
    threading.Thread(target=escape_loop, daemon=True).start()
    threading.Thread(target=hotkey_loop, daemon=True).start()
    threading.Thread(target=listen_loop, daemon=True).start()
    threading.Thread(target=reminder_loop, daemon=True).start()
    app.root.mainloop()
