"""Шахматы с Verity: своя доска и движок Stockfish (отвечает сразу и без интернета)."""
import os, shutil, sys, threading, tkinter as tk
from pathlib import Path
import chess
import chess.engine

YELLOW, INK = "#ffd71a", "#141414"
CELL = 68
NAMES = {chess.PAWN: "пешка", chess.KNIGHT: "конь", chess.BISHOP: "слон",
         chess.ROOK: "ладья", chess.QUEEN: "ферзь", chess.KING: "король"}
SYMBOLS = {chess.PAWN: "♟", chess.KNIGHT: "♞", chess.BISHOP: "♝", chess.ROOK: "♜", chess.QUEEN: "♛", chess.KING: "♚"}
LEVELS = {"Легко": 1, "Средне": 6, "Сложно": 20}


def engine_path():
    bundled = Path(__file__).resolve().parent.parent / "engine" / "stockfish.exe"
    return str(bundled) if bundled.exists() else os.environ.get("STOCKFISH") or shutil.which("stockfish")


def describe(board, move):
    if board.is_castling(move):
        return "рокировка в " + ("короткую" if chess.square_file(move.to_square) > 4 else "длинную") + " сторону"
    text = f"{NAMES[board.piece_type_at(move.from_square)]} {chess.square_name(move.from_square)} на {chess.square_name(move.to_square)}"
    return text + (" с превращением в ферзя" if move.promotion else "")


def result_text(board):
    if board.is_checkmate():
        return "Мат! " + ("Ты выиграл!" if board.turn == chess.BLACK else "Я выиграл. Ещё партию?")
    return "Ничья." if board.is_game_over() else ""


class Engine:
    def __init__(self):
        path = engine_path()
        if not path:
            raise RuntimeError("не найден шахматный движок")
        flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # без чёрного окна
        self.engine = chess.engine.SimpleEngine.popen_uci(path, **flags)
        self.lock = threading.Lock()

    def best(self, board, skill=20, seconds=0.4):
        with self.lock:
            self.engine.configure({"Skill Level": skill})
            return self.engine.play(board, chess.engine.Limit(time=seconds)).move

    def close(self):
        try:
            self.engine.quit()
        except Exception:
            pass


class ChessWindow:
    """post(функция) выполняет её в потоке окна, say(текст) озвучивает."""

    def __init__(self, root, post, say):
        self.post, self.say = post, say
        self.engine = Engine()
        self.board = chess.Board()
        self.selected = self.hint_move = None
        self.thinking = False
        self.w = w = tk.Toplevel(root, bg=YELLOW, padx=12, pady=12)
        w.title("Шахматы с Verity")
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.status = tk.Label(w, bg=YELLOW, fg=INK, font=("Segoe UI", 13, "bold"), text="Ты играешь белыми. Ходи!")
        self.status.pack(anchor="w")
        self.canvas = tk.Canvas(w, width=CELL * 8, height=CELL * 8, highlightthickness=0)
        self.canvas.pack(pady=8)
        self.canvas.bind("<Button-1>", self.click)
        row = tk.Frame(w, bg=YELLOW)
        row.pack(fill="x")
        for label, command in (("Подсказка", self.hint), ("Вернуть ход", self.undo), ("Новая игра", self.new)):
            tk.Button(row, text=label, command=command, bg=INK, fg=YELLOW, relief="flat", padx=10, pady=4,
                      font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 6))
        self.level = tk.StringVar(value="Средне")
        tk.OptionMenu(row, self.level, *LEVELS).pack(side="right")
        self.draw()

    def alive(self):
        return bool(self.w.winfo_exists())

    def draw(self):
        c = self.canvas
        c.delete("all")
        last = self.board.peek() if self.board.move_stack else None
        targets = {m.to_square for m in self.board.legal_moves if m.from_square == self.selected}
        for square in chess.SQUARES:
            x, y = chess.square_file(square) * CELL, (7 - chess.square_rank(square)) * CELL
            color = "#f0d9b5" if (chess.square_file(square) + chess.square_rank(square)) % 2 else "#b58863"
            if last and square in (last.from_square, last.to_square):
                color = "#cdd26a"
            if square == self.selected:
                color = "#7fc97f"
            if self.hint_move and square in (self.hint_move.from_square, self.hint_move.to_square):
                color = "#5fb3ff"
            c.create_rectangle(x, y, x + CELL, y + CELL, fill=color, width=0)
            piece = self.board.piece_at(square)
            if piece:
                center = (x + CELL // 2, y + CELL // 2)
                ink, edge = ("#ffffff", "#000000") if piece.color else ("#000000", "#777777")
                for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):  # обводка
                    c.create_text(center[0] + dx, center[1] + dy, text=SYMBOLS[piece.piece_type],
                                  fill=edge, font=("Segoe UI Symbol", 34))
                c.create_text(*center, text=SYMBOLS[piece.piece_type], fill=ink, font=("Segoe UI Symbol", 34))
            if square in targets:
                c.create_oval(x + 26, y + 26, x + CELL - 26, y + CELL - 26, fill="#2e7d32", width=0)
        for i in range(8):
            c.create_text(i * CELL + CELL - 7, 8 * CELL - 8, text="abcdefgh"[i], font=("Segoe UI", 8))
            c.create_text(6, (7 - i) * CELL + 9, text=str(i + 1), font=("Segoe UI", 8))

    def click(self, e):
        if self.thinking or self.board.is_game_over():
            return
        self.tap(chess.square(max(0, min(7, e.x // CELL)), max(0, min(7, 7 - e.y // CELL))))

    def tap(self, square):
        piece = self.board.piece_at(square)
        if piece and piece.color == self.board.turn:
            self.selected = square
        elif self.selected is not None:
            move = next((m for m in self.board.legal_moves if m.from_square == self.selected
                         and m.to_square == square and m.promotion in (None, chess.QUEEN)), None)
            self.selected = None
            if move:
                self.board.push(move)
                self.hint_move = None
                self.reply()
        self.draw()

    def reply(self):
        if self.board.is_game_over():
            return self.finish(result_text(self.board))
        self.thinking = True
        self.status.config(text="Хожу…")
        board, skill = self.board.copy(), LEVELS[self.level.get()]

        def work():
            move = self.engine.best(board, skill)
            self.post(lambda: self.answer(board, move))
        threading.Thread(target=work, daemon=True).start()

    def answer(self, board, move):
        if not self.alive() or board.fen() != self.board.fen():
            return  # партию уже начали заново
        text = describe(self.board, move)
        self.board.push(move)
        self.thinking = False
        self.draw()
        if self.board.is_game_over():
            return self.finish(f"Мой ход: {text}. " + result_text(self.board))
        self.status.config(text=f"Мой ход: {text}" + (". Шах!" if self.board.is_check() else ""))

    def finish(self, text):
        self.status.config(text=text)
        self.draw()
        self.say(text)

    def hint(self):
        if self.thinking or self.board.is_game_over():
            return
        board = self.board.copy()

        def work():
            move = self.engine.best(board)
            self.post(lambda: self.show_hint(board, move))
        threading.Thread(target=work, daemon=True).start()

    def show_hint(self, board, move):
        if not self.alive() or board.fen() != self.board.fen():
            return
        self.hint_move = move
        text = "Ходи так: " + describe(board, move)
        self.status.config(text=text)
        self.draw()
        self.say(text)

    def undo(self):
        for _ in range(min(2 if self.board.turn == chess.WHITE else 1, len(self.board.move_stack))):
            self.board.pop()
        self.selected = self.hint_move = None
        self.thinking = False
        self.status.config(text="Вернул ход. Ходи!")
        self.draw()

    def new(self):
        self.board.reset()
        self.selected = self.hint_move = None
        self.thinking = False
        self.status.config(text="Новая партия. Твой ход!")
        self.draw()

    def close(self):
        self.engine.close()
        self.w.destroy()
