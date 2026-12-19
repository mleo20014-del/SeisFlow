"""Тесты системного слоя: пути, настройки, логи, Qt bootstrap и i18n."""

from __future__ import annotations

import ast
import getpass
import importlib
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict
from PySide6.QtCore import QCoreApplication, QLocale

from core.contracts.errors import ErrorCode
from lang.messages import (
    detect_system_language,
    extract_placeholders,
    format_error,
    format_message,
    load_messages,
)
from lang.update_translations import check_message_catalogs
from system.errors import (
    PathNotWritableError,
    ProjectNameError,
    SeisFlowError,
    SettingsInvalidError,
    SettingsNotFoundError,
)
from system.facts import collect_system_facts
from system.logging import (
    LoggingSettings,
    bind_context,
    configure_logging,
    shutdown_logging,
)
from system.paths import AppPaths, ensure_dir, resolve_paths
from system.settings import PercentOfMax, load_settings
from ui.i18n import install_translator
from ui.qt_platform import check_display

REPO = Path(__file__).resolve().parents[2]


class _SampleSettings(BaseModel):
    """Тестовая секция настроек с PercentOfMax и вложенным блоком."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    memory_pct: PercentOfMax
    nested: dict[str, int]


@pytest.mark.unit
def test_paths_resolve_and_reject_bad_project_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`SEISFLOW_DATA_ROOT` не создаёт каталоги; плохие имена → `ProjectNameError`."""
    target = tmp_path / "data"
    monkeypatch.setenv("SEISFLOW_DATA_ROOT", str(target))
    paths = resolve_paths()
    assert paths.data_root == target.resolve()
    assert not target.exists()

    assert paths.project_root("demo") == target.resolve() / "projects" / "demo"
    for bad in ("", ".", "..", "a/b", "a\\b", "a\x00b"):
        with pytest.raises(ProjectNameError) as exc_info:
            paths.project_root(bad)
        assert exc_info.value.error_code == "PROJECT_NAME_INVALID"

    blocker = tmp_path / "file.txt"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(PathNotWritableError):
        ensure_dir(blocker / "sub")


@pytest.mark.unit
def test_settings_deep_merge_percent_and_errors(tmp_path: Path) -> None:
    """Глубокое слияние настроек, валидация PercentOfMax и типизированные ошибки."""
    defaults = tmp_path / "defaults"
    defaults.mkdir()
    (defaults / "demo.json").write_text(
        json.dumps({"memory_pct": 50, "nested": {"a": 1, "b": 2}}),
        encoding="utf-8",
    )
    paths = AppPaths(data_root=tmp_path / "data", user_id="tester")
    paths.user_settings_dir.mkdir(parents=True)
    (paths.user_settings_dir / "demo.json").write_text(
        json.dumps({"nested": {"b": 9}}),
        encoding="utf-8",
    )

    loaded = load_settings("demo", _SampleSettings, paths=paths, defaults_root=defaults)
    assert loaded.memory_pct == 50.0
    assert loaded.nested == {"a": 1, "b": 9}

    with pytest.raises(SettingsNotFoundError):
        load_settings("missing", _SampleSettings, paths=paths, defaults_root=defaults)

    (paths.user_settings_dir / "demo.json").write_text(
        json.dumps({"memory_pct": 150}), encoding="utf-8"
    )
    with pytest.raises(SettingsInvalidError):
        load_settings("demo", _SampleSettings, paths=paths, defaults_root=defaults)


@pytest.mark.unit
def test_logging_json_correlation_and_secret_masking(tmp_path: Path) -> None:
    """JSON-лог пишет correlation_id, маскирует секреты; shutdown закрывает файл."""
    cfg = LoggingSettings(
        version="1.0", level="INFO", max_bytes=1024 * 64, backup_count=1
    )
    configure_logging(cfg, part="core", process="seisflow-test", logs_root=tmp_path)
    try:
        with bind_context(correlation_id="corr-42", job_id="job-7"):
            logging.getLogger("seisflow.test").info(
                "Подключение https://user:supersecret@s3.local api_key=tok123"
            )
    finally:
        shutdown_logging()

    log_file = tmp_path / "core" / "seisflow-test.log"
    records = [
        json.loads(line)
        for line in log_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(records) == 1
    assert records[0]["correlation_id"] == "corr-42"
    assert records[0]["job_id"] == "job-7"
    assert "supersecret" not in records[0]["message"]
    assert "tok123" not in records[0]["message"]
    assert "[MASKED]" in records[0]["message"]
    log_file.unlink()


@pytest.mark.unit
def test_system_facts_and_qt_platform_selection(tmp_path: Path) -> None:
    """SystemFacts не зондирует GPU/экраны; Linux Wayland откатывается на xcb."""
    facts = collect_system_facts(env={"XDG_SESSION_TYPE": "wayland"})
    assert facts.cpu_threads >= 1
    assert facts.screens == ()
    assert facts.gpu is None

    plugins = tmp_path / "platforms"
    plugins.mkdir()
    (plugins / "libqxcb.so").write_bytes(b"")

    fallback = check_display(
        "linux",
        {"WAYLAND_DISPLAY": "wayland-missing", "DISPLAY": ":0"},
        plugin_dirs=[plugins],
    )
    assert fallback.available and fallback.forced_platform == "xcb"

    headless = check_display("linux", {}, plugin_dirs=[plugins])
    assert not headless.available

    assert check_display("windows", {}, plugin_dirs=[]).available
    assert check_display("macos", {}, plugin_dirs=[]).available


@pytest.mark.ui
def test_i18n_and_message_catalog_variant_b(qgui_app, tmp_path: Path) -> None:
    """Вариант B: только `en*` грузит английский, остальное — русский, без fallback."""
    lang_dir = REPO / "lang"
    assert (lang_dir / "seisflow_en.ts").is_file()
    assert (lang_dir / "seisflow_en.qm").is_file()

    translator = install_translator(qgui_app, QLocale("en_US"))
    assert translator is not None
    try:
        assert QCoreApplication.translate("MainWindow", "Готово") == "Ready"
    finally:
        qgui_app.removeTranslator(translator)

    assert install_translator(qgui_app, QLocale("ru_RU")) is None
    assert install_translator(qgui_app, QLocale("de_DE")) is None
    assert QCoreApplication.translate("MainWindow", "Готово") == "Готово"

    assert detect_system_language(env={"LC_ALL": "en_US.UTF-8"}) == "en"
    assert detect_system_language(env={"LANG": "C"}) == "ru"
    assert detect_system_language(env={"LANG": "de_DE.UTF-8"}) == "ru"

    (tmp_path / "ru.json").write_text('{"K": "Привет {x}"}', encoding="utf-8")
    (tmp_path / "en.json").write_text('{"ONLY_EN": "Hi"}', encoding="utf-8")
    assert (
        format_message("K", {"x": 1}, language="ru", messages_dir=tmp_path)
        == "Привет 1"
    )
    assert format_message("ONLY_EN", language="ru", messages_dir=tmp_path) == "ONLY_EN"
    assert format_error("K", language="ru", messages_dir=tmp_path) == "[K] Привет {x}"


ALLOWED_STRICT_TOP = {"pydantic", "platformdirs"}


def _strict_zone_violations(zone: Path, own_prefix: str) -> list[str]:
    """Проверяет, что строгая зона импортирует только stdlib/pydantic/platformdirs."""
    violations: list[str] = []
    for path in sorted(zone.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules = [node.module]
            for mod in modules:
                top = mod.split(".")[0]
                allowed = (
                    top in ALLOWED_STRICT_TOP
                    or top in sys.stdlib_module_names
                    or mod == own_prefix
                    or mod.startswith(f"{own_prefix}.")
                )
                if not allowed:
                    violations.append(f"{path.relative_to(REPO).as_posix()}: {mod}")
    return violations


@pytest.mark.contract
def test_strict_zone_import_boundaries() -> None:
    """Allowlist строгих зон: `core.contracts`, `system`, `proc/*/descriptor.py`."""
    assert _strict_zone_violations(REPO / "core" / "contracts", "core.contracts") == []
    assert _strict_zone_violations(REPO / "system", "system") == []

    for descriptor in sorted((REPO / "proc").glob("*/descriptor.py")):
        assert (
            _strict_zone_violations(descriptor.parent, f"proc.{descriptor.parent.name}")
            == []
        )


@pytest.mark.contract
def test_error_catalog_covers_all_codes_and_exceptions() -> None:
    """Все `ErrorCode` и подклассы `SeisFlowError` локализованы в RU и EN."""
    for module_name in ("system.errors", "install_app.errors", "ui.qt_platform"):
        importlib.import_module(module_name)

    def _all_subclasses(cls: type[SeisFlowError]) -> set[type[SeisFlowError]]:
        found = set(cls.__subclasses__())
        for sub in list(found):
            found |= _all_subclasses(sub)
        return found

    registered = {code.value for code in ErrorCode}
    for exc_cls in _all_subclasses(SeisFlowError) | {SeisFlowError}:
        assert exc_cls.error_code in registered, exc_cls.__name__

    assert check_message_catalogs() == 0
    ru = load_messages("ru")
    en = load_messages("en")
    for code in registered:
        assert code in ru and code in en, code
        assert extract_placeholders(ru[code]) == extract_placeholders(en[code])


@pytest.mark.ui
def test_launcher_smoke_and_invalid_settings(tmp_path: Path) -> None:
    """`launcher.py --smoke`: успех и `SETTINGS_INVALID` на битом JSON."""
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["SEISFLOW_DATA_ROOT"] = str(tmp_path / "ok")

    ok = subprocess.run(
        [sys.executable, "launcher.py", "--smoke"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr
    log_path = tmp_path / "ok" / "logs" / "ui" / "seisflow-ui.log"
    records = [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert records and all(
        r["correlation_id"] and r["level"] != "ERROR" for r in records
    )

    bad_root = tmp_path / "bad"
    settings_dir = bad_root / "users" / getpass.getuser() / "settings"
    settings_dir.mkdir(parents=True, exist_ok=True)
    (settings_dir / "logging.json").write_text("{ битый json", encoding="utf-8")
    env["SEISFLOW_DATA_ROOT"] = str(bad_root)

    bad = subprocess.run(
        [sys.executable, "launcher.py", "--smoke"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    assert bad.returncode == 1
    assert "SETTINGS_INVALID" in bad.stdout + bad.stderr
