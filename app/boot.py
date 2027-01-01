"""Старт программы: если что-то сломалось при запуске, показать ошибку, а не молчать."""
import ctypes, runpy, sys, traceback
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
try:
    runpy.run_path(str(here / "verity.py"), run_name="__main__")
except Exception:
    err = traceback.format_exc()
    (here / "error.txt").write_text(err, encoding="utf-8")
    ctypes.windll.user32.MessageBoxW(0, err[-1500:], "Verity: ошибка запуска", 0x10)
