"""Звук: музыка с YouTube без окон, голос Verity и микрофон."""
import asyncio, subprocess, sys, threading, time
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


def say(text):
    if not config.d["speak"] or not text:
        return
    try:
        import edge_tts
        path = DATA / "say.mp3"
        asyncio.run(edge_tts.Communicate(text[:600], config.d["voice"]).save(str(path)))
        speaking.set()
        music.duck = True
        voice.play(str(path)).join()
    except Exception as e:
        print("TTS:", e)
    finally:
        music.duck = False
        speaking.clear()


def record_while(is_down, max_len=30):
    """Пишет микрофон, пока is_down() истинно. Возвращает PCM 16 кГц."""
    chunks = []
    with sd.RawInputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1600) as mic:
        while is_down() and len(chunks) < max_len * 10:
            raw, _ = mic.read(1600)
            chunks.append(bytes(raw))
    return b"".join(chunks)


def record_phrase(stop_flag, start_timeout=None, max_len=12, cancel=lambda: False):
    """Ждёт фразу и возвращает PCM 16 кГц (или None)."""
    rate, block = 16000, 1600
    noise, chunks, silence, started = 200.0, [], 0, False
    begin = time.time()
    with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16", blocksize=block) as mic:
        while not stop_flag.is_set():
            raw, _ = mic.read(block)
            raw = bytes(raw)
            level = float(np.sqrt(np.mean(np.frombuffer(raw, np.int16).astype(np.float32) ** 2)))
            loud = level > max(350, noise * 2.5)
            if speaking.is_set() or cancel():
                return None
            if not started:
                if loud:
                    started = True
                    chunks.append(raw)
                else:
                    noise = 0.95 * noise + 0.05 * level
                    chunks = [raw]
                    if start_timeout and time.time() - begin > start_timeout:
                        return None
            else:
                chunks.append(raw)
                silence = 0 if loud else silence + 1
                if silence >= 9 or len(chunks) >= max_len * 10:
                    return b"".join(chunks)
    return None


def recognize(pcm):
    import speech_recognition as sr
    try:
        return sr.Recognizer().recognize_google(sr.AudioData(pcm, 16000, 2), language="ru-RU")
    except sr.UnknownValueError:
        return ""
