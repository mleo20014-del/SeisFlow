# Команда агентов OpenCode (human-in-loop)

Конфигурация: `opencode.json` (агенты, модели, общие права) + `.opencode/agents/*.md` (роли и промпты). Общий контекст всех агентов — `AGENTS.md` и `ROADMAP.md`. Дополнительный читать только при острой необходимости — `ARCHITECT.md`

Структура работ — FDD: `Initiative → Epic → Feature → Issue`, идентификатор вида `2.1.3.2`. Один Issue = один GitHub Issue = один коммит в `dev`. Слияние `dev` в `main` выполняется человеком по Epic после вердикта `ACCEPTED`.

## Роли и модели

| Агент | Режим | Модель | Зона |
|---|---|---|---|
| `plan-basic` | primary | `opencode-go/minimax-m4` | Планирование Feature (стандартное), зон связанных с визуализацией и зон без отдельного план-агента |
| `plan-critical` | primary | `opencode-go/kimi-k3.1-pro` | Планирование Feature важных зон (CORE, CONTRACTS, MANAGER, RELIABILITY, STORAGE, WORK) и связей между ними |
| `github` | subagent | `opencode-go/deepseek-v4.1-flash` | GitHub Issues: Issue ROADMAP = GitHub Issue; номера задач записываются в ROADMAP |
| `build-critical` | primary | `opencode-go/glm-5.3` | Разработка критических/важных зон |
| `build-basic` | primary | `opencode-go/deepseek-v4-pro` | Разработка важных зон, документации и связей |
| `review-critical` | subagent | `opencode-go/gpt-6-luna` | Ревью критических зон; семейство моделей отличается от `build-critical` |
| `review-basic` | subagent | `opencode-go/claude-haiku-5-5` | Ревью важных зон и связей; семейство отличается от `build-basic` |
| `doc` | subagent | `opencode-go/minimax-m3` | Документация Epic по шаблону `/develop/pattern/DOC.md` |
| `accept` | subagent | `provod/claude-opus-5.5#high` | Независимая приёмка; сильнейшая модель - гарантия качества; семейство моделей отличается от план-агентов |

## Цикл разработки

1. `plan-basic` (или `plan-critical` для важных зон) берёт одну Feature из `ROADMAP.md` → `/develop/plans/<feature-id>.md` (шаги каждого Issue, файлы, контракты, тесты, связь с ПРИЁМКОЙ). Критические противоречия — вопросом владельцу в чате на стратегическом уровне.
2. `@github` → GitHub Issue на каждый Issue Feature; номера записываются в `ROADMAP.md`.
3. `build-critical`/`build-basic` → Issue по плану → WIP коммиты → `@review-critical`/`@review-basic` на diff → финальный подтверждённый ревью коммит переписывается в чистовой вариант `git commit --amend` или заново написанный в `dev`. Следующий Issue — после коммита предыдущего Issue.
4. `@doc` после последнего Issue Epic → `/develop/docs/<epic-id>.md`, при необходимости ADR.
5. Независимая приёмка: субагент `accept` в новой сессии без контекста проверяет результат по фактическому коду и `/develop/docs/<epic-id>.md`, пишет несколько **своих** независимых теста. Если вердикт - `ACCEPTED`, то делает `git push origin dev`.
6. Владелец проверяет самостоятельно после `ACCEPTED` агента `accept`, только после зелёного CI и `ACCEPTED` делает вручную слияние в `main` по Epic. Закрывает открытые и решённые Issues на Github.

## Права (human-in-loop)

- `git push origin main` запрещён всем агентам. `git push origin dev` разрешён только агенту `accept` после вердикта `ACCEPTED`.
- `review` не правит файлы; `doc` не запускает команды, кроме чтения git; `accept` запускает только проверки приёмки.
- `sudo`, `rm -rf`, `git reset --hard`, `git clean` запрещены.
- `uv run` ограничен: `pytest`, `ruff`, `mypy`, `pylint`, `python -m core.contracts.export`, `python lang/update_translations.py`; остальное — с запросом.
