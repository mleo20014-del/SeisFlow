# SeisFlow Dev Team (Antigravity Plugin)

Плагин команды разработки SeisFlow для Antigravity 2.0. Автоматически обнаруживается из `.agents/plugins/seisflow-team/` при открытии репозитория; доменные скиллы проекта подключаются через `.agents/skills.json` (`develop/skills/`).

## Состав команды (6 ролей)

| Роль | Где работает | Предпочтительная модель | Назначение |
| --- | --- | --- | --- |
| `plan` | Основной чат (`seisflow-plan`) | Claude Opus 5.5 (High) | Планирование Feature из `ROADMAP.md` в `/develop/plans/<feature-id>.md` |
| `build` | Основной чат (`seisflow-build`) | Claude Sonnet 5.5 (High) | Реализация Issue, тесты в `/tests/tests_build/`, проверки, коммиты в `dev` |
| `review` | Субагент `review` (read-only) | Gemini 4 Neon (Medium) (`pro`) | Изолированное ревью diff после каждого Issue |
| `github` | Субагент `github` (MCP) | Gemini 4 Hydrogen (`flash`) | Создание GitHub Issues через Docker MCP и запись `(#N)` в `ROADMAP.md` |
| `doc` | Субагент `doc` | Gemini 4 Hydrogen (`flash`) | Документация Epic в `/develop/docs/<epic-id>.md` и ADR |
| `accept` | Субагент `accept` | Gemini 4 Neon (High) (`pro`) | Независимая приёмка Epic, тесты `/tests/tests_accept/`, `git push origin dev` после `ACCEPTED` |

## Настройка Docker GitHub MCP

Сервер `seisflow-github` в `mcp_config.json` объявляет переменную `GITHUB_TOKEN` (секрет не хранится в git):

1. Откройте страницу плагина `seisflow-team` в **Skills & Customizations** Antigravity.
2. Заполните поле **GitHub Personal Access Token** (`GITHUB_TOKEN`).
3. Включите плагин переключателем (плагины с переменными стартуют выключенными до заполнения токена).

## Защитные хуки (`hooks.json`)

Скрипт `scripts/safety_guard.py` (`PreToolUse`) механически блокирует:
- чтение/запись/листинг личного каталога `/docs` (`AGENTS.md` §1);
- прямой `git push` в `main`, `--force`/`-f`, `git reset --hard`, `git clean`, `rm -rf`, `sudo`, удаление ресурсов Docker/GitHub и `curl|sh`.
