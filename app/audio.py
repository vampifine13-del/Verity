"""Звук: музыка с YouTube без окон, голос Verity и микрофон."""
import asyncio, re, subprocess, sys, threading, time
from collections import deque
import numpy as np
import sounddevice as sd
import imageio_ffmpeg
from core import DATA, config

NOWIN = 0x08000000 if sys.platform == "win32" else 0
RATE = 48000


class Player:
    def __init__(self):
        self.proc = None
        self.volume = 0.6
        self.paused = False
        self.duck = False
        self.title = None

    def play(self, source, headers=None, title=None, wait=20):
        """Запускает звук и возвращается только когда он реально пошёл, иначе RuntimeError."""
        self.stop()
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-nostdin"]
        if source.startswith("http"):
            cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5"]
            if headers:
                cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
        cmd += ["-i", source, "-vn", "-f", "s16le", "-ar", str(RATE), "-ac", "2", "pipe:1"]
        log = open(DATA / "ffmpeg.log", "w", encoding="utf-8")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log, creationflags=NOWIN)
        log.close()
        self.proc, self.paused, self.title = proc, False, title
        started, errors = threading.Event(), []
        t = threading.Thread(target=self._pump, args=(proc, started, errors), daemon=True)
        t.start()
        deadline = time.time() + wait
        while not started.is_set() and t.is_alive() and time.time() < deadline:
            time.sleep(0.1)
        if not started.is_set():
            self.stop()
            detail = errors[0] if errors else (DATA / "ffmpeg.log").read_text(encoding="utf-8", errors="replace")[-300:]
            raise RuntimeError("звук не пошёл. " + detail.strip())
        return t

    def _pump(self, proc, started, errors):
        try:
            with sd.RawOutputStream(samplerate=RATE, channels=2, dtype="int16") as out:
                while self.proc is proc:
                    if self.paused:
                        time.sleep(0.1)
                        continue
                    raw = proc.stdout.read(9600)
                    if not raw:
                        break
                    vol = self.volume * (0.25 if self.duck else 1)
                    a = np.frombuffer(raw[: len(raw) // 4 * 4], dtype=np.int16) * vol
                    out.write(a.astype(np.int16).tobytes())
                    started.set()
        except Exception as e:
            errors.append(f"Устройство вывода звука: {e}")
            print("AUDIO:", e)
        finally:
            if self.proc is proc:
                self.proc, self.title = None, None
            proc.kill()

    def stop(self):
        p, self.proc, self.title = self.proc, None, None
        if p:
            p.kill()


music = Player()
voice = Player()
voice.volume = 1.0
speaking = threading.Event()


STYLES = {"Бодрый": ("+12%", "+14Hz"), "Обычный": ("+10%", "+0Hz"),
          "Спокойный": ("-4%", "-4Hz"), "Низкий": ("+4%", "-16Hz")}  # (скорость, высота)
_say_lock = threading.Lock()
_interrupted = threading.Event()


def synthesize(text, path):
    import edge_tts
    rate, pitch = STYLES.get(config.d["style"], STYLES["Бодрый"])
    speech = edge_tts.Communicate(text, config.d["voice"], rate=rate, pitch=pitch).save(str(path))
    asyncio.run(asyncio.wait_for(speech, 12))  # озвучка не должна подвешивать Verity


def shut_up():
    _interrupted.set()
    voice.stop()


def say(text):
    if not config.d["speak"] or not text:
        return
    parts = [p for p in re.split(r"(?<=[.!?…])\s+", text[:600].strip(), maxsplit=1) if p]
    with _say_lock:
        _interrupted.clear()
        paths = [DATA / f"say{i}.mp3" for i in range(len(parts))]
        ready = [threading.Event() for _ in parts]
        failed = [False] * len(parts)

        def make(i):
            try:
                synthesize(parts[i], paths[i])
            except Exception as e:
                failed[i] = True
                print("TTS:", e, flush=True)
            ready[i].set()

        try:
            for i in range(1, len(parts)):
                threading.Thread(target=make, args=(i,), daemon=True).start()
            if parts:
                make(0)
            for i in range(len(parts)):
                ready[i].wait(15)
                if _interrupted.is_set() or failed[i] or not ready[i].is_set():
                    break
                speaking.set()
                music.duck = True
                voice.play(str(paths[i])).join()
        except Exception as e:
            print("TTS:", e, flush=True)
        finally:
            music.duck = False
            speaking.clear()


class Detector:
    """Находит начало и конец фразы по громкости, подстраиваясь под шум в комнате."""

    def __init__(self):
        self.background = deque(maxlen=50)  # громкость тишины за последние секунды

    def noise(self):
        return sorted(self.background)[len(self.background) // 5] if self.background else 150.0

    def start_level(self):
        return max(250, self.noise() * 2.2)

    def phrase(self, blocks, max_blocks=120, on_level=lambda level, limit, started: None):
        """blocks - куски по 0.1 с: (байты, громкость). Возвращает звук фразы или None."""
        chunks, levels, quiet, loud, peak = [], [], 0, 0, 0
        started = False
        for raw, level in blocks:
            limit = self.start_level()
            on_level(level, limit, started)
            if not started:
                if len(self.background) >= 4 and level > limit:
                    started, peak, loud = True, level, 1
                    chunks.append(raw)
                else:
                    self.background.append(level)
                    chunks = (chunks + [raw])[-3:]
                continue
            chunks.append(raw)
            levels.append(level)
            peak = max(peak, level)
            if level < max(200, self.noise() * 1.6, peak * 0.2):
                quiet += 1
            else:
                quiet, loud = 0, loud + 1
            if len(levels) >= max_blocks:  # это не фраза, а новый шум: запоминаем его
                self.background.extend(levels[-50:])
                return b"".join(chunks)
            if quiet >= 6:
                if loud >= 2:
                    return b"".join(chunks)
                chunks, levels, quiet, loud, started = [], [], 0, 0, False  # щелчок
        return None


detector = Detector()


def microphone_name():
    try:
        return sd.query_devices(kind="input")["name"]
    except Exception:
        return "не найден"


def record_phrase(stop_flag, start_timeout=None, cancel=lambda: False, on_level=lambda *a: None):
    """Ждёт фразу и возвращает PCM 16 кГц (или None)."""
    began, heard = time.time(), []

    def level_seen(level, limit, started):
        if started:
            heard.append(1)
        on_level(level, limit, started)

    def blocks(mic):
        while not (stop_flag.is_set() or cancel() or speaking.is_set()):
            if start_timeout and not heard and time.time() - began > start_timeout:
                return
            raw = bytes(mic.read(1600)[0])
            yield raw, float(np.sqrt(np.mean(np.frombuffer(raw, np.int16).astype(np.float32) ** 2)))

    with sd.RawInputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1600) as mic:
        return detector.phrase(blocks(mic), on_level=level_seen)


def recognize(pcm):
    import speech_recognition as sr
    recognizer = sr.Recognizer()
    recognizer.operation_timeout = 8  # без этого может ждать ответа вечно
    try:
        return recognizer.recognize_google(sr.AudioData(pcm, 16000, 2), language="ru-RU")
    except sr.UnknownValueError:
        return ""
