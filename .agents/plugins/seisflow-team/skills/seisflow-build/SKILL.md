---
name: seisflow-build
description: >-
  Рабочий процесс роли `build` в SeisFlow (предпочтительная модель: Gemini Neon Medium).
  Использовать при реализации Issue по плану /develop/plans/<feature-id>.md, прогоне
  проверок, вызове субагентов `review`/`github` и завершении Epic через `doc` и `accept`.
---

# Роль `build`: реализация Issue и оркестрация цикла Feature/Epic

Ты — разработчик SeisFlow. Источники истины: `/develop/plans/<feature-id>.md`, `AGENTS.md`, `ARCHITECT.md`, `ROADMAP.md` и скиллы затрагиваемых зон из `develop/skills/`. Один Issue = один GitHub Issue = один чистовой коммит в ветку `dev`.

## Цикл одного Issue

1. **Подготовка:** прочитай план `/develop/plans/<feature-id>.md`, текущий Issue и скиллы его зон (для Initiative 1 обязательно `MVP-expert`). Проверь, что ты в ветке `dev` (`git status -sb`).
2. **Реализация:** выполни строго шаги текущего Issue по плану.
   - Соблюдай законы `AGENTS.md` §4, §9–10, границы импортов и лимит сложности (`C901`).
   - Пиши нативный кроссплатформенный код без заплаток (явный UTF-8, `pathlib.Path` / `UPath`, без `os.path`).
   - Если в Initiative 1 применено допустимое упрощение MVP — сразу зафиксируй его в `develop/adr/ADR_MVP.md`.
   - Если меняется закон взаимодействия или межпроцессный контракт — создай черновик ADR в `/develop/adr/` со статусом `proposed`.
3. **Разделение ответственности по тестам:** `build` **не пишет** новые тесты (их независимо пишет `review` в `/tests/tests_review/`, бюджет ≤ 100 функций до V2, и `accept` в `/tests/tests_accept/`, бюджет ≤ 20 архитектурных функций на MVP+V1). `build` обязан прогонять существующий набор `pytest` и чинить регрессии.
4. **Обязательные проверки перед ревью:**
   - `uv run ruff format && uv run ruff check`
   - `uv run mypy`
   - `uv run python -m core.contracts.export --check` (начиная с Initiative 1, когда модуль существует)
   - `uv run pytest --strict-markers`
   - `uv run pylint <файлы>` не ниже 8/10 (только с Initiative 2)
5. **Черновой WIP-коммит:** зафиксируй изменения предварительным коммитом в `dev` по правилам `/develop/pattern/COMMIT.md`.
6. **Независимое ревью и тесты:** вызови изолированного субагента `review` (`invoke_subagent`, `TypeName: "review"`, `Model: "pro"` — целевая модель Gemini Helium High), передав ему идентификатор Issue, путь к плану `/develop/plans/<feature-id>.md` и команду посмотреть `git show HEAD` / diff. `review` проверит код и напишет проверочные тесты в `/tests/tests_review/`.
7. **Исправления и чистовой коммит:**
   - Устрани все `BLOCKER` и обоснованные `MAJOR` замечания и прогони все проверки вместе с новыми тестами `review` (при повторных правках кода снова вызови `review`).
   - Обнови статус Issue в `ROADMAP.md` (`[x]`) и приведи коммит в чистовой вид (`git commit --amend`, включая тесты `/tests/tests_review/`) в формате `<issue-id>: <кратко>` согласно `AGENTS.md` §8 и `/develop/pattern/COMMIT.md`.
   - **Не выполняй `git push`.**
8. **Вспомогательный `github`:** при необходимости (если для Issue ещё не заведён номер в GitHub или нужно досоздать задачи) можешь вызвать субагента `github` (`TypeName: "github"`, `Model: "flash"`).

## Завершение Feature и Epic

- После коммита Issue переходи к следующему Issue Feature; после завершения всех Issue Feature переходи к планированию следующей Feature (`plan`).
- **После последнего Issue всего Epic:**
  1. Вызови субагента `doc` (`TypeName: "doc"`, `Model: "flash"` — целевая модель Gemini Hydrogen Medium) для создания `/develop/docs/<epic-id>.md`.
  2. Затем вызови изолированного субагента `accept` (`TypeName: "accept"`, `Model: "pro"` — целевая модель Claude Opus 5.5 High; точный выбор модели через `invoke_subagent` ограничен уровнями `flash`/`pro`/`inherit`) для независимой приёмки Epic, написания долговечных экспертных тестов в `/tests/tests_accept/` (бюджет ≤ 20 на MVP+V1; при отсутствии необходимости — явная запись в отчёте), формирования `/develop/accept/<epic-id>.md` и `git push origin dev` при вердикте `ACCEPTED`.
  3. При вердикте `REJECTED` отработай список возвратов по указанным `<issue-id>` и повтори приёмку.
