"""Простые команды выполняются сразу на ноутбуке, без запроса к Gemini."""
import random
import re
import tools

SITES = {"ютуб": "youtube.com", "youtube": "youtube.com", "ютюб": "youtube.com",
         "чат гпт": "chatgpt.com", "чатгпт": "chatgpt.com", "chatgpt": "chatgpt.com", "chat gpt": "chatgpt.com"}
MUSIC = {"стоп": ("stop",), "останови музыку": ("stop",), "выключи музыку": ("stop",), "выключи песню": ("stop",),
         "пауза": ("pause",), "поставь на паузу": ("pause",), "продолжи": ("resume",), "продолжай": ("resume",),
         "тише": ("volume", -20), "сделай потише": ("volume", -20), "громче": ("volume", 20),
         "сделай погромче": ("volume", 20)}


DONE = ("Готово, друг!", "Сделано!", "Есть!", "Уже сделал.")


def clean(text):
    text = re.sub(r"[.!?,]", " ", text.lower().replace("ё", "е"))
    text = re.sub(r"\b(пожалуйста|верити|ка|мне)\b", " ", text)
    return " ".join(text.split())


def handle(text):
    """Возвращает ответ, если команду удалось выполнить здесь, иначе None (тогда думает Gemini)."""
    t = clean(text)
    if t in MUSIC:
        action, *step = MUSIC[t]
        volume = int(tools.music.volume * 100) + step[0] if step else None
        tools.run("music_control", {"action": action, "volume": volume})
        return random.choice(DONE)
    chess_open = tools.chess_is_open()
    if re.fullmatch(r"(?:(?:давай|сыграем|играем|поиграем|открой|запусти|включи|хочу)(?: сыграть| поиграть| играть)?(?: в)? )?шахматы", t):
        return tools.run("start_chess", {})
    if chess_open and re.fullmatch(r"(помогай|помоги|подскажи( ход)?|подсказка|(как|куда|чем) (ходить|походить|сходить))", t):
        return tools.run("chess_hint", {})
    if " и " in f" {t} " or " потом " in f" {t} ":
        return None  # несколько дел сразу - пусть разбирается модель
    m = re.fullmatch(r"(?:включи|поставь) (?:песню|музыку|трек) (.+)", t)
    if m:
        result = tools.run("play_in_background", {"query": m[1]})
        return result if result.startswith("Играет") else "Не получилось включить. " + result[:200]
    m = re.fullmatch(r"(?:открой|запусти|включи|зайди в|зайди на) (.+)", t)
    if not m:
        return None
    name = m[1]
    if name in SITES:
        tools.run("open_website", {"url": SITES[name]})
        return random.choice(("Открыл!", "Вот, открыл.", "Готово, смотри."))
    if name in ("роблокс", "roblox"):
        result = tools.run("open_roblox", {})
    elif tools.knows_app(name):  # только если название совпадает точно
        result = tools.run("open_app", {"name": name})
    else:
        return None
    done = result.get("done", "") if isinstance(result, dict) else result
    return random.choice(("Запускаю, друг!", "Уже запускаю!", "Есть, открываю.")) if done.startswith(("Запустил", "Запускаю")) else None
