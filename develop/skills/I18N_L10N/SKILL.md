---
name: LANG-expert
description: Интернационализация и локализация SeisFlow — RU как исходный язык, EN как второй, Qt-перевод через tr()/QTranslator и pyside6-lupdate/lrelease, перевод ошибок не-Qt процессов по error_code на стороне клиента, терминология. Загружать при любом пользовательском тексте; работает в связке с UI-style с начала разработки.
---

# LANG-expert

## Языки

- Исходный язык строк в коде — русский; второй язык — английский.
- Терминология обработки сейсмики и общепринятые константы (SEG-Y, inline, crossline, CDP, AGC) не переводятся и хранятся в глоссарии `/lang/glossary.json`.

## Qt-процессы (UI, VIEWER)

- Все видимые строки — `self.tr("...")` в `QObject` или `QCoreApplication.translate("<context>", "...")` вне них.
- Числа и даты — через `QLocale`.
- Извлечение: `pyside6-lupdate <sources> -ts lang/seisflow_en.ts lang/seisflow_ru.ts`; компиляция: `pyside6-lrelease lang/*.ts`.
- Загрузка: `QTranslator.load(QLocale(), "seisflow", "_", "<lang dir>")` + `installTranslator`. Язык выбирается в «Настройках» и применяется после перезапуска приложения.

## Не-Qt процессы (CORE, MANAGER, WORK, AI)

- Пользователю наружу уходит не текст, а `error_code` + `params` (контракт `CommandResult`/`NodeResult`).
- Каталог сообщений — `/lang/messages/<code>.json` (`ru`, `en`, плейсхолдеры `{name}`); клиент (UI, MCP) форматирует текст на языке пользователя.
- Сообщения логов и исключений пишутся на русском; идентификаторы, `error_code` и общепринятая терминология — латиницей. Логи не переводятся.

## Контракты

- Поля `title`/`description` pydantic-моделей и параметров нод — на английском; русские подписи — в каталоге `/lang/messages/params/<node_type>.json`, генерируемом скриптом из схем.
- MCP-tools получают описания на языке локали агента из того же каталога.

## Проверки

CI проверяет: нет необработанных строк в `.ts` для `ru`/`en`, каждый `error_code` из `/core/contracts/errors.py` имеет обе локализации.