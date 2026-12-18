"""Проверки пользовательской команды `seisflow`."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

import launcher


@pytest.mark.unit
def test_no_args_launches_application(monkeypatch: pytest.MonkeyPatch) -> None:
    """Без аргументов команда запускает приложение, а не help установщика."""
    monkeypatch.setattr("main.run", lambda: 42)
    assert launcher.main([]) == 42


@pytest.mark.unit
def test_install_flag_dispatches_to_installer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`--install` уходит в CLI установки с исходными аргументами."""
    calls: list[Sequence[str]] = []

    def fake_install(argv: Sequence[str]) -> int:
        calls.append(argv)
        return 7

    monkeypatch.setattr(launcher.install_cli, "main", fake_install)
    assert launcher.main(["--install"]) == 7
    assert calls == [["--install"]]


@pytest.mark.unit
def test_help_does_not_expose_internal_tools(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Пользовательская справка не упоминает внутренний менеджер окружения."""
    with pytest.raises(SystemExit) as exc_info:
        launcher.main(["--help"])
    assert exc_info.value.code == 0
    assert "uv" not in capsys.readouterr().out


@pytest.mark.unit
@pytest.mark.parametrize(
    ("locale_env", "expected_text"),
    [
        ("ru_RU.UTF-8", "обработка сейсмических данных"),
        ("en_US.UTF-8", "seismic data processing"),
    ],
)
def test_launcher_help_localized_with_en_flags(
    locale_env: str,
    expected_text: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Справка `seisflow --help` следует локали ОС, флаг `--install` всегда EN."""
    monkeypatch.setenv("LC_ALL", locale_env)
    with pytest.raises(SystemExit) as exc_info:
        launcher.main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "--install" in out
    assert expected_text in out
