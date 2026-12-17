# Команда разработки SeisFlow в Antigravity

Команда работает по FDD-циклу из `AGENTS.md` §8 и `ROADMAP.md` в составе 6 стандартных ролей (без деления на `critical` и `basic`): `plan`, `build`, `review`, `github`, `doc`, `accept`.

## Порядок работы

1. **`plan` (основной чат, скилл `seisflow-plan`)** — берёт первую незавершённую Feature из `ROADMAP.md`, согласует план с владельцем и сохраняет `/develop/plans/<feature-id>.md`. После утверждения плана вызывает субагента `github` для создания GitHub Issues и записи их номеров в `ROADMAP.md`.
2. **`build` (основной чат, скилл `seisflow-build`)** — реализует Issue за Issue по `/develop/plans/<feature-id>.md`, пишет тесты в `/tests/tests_build/`, запускает обязательные проверки, делает черновой коммит в `dev` и вызывает изолированного субагента `review` на diff. При необходимости `build` также может вызывать вспомогательного субагента `github`. После исправления замечаний `review` оформляет чистовой коммит Issue в `dev` и переходит к следующему Issue, затем к следующей Feature.
3. **`doc` (изолированный субагент)** — вызывается после последнего Issue Epic; пишет `/develop/docs/<epic-id>.md` по `/develop/pattern/DOC.md` и предлагает/обновляет ADR в `/develop/adr/`.
4. **`accept` (изолированный субагент)** — вызывается после `doc`; проводит независимую приёмку Epic по разделу `ПРИЁМКА` в `ROADMAP.md`, пишет тесты в `/tests/tests_accept/` и отчёт `/develop/accept/<epic-id>.md`. Только `accept` имеет право выполнять `git push origin dev` (и только после вердикта `ACCEPTED`).

## Рекомендуемые модели и маппинг `invoke_subagent`

| Роль | Режим | Предпочтительная модель | Параметр `Model` при вызове `invoke_subagent` |
| --- | --- | --- | --- |
| `plan` | Основной чат | Claude Opus 5.5 (High) | выбирается владельцем в UI |
| `build` | Основной чат | Claude Sonnet 5.5 (High) | выбирается владельцем в UI |
| `review` | Субагент (read-only) | Gemini 4 Neon (Medium) | `pro` |
| `accept` | Субагент (write + push `dev`) | Gemini 4 Neon (High) | `pro` |
| `doc` | Субагент (docs/adr) | Gemini 4 Hydrogen | `flash` |
| `github` | Субагент (GitHub MCP + `ROADMAP.md`) | Gemini 4 Hydrogen | `flash` |

## Ограничения

- Прямой `git push` в `main` запрещён всем агентам. `git push origin dev` разрешён только `accept` после `ACCEPTED`.
- Доступ в `/docs` (личные материалы владельца) запрещён и блокируется хуком `safety_guard.py`.
- Доменные скиллы подключены через `.agents/skills.json` (`develop/skills/`) — загружай скилл каждой затрагиваемой зоны перед работой.
