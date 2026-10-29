"""Общие фикстуры для тестов UI. Принудительный offscreen-режим Qt.

QT_QPA_PLATFORM задаётся до первого импорта PySide6 в тестовом процессе,
чтобы тесты не требовали дисплея (SKILL.md раздел 13.2).
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
