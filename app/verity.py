"""Verity: окошко в правом верхнем углу. Запуск: Verity.exe"""
import ctypes, os, queue, shutil, sys, threading, time, tkinter as tk
from datetime import datetime
from tkinter import filedialog, simpledialog
from pathlib import Path

# модули программы и deno (нужен yt-dlp)
_here = Path(__file__).resolve().parent
sys.path.insert(0, str(_here))
os.environ["PATH"] = str(_here.parent / "lib" / "bin") + os.pathsep + os.environ.get("PATH", "")

from PIL import Image, ImageTk
import audio
from brain import Brain
from core import BASE, config, reminders

BG, FG, ACCENT, KEY = "#15161c", "#f2f2f5", "#7c6cff", "#010203"
IMAGE = BASE / "verity.png"
brain, events, quit_flag, talk_now = Brain(), queue.Queue(), threading.Event(), threading.Event()


class App:
    def __init__(self):
        self.root = r = tk.Tk()
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=KEY)
        if sys.platform == "win32":
            r.attributes("-transparentcolor", KEY)
        x, y = config.d["pos"] or (r.winfo_screenwidth() - 300, 20)
        x = max(0, min(x, r.winfo_screenwidth() - 100))
        y = max(0, min(y, r.winfo_screenheight() - 100))
        r.geometry(f"+{x}+{y}")

        self.face = tk.Canvas(r, width=130, height=130, bg=KEY, highlightthickness=0)
        self.face.pack(anchor="e", padx=75)
        self.draw_face()
        self.panel = tk.Frame(r, bg=BG, padx=8, pady=8)
        self.text = tk.Label(self.panel, text="Привет! Я Verity.", bg=BG, fg=FG, wraplength=250,
                             justify="left", font=("Segoe UI", 10), width=32, anchor="w")
        self.text.pack(fill="x")
        row = tk.Frame(self.panel, bg=BG)
        row.pack(fill="x", pady=(6, 0))
        self.entry = tk.Entry(row, bg="#23242d", fg=FG, insertbackground=FG, relief="flat", width=22)
        self.entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.entry.bind("<Return>", self.send)
        for label, cmd in (("🎤", talk_now.set), ("⚙", self.menu)):
            tk.Button(row, text=label, command=cmd, bg=ACCENT, fg="white", relief="flat", width=2).pack(side="left", padx=(4, 0))
        self.panel.pack()

        self.face.bind("<ButtonPress-1>", self.press)
        self.face.bind("<B1-Motion>", self.drag)
        self.face.bind("<ButtonRelease-1>", self.release)
        self.face.bind("<Button-3>", lambda e: self.menu())
        r.after(100, self.poll)

    def draw_face(self):
        c = self.face
        c.delete("all")
        if IMAGE.exists():
            img = Image.open(IMAGE).convert("RGBA")
            img.thumbnail((126, 126))
            # полупрозрачные края делаем чёткими, чтобы не было каймы
            img.putalpha(img.getchannel("A").point(lambda a: 255 if a > 128 else 0))
            self.photo = ImageTk.PhotoImage(img)
            c.create_image(65, 65, image=self.photo)
        else:  # временный значок, пока нет своей картинки
            c.create_oval(10, 10, 120, 120, fill=BG, outline=ACCENT, width=6)
            c.create_text(65, 65, text="V", fill=FG, font=("Segoe UI", 40, "bold"))

    def press(self, e):
        self.start = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())
        self.moved = False

    def drag(self, e):
        dx, dy = e.x_root - self.start[0], e.y_root - self.start[1]
        if abs(dx) + abs(dy) > 4:
            self.moved = True
            self.root.geometry(f"+{self.start[2] + dx}+{self.start[3] + dy}")

    def release(self, e):
        if self.moved:
            config.d["pos"] = [self.root.winfo_x(), self.root.winfo_y()]
            config.save()
        elif self.panel.winfo_ismapped():  # обычный клик сворачивает панель
            self.panel.pack_forget()
        else:
            self.panel.pack()

    def show(self, text):
        self.text.config(text=text)
        self.panel.pack()

    def send(self, _=None):
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end")
            handle(text)

    def menu(self):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="Вставить API-ключ Gemini", command=self.set_key)
        m.add_command(label="Выбрать картинку Verity (PNG)", command=self.pick_image)
        for key, label in (("listen", "Слушать «Верити»"), ("speak", "Отвечать голосом")):
            mark = "✓ " if config.d[key] else "   "
            m.add_command(label=mark + label, command=lambda k=key: self.toggle(k))
        m.add_command(label="Остановить музыку", command=audio.music.stop)
        m.add_separator()
        m.add_command(label="Выход", command=self.close)
        m.tk_popup(*self.root.winfo_pointerxy())

    def toggle(self, key):
        config.d[key] = not config.d[key]
        config.save()

    def set_key(self):
        k = simpledialog.askstring("Verity", "API-ключ из aistudio.google.com:", show="*", parent=self.root)
        if k:
            config.d["api_key"] = k.strip()
            config.save()
            self.show("Ключ сохранён. Скажи что-нибудь!")

    def pick_image(self):
        path = filedialog.askopenfilename(filetypes=[("Картинки", "*.png *.jpg *.jpeg *.webp")])
        if path:
            Image.open(path).convert("RGBA").save(IMAGE)
            self.draw_face()

    def poll(self):
        while not events.empty():
            self.show(events.get())
        self.root.after(100, self.poll)

    def close(self):
        quit_flag.set()
        audio.music.stop()
        self.root.destroy()


def handle(text):
    def work():
        events.put("Думаю…")
        answer = brain.ask(text)
        events.put(answer)
        audio.say(answer)
    threading.Thread(target=work, daemon=True).start()


def listen_loop():
    """«Верити, ...» голосом или кнопка с микрофоном."""
    awaiting = 0
    while not quit_flag.is_set():
        try:
            forced = talk_now.is_set()
            if audio.speaking.is_set() or not (config.d["listen"] or forced):
                time.sleep(0.2)
                continue
            if forced:
                talk_now.clear()
                audio.music.duck = True
                events.put("Слушаю…")
            pcm = audio.record_phrase(quit_flag, start_timeout=6 if forced else 3)
            audio.music.duck = False
            if not pcm:
                continue
            said = audio.recognize(pcm)
            low = said.lower()
            wake = next((w for w in ("верити", "верите", "вэрити", "verity") if w in low), None)
            if wake:
                command = said[low.index(wake) + len(wake):].strip(" ,.!")
                if command:
                    handle(command)
                else:
                    awaiting = time.time() + 8
                    events.put("Да?")
            elif said and (forced or time.time() < awaiting):
                awaiting = 0
                handle(said)
        except Exception as e:
            events.put(f"Микрофон/распознавание: {e}")
            time.sleep(5)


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
        sys.stdout = sys.stderr = open(BASE / "data" / "log.txt", "a", encoding="utf-8")
    app = App()
    threading.Thread(target=listen_loop, daemon=True).start()
    threading.Thread(target=reminder_loop, daemon=True).start()
    app.root.mainloop()
