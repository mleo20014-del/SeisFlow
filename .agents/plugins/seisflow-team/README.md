# SeisFlow Dev Team (Antigravity Plugin)

Плагин команды разработки SeisFlow для Antigravity 2.0. Автоматически обнаруживается из `.agents/plugins/seisflow-team/` при открытии репозитория; доменные скиллы проекта подключаются через `.agents/skills.json` (`develop/skills/`).

## Состав команды (6 ролей)

| Роль | Где работает | Предпочтительная модель | Назначение |
| --- | --- | --- | --- |
| `plan` | Основной чат (`seisflow-plan`) | Gemini Neon (High) (`pro`) | Планирование Feature из `ROADMAP.md` в `/develop/plans/<feature-id>.md` |
| `build` | Основной чат (`seisflow-build`) | Gemini Neon (Medium) (`pro`) | Реализация Issue, проверки, исправление замечаний `review`, коммиты в `dev` |
| `review` | Субагент `review` | Gemini Helium (High) (`pro`) | Изолированное ревью diff + полезные тесты в `/tests/tests_review/` (≤ 100 до V2) |
| `github` | Субагент `github` (MCP) | Gemini Hydrogen (Medium) (`flash`) | Создание GitHub Issues через `github-mcp-server` и запись `(#N)` в `ROADMAP.md` |
| `doc` | Субагент `doc` | Gemini Hydrogen (Medium) (`flash`) | Документация Epic в `/develop/docs/<epic-id>.md` и ADR |
| `accept` | Субагент `accept` | Claude Opus 5.5 (High) (`pro`, без гарантии конкретной модели) | Независимая приёмка Epic, экспертные тесты `/tests/tests_accept/` (≤ 20 на MVP+V1), `git push origin dev` после `ACCEPTED` |

## Подключение GitHub MCP

Субагент `github` использует глобально подключённый в Antigravity сервер `github-mcp-server` (`~/.gemini/config/mcp_config.json`, образ `ghcr.io/github/github-mcp-server`). Дублирующий `mcp_config.json` внутри плагина не используется, чтобы плагин `seisflow-team` был включён автоматически при открытии репозитория.

## Защитные хуки (`hooks.json`)

Скрипт `scripts/safety_guard.py` (`PreToolUse`) механически блокирует:
- чтение/запись/листинг личного каталога `/docs` (`AGENTS.md` §1);
- прямой `git push` в `main`, `--force`/`-f`, `git reset --hard`, `git clean`, `rm -rf`, `sudo`, удаление ресурсов Docker/GitHub и `curl|sh`.
