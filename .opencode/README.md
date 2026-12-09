# Команда агентов OpenCode (human-in-loop)

Конфигурация: `opencode.json` (агенты, модели, общие права) + `.opencode/agents/*.md` (роли и промпты). Общий контекст всех агентов — `AGENTS.md` и `ROADMAP.md`.

Структура работ — FDD: `Initiative → Epic → Feature → Issue`, идентификатор вида `2.1.3.2`. Один Issue = один GitHub Issue = один коммит в `dev`. Слияние `dev` в `main` выполняется по Epic после вердикта `ACCEPTED`.

## Роли и модели

| Агент | Режим | Модель | Зона |
|---|---|---|---|
| `plan-basic` | primary | `opencode-go/glm-5.3` | Планирование Feature: критические зоны (CORE, CONTRACTS, MANAGER, RELIABILITY, STORAGE, WORK) и зоны без отдельного план-агента |
| `plan-view` | primary | `opencode-go/gemini-4-argon` | Планирование Feature визуальных зон (UI, VIEWER) и утилит |
| `github` | subagent | `mage_ai/qwen3.8-flash-next:ud-q6_k_xl-vision` | GitHub Issues: Issue ROADMAP = GitHub Issue; номера задач записываются в ROADMAP |
| `build-critical` | primary | `provod/claude-sonnet-5.5` | Разработка критических зон |
| `build-basic` | primary | `opencode-go/minimax-m3` | Разработка визуальных зон, документации и утилит |
| `review-critical` | subagent | `opencode-go/gpt-6-luna` | Ревью критических зон; семейство моделей отличается от `build-critical` |
| `review-basic` | subagent | `mage_ai/qwen3.8-flash-next:ud-q6_k_xl-vision` | Ревью визуальных зон и утилит; семейство отличается от `build-basic` |
| `doc` | subagent | `mage_ai/qwen3.8-flash-next:ud-q6_k_xl-vision` | Документация Epic по шаблону `/develop/pattern/DOC.md` |
| `accept` | primary | `opencode-go/gpt-6-luna` | Независимая приёмка; семейство моделей отличается от план-агентов (`glm-5.3`, `gemini-4-argon`) |

## Цикл разработки

1. `plan-basic` (или `plan-view` для визуальных зон) берёт одну Feature из `ROADMAP.md` → `/develop/plans/<feature-id>.md` (шаги каждого Issue, файлы, контракты, тесты, связь с ПРИЁМКОЙ). Критические противоречия — вопросом владельцу в чате на стратегическом уровне.
2. `@github` → GitHub Issue на каждый Issue Feature; номера записываются в `ROADMAP.md`.
3. `build-critical`/`build-basic` → Issue по плану → `@review-critical`/`@review-basic` на diff → коммит в `dev` формата `<issue-id>: <кратко>`. Следующий Issue — после коммита предыдущего.
4. `@doc` после последнего Issue Epic → `/develop/docs/<epic-id>.md`, при необходимости ADR.
5. Независимая приёмка: `accept` в новой сессии без контекста → `/develop/acceptance/<epic-id>.md` → вердикт `ACCEPTED` / `REJECTED`.
6. Владелец запускает CI и `git push origin dev`; после зелёного CI — слияние в `main` по Epic.

## Права (human-in-loop)

- `git push` запрещён всем агентам; `git commit` у build-агентов — с подтверждением.
- `review` не правит файлы; `doc` не запускает команды, кроме чтения git; `accept` запускает только проверки приёмки.
- `sudo`, `rm -rf`, `git reset --hard`, `git clean` запрещены.
- `uv run` ограничен: `pytest`, `ruff`, `mypy`, `pylint`, `python -m core.contracts.export`, `python lang/update_translations.py`; остальное — с запросом.
