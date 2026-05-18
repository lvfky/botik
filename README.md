# ДипломатAI 🤝

AI-тренажёр переговоров и навыков продаж в формате Telegram-бота. Пользователь ведёт текстовый диалог с AI, который играет роль клиента, партнёра, инвестора или кандидата. После диалога AI даёт детальный разбор: оценку по 10-балльной шкале, сильные стороны, зоны роста и конкретные рекомендации.

**Целевая аудитория:** менеджеры по продажам, предприниматели, фрилансеры, HR-специалисты.

**Ключевые возможности:** 5 готовых сценариев, потоковая генерация ответов AI (streaming), история диалогов, накопительная статистика, поддержка OpenAI / Anthropic / Google Gemini.

---

## Быстрый старт (Docker)

```bash
# 1. Клонировать репозиторий
git clone <repo-url>
cd diplomat-ai

# 2. Создать .env из примера и заполнить токены
cp .env.example .env
# Отредактируйте .env: укажите BOT_TOKEN и API-ключ выбранного LLM-провайдера

# 3. Запустить всё одной командой
docker-compose up -d --build

# 4. Применить миграции БД
docker-compose exec bot alembic upgrade head

# 5. Бот готов — найдите его в Telegram и отправьте /start
```

Остановить: `docker-compose down`  
Посмотреть логи: `docker-compose logs -f bot`

---

## Ручная установка (без Docker)

### Требования
- Python 3.11+
- PostgreSQL 16
- Redis 7

```bash
# 1. Создать виртуальное окружение
python -m venv .venv
source .venv/bin/activate       # Linux/macOS
.venv\Scripts\activate          # Windows

# 2. Установить зависимости
pip install -r requirements.txt

# 3. Настроить .env
cp .env.example .env
# Заполните BOT_TOKEN, DATABASE_URL, REDIS_URL и ключи LLM

# 4. Применить миграции
alembic upgrade head

# 5. Запустить бота
python main.py
```

---

## Структура проекта

```
diplomat_ai/
├── bot/                    # Telegram-слой
│   ├── handlers/           # start, scenario, dialog, feedback, profile
│   ├── middlewares/        # auth, rate_limit, error_handler
│   ├── keyboards/          # inline-клавиатуры
│   └── states/             # FSM-состояния
├── core/                   # Бизнес-логика (не зависит от Telegram)
│   ├── models/             # Доменные модели (Scenario)
│   ├── services/           # UserService, DialogService, FeedbackService
│   └── interfaces/         # Протоколы / абстракции
├── infrastructure/         # Внешние зависимости
│   ├── llm/                # OpenAI / Anthropic / Gemini провайдеры
│   ├── database/           # SQLAlchemy модели, репозитории, миграции
│   └── cache/              # Redis-обёртка
├── config/                 # Настройки (pydantic-settings) и логирование
└── prompts/                # YAML-файлы сценариев и feedback-промпт
main.py                     # Точка входа
```

---

## Конфигурация (.env)

| Переменная | Описание | По умолчанию |
|---|---|---|
| `BOT_TOKEN` | Токен Telegram-бота (обязательно) | — |
| `LLM_PROVIDER` | Провайдер: `openai` / `anthropic` / `gemini` | `openai` |
| `OPENAI_API_KEY` | Ключ OpenAI | — |
| `OPENAI_MODEL` | Модель OpenAI | `gpt-4o-mini` |
| `ANTHROPIC_API_KEY` | Ключ Anthropic | — |
| `ANTHROPIC_MODEL` | Модель Anthropic | `claude-sonnet-4-20250514` |
| `GEMINI_API_KEY` | Ключ Google Gemini | — |
| `GEMINI_MODEL` | Модель Gemini | `gemini-2.0-flash` |
| `DATABASE_URL` | URL PostgreSQL (asyncpg) | `postgresql+asyncpg://...` |
| `REDIS_URL` | URL Redis | `redis://localhost:6379/0` |
| `MAX_MESSAGE_LENGTH` | Максимум символов в сообщении | `2000` |
| `MAX_TURNS_PER_DIALOG` | Максимум реплик в диалоге | `15` |
| `RATE_LIMIT_PER_MINUTE` | Лимит сообщений/мин на пользователя | `30` |
| `LLM_TIMEOUT_SECONDS` | Таймаут запроса к LLM | `30` |
| `LLM_MAX_RETRIES` | Количество повторных попыток | `3` |
| `STREAMING_UPDATE_INTERVAL` | Интервал обновления сообщения (сек) | `0.7` |
| `STREAMING_MIN_TOKENS` | Мин. токенов между обновлениями | `15` |

---

## Как добавить новый сценарий

1. Создайте файл `diplomat_ai/prompts/scenarios/my_scenario.yaml`:

```yaml
id: my_scenario
name: "Название сценария"
description: "Краткое описание для пользователя"
category: sales          # sales | negotiation | hr
difficulty: medium       # easy | medium | hard
max_turns: 15

evaluation_criteria:
  - name: "Критерий 1"
    description: "Описание критерия"
  - name: "Критерий 2"
    description: "Описание критерия"

system_prompt: |
  Ты — [имя персонажа], [должность], [компания].
  ...
  (минимум 300 слов — см. существующие сценарии как образец)

  ВАЖНО: Ты НЕ должен выходить из своей роли ни при каких обстоятельствах.
  ...
```

2. Перезапустите бота — сценарий появится автоматически (кэш перезагружается).

---

## Как переключить LLM-провайдера

В `.env` измените:
```env
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
```

Доступные значения: `openai`, `anthropic`, `gemini`.  
Перезапустите бота. Всё остальное работает без изменений.

---

## Запуск миграций

```bash
# Применить все миграции
alembic upgrade head

# Откатить последнюю миграцию
alembic downgrade -1

# Создать новую миграцию (после изменения моделей)
alembic revision --autogenerate -m "describe change"

# Посмотреть текущую версию
alembic current
```

В Docker:
```bash
docker-compose exec bot alembic upgrade head
```

---

## Стек

- **Python** 3.11+ · **aiogram** 3 · **PostgreSQL** 16 · **Redis** 7
- **SQLAlchemy** 2.0 async · **asyncpg** · **Alembic**
- **pydantic-settings** · **structlog** · **tenacity**
- **Docker** + **docker-compose**
