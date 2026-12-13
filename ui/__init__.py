"""Пакет UI. Форк NodeGraphQt лежит в ui/NodeGraphQt и импортируется как NodeGraphQt.

Путь до форка добавляется здесь, один раз, чтобы остальной код импортировал
NodeGraphQt напрямую.
"""

import sys
from pathlib import Path

_UI_DIR = str(Path(__file__).resolve().parent)
if _UI_DIR not in sys.path:
    sys.path.insert(0, _UI_DIR)
