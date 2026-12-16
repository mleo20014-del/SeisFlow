"""Сбор снимков экранов в offscreen-режиме."""

from __future__ import annotations

import pytest

from system.facts import ScreenInfo
from ui.hidpi.screens import collect_screens


@pytest.mark.ui
def test_collect_screens_returns_screen_info(qgui_app) -> None:
    screens = collect_screens()
    assert screens, "offscreen-плагин должен отдавать хотя бы один экран"
    for screen in screens:
        assert isinstance(screen, ScreenInfo)
        assert isinstance(screen.name, str)
        assert isinstance(screen.device_pixel_ratio, float)
        assert isinstance(screen.logical_dpi, float)
        assert len(screen.geometry) == 4
        assert all(isinstance(value, int) for value in screen.geometry)
