# ДипломатAI — Контекст проекта

> Этот файл — полный контекст разработки MVP. При работе с Claude Code ссылайся на него.
> Спецификация проекта: `Claude_Code_Prompt_MVP.md`

---

## Что такое проект

Telegram-бот «ДипломатAI» — AI-тренажёр переговоров и навыков продаж.
Пользователь ведёт текстовый или голосовой диалог с AI, который играет роль клиента/партнёра/инвестора.
После диалога AI выдаёт структурированный разбор (оценка 1–10, сильные стороны, зоны роста, рекомендации, конкретные ошибочные моменты).

**Целевая аудитория:** менеджеры по продажам, предприниматели, фрилансеры, HR.

---

## Технический стек

| Слой | Технология |
|---|---|
| Язык | Python 3.11 |
| Telegram | aiogram 3.13.1 |
| LLM | Groq (текущий) / OpenAI / Anthropic / Gemini |
| STT | Groq Whisper (`whisper-large-v3`) |
| TTS | OpenAI TTS (`tts-1`) — голоса по персонажам |
| БД | PostgreSQL 16 + SQLAlchemy 2.0 async + asyncpg 0.30.0 |
| Миграции | Alembic 1.14.0 |
| Кэш / FSM storage | Redis 7 |
| Конфигурация | pydantic-settings 2.6.1 / pydantic 2.9.2 |
| Логирование | structlog 24.4.0 (JSON-формат) |
| Retry | tenacity 9.0.0 (3 попытки, exponential backoff) |
| HTTP | httpx 0.27.2 (pinned — 0.28+ несовместим с openai 1.54.4) |
| Docker | docker-compose: bot + PostgreSQL + Redis |
| Тесты | pytest 8.3.3 + pytest-asyncio 0.24.0 |

---

## Текущее состояние (работает в Docker на локальной машине)

```
✅ Контейнеры: ai-db-1 (healthy), ai-redis-1 (healthy), ai-bot-1 (running)
✅ Миграции применены (0001_initial + 0002_add_streak — применена через SQL напрямую)
✅ Бот отвечает на сообщения
✅ LLM: Groq + llama-3.3-70b-versatile
✅ STT: Groq Whisper
✅ TTS: OpenAI tts-1 (ключ настроен, голос по персонажу)
✅ Health endpoint: http://localhost:9090/health
✅ 28 тестов — все зелёные
```

---

## Архитектура

```
diplomat_ai/
├── bot/
│   ├── handlers/
│   │   ├── __init__.py         # create_main_router()
│   │   ├── start.py            # /start, онбординг (имя → роль → меню), menu:back
│   │   ├── scenario.py         # выбор сценария, брифинг+tip, старт диалога, ai_starts_first
│   │   ├── dialog.py           # streaming, voice, завершение, rate limit handling
│   │   ├── feedback.py         # разбор: _format_feedback, key_mistakes, streak line
│   │   └── profile.py          # профиль, статистика со стриком, история
│   ├── keyboards/
│   │   ├── main_menu.py        # history_list_keyboard, history_detail_keyboard
│   │   ├── onboarding.py       # выбор роли (5 кнопок)
│   │   ├── scenarios.py        # список сценариев + брифинг
│   │   └── dialog.py           # end_dialog_keyboard, feedback_keyboard
│   ├── middlewares/
│   │   ├── auth.py
│   │   ├── rate_limit.py
│   │   └── error_handler.py
│   └── states/states.py
├── core/
│   ├── models/scenario.py      # Scenario: id, name, tip, user_context, ai_starts_first, ...
│   └── services/
│       ├── user_service.py     # get_stats возвращает streak
│       ├── dialog_service.py   # stream_ai_response, stream_ai_opening
│       ├── feedback_service.py # key_mistakes в JSON, _repair_json, max_tokens=4096
│       └── scenario_loader.py  # читает tip, user_context, ai_starts_first
├── infrastructure/
│   ├── llm/
│   │   ├── base.py
│   │   ├── openai_provider.py  # RateLimitError поднимается сразу (без retry)
│   │   ├── anthropic_provider.py
│   │   ├── gemini_provider.py
│   │   └── factory.py
│   ├── database/
│   │   ├── models.py           # User: +streak (int), +last_activity_date (Date)
│   │   ├── session.py
│   │   ├── repositories/
│   │   │   ├── user_repo.py    # +update_streak()
│   │   │   ├── dialog_repo.py
│   │   │   └── message_repo.py
│   │   └── migrations/versions/
│   │       ├── 0001_initial.py
│   │       └── 0002_add_streak.py  # streak + last_activity_date (применена через SQL)
│   ├── voice/
│   │   ├── stt.py              # Groq Whisper transcribe_audio()
│   │   └── tts.py              # OpenAI tts-1, голос по scenario_id
│   └── cache/redis_cache.py
├── config/
│   ├── settings.py             # +openai_tts_api_key
│   └── logging.py
└── prompts/
    ├── feedback_prompt.yaml    # +key_mistakes блок, max_tokens=4096
    └── scenarios/
        ├── cold_call.yaml          # medium, ai_starts_first=true, tip добавлен
        ├── objection_handling.yaml # easy, tip добавлен
        ├── price_negotiation.yaml  # hard, tip добавлен
        ├── hr_interview.yaml       # medium, ai_starts_first=true, tip добавлен
        └── investor_pitch.yaml     # hard, tip добавлен
```

---

## LLM-провайдеры

### Текущий: Groq
```env
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile
```
- Бесплатный лимит: **100 000 токенов/день**. При активном тестировании заканчивается за несколько часов.
- При превышении — `openai.RateLimitError` → показывает friendly сообщение с временем до сброса.
- Groq реализован через `OpenAIProvider` с `base_url="https://api.groq.com/openai/v1"`.

### TTS: OpenAI
```env
OPENAI_TTS_API_KEY=sk-proj-...  # отдельный ключ, не обязательно тот же что OPENAI_API_KEY
```
- Модель: `tts-1`, цена: **$15/1M символов ≈ $0.015/диалог**
- $5 хватает на ~330 голосовых диалогов
- Голоса по персонажам (в `tts.py`):
  - `cold_call` → `echo`
  - `hr_interview` → `fable`
  - `investor_pitch` → `onyx`
  - `price_negotiation` → `onyx`
  - `objection_handling` → `nova`

### STT: Groq Whisper
- Модель: `whisper-large-v3`
- Prompt для снижения галлюцинаций: `"Деловой разговор, переговоры, продажи..."`

---

## Переменные окружения (.env — полный список)

```env
# Telegram
BOT_TOKEN=...

# LLM
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini
OPENAI_TTS_API_KEY=sk-proj-...   # ← OpenAI TTS, настроен
ANTHROPIC_API_KEY=...
ANTHROPIC_MODEL=claude-sonnet-4-20250514
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.0-flash

# БД (в Docker подставляются автоматически через docker-compose.yml)
DATABASE_URL=postgresql+asyncpg://diplomat:diplomat@localhost:5432/diplomat_ai
REDIS_URL=redis://localhost:6379/0

# Лимиты
MAX_MESSAGE_LENGTH=2000
MAX_TURNS_PER_DIALOG=15
RATE_LIMIT_PER_MINUTE=30
LLM_TIMEOUT_SECONDS=30
LLM_MAX_RETRIES=3
STREAMING_UPDATE_INTERVAL=0.7
STREAMING_MIN_TOKENS=15

# Мониторинг
ADMIN_TELEGRAM_ID=0
HEALTH_PORT=9090

# Webhook (оставить пустым = polling)
# WEBHOOK_URL=https://yourdomain.com
# WEBHOOK_SECRET=random_string
# WEBHOOK_PORT=8080
```

---

## БД — схема

### `users`
`id` (BigInt PK = TG user_id), `username`, `full_name`, `role` (Enum), `created_at`, `updated_at`, `is_active`, `dialogs_count`, `average_score`, **`streak`** (int, default 0), **`last_activity_date`** (Date, nullable)

### `dialogs`
`id` (UUID PK), `user_id` (FK), `scenario_id`, `started_at`, `finished_at`, `status` (in_progress/completed/abandoned), `messages_count`, `score`, `feedback_json` (JSONB)

### `messages`
`id` (UUID PK), `dialog_id` (FK), `role` (user/assistant/system), `content`, `created_at`, `turn_number`

**system prompt хранится как turn_number=0, role=system.**

### Стрик-логика (UserRepository.update_streak)
- Вызывается в `FeedbackService.generate_and_save` при завершении диалога
- `last == today` → streak не меняется (уже считали сегодня)
- `last == yesterday` → streak += 1
- `last` старше или None → streak = 1
- Результат пробрасывается в feedback dict как `_streak`

---

## Ключевые фичи (реализованы)

### Голосовой режим
- Автоматический: голосовое → голосовой ответ; текст → текстовый ответ
- STT: `infrastructure/voice/stt.py` → Groq Whisper
- TTS: `infrastructure/voice/tts.py` → OpenAI `tts-1`, голос подбирается по `scenario_id`
- Транскрипция показывается: `🎙 текст`
- TTS fallback: если синтез не удался → ответ текстом

### AI начинает первым (`ai_starts_first`)
- Поле `ai_starts_first: bool` в `Scenario` dataclass и YAML
- Включено для: `cold_call` (клиент берёт трубку) и `hr_interview` (кандидат здоровается)
- `DialogService.stream_ai_opening()` — генерирует первую реплику без user-сообщения; скрытый тригер `(Начни диалог...)` не сохраняется в БД
- `dialog.py.stream_opening_to_chat()` — стримит opening в чат
- Вызов в `handle_scenario_start` после отправки "Диалог начат!"

### Ежедневный стрик
- Столбцы `streak`, `last_activity_date` добавлены в `users` через SQL (миграция 0002)
- Обновляется при каждом завершённом диалоге
- В профиле: `🔥 Стрик: 3 дня`
- После диалога: `🔥 Стрик: 3 дня подряд! Так держать!`

### Совет перед диалогом
- Поле `tip: str` в YAML-сценарии и `Scenario` dataclass
- Показывается в брифинге: `💡 Совет перед стартом: ...`
- Конкретная тактика для данного сценария, например для cold_call: "Первые 10 секунд решают всё. Начни с вопроса о боли..."

### Конкретный разбор ошибок (`key_mistakes`)
- В `feedback_prompt.yaml` добавлен блок `key_mistakes` в JSON-схему
- Формат: `{user_said, problem, better}` — цитата → что не так → готовая альтернативная фраза
- Рендерится в `_format_feedback()`:
  ```
  🔬 Разбор по моментам:
  ❌ Вы сказали: «...»
  ⚠️ что не так
  ✅ Лучше: «...»
  ```

### История прогресса
- Кликабельные кнопки диалогов в `/history`
- `history:view:{uuid}` → показывает сохранённый `feedback_json`
- В профиле — тренд оценок: `4.0 → 5.5 → 7.0 📈`

### UX навигации (исправлено)
- `handle_scenario_start` теперь: убирает клавиатуру у брифинга → отправляет **новое** сообщение внизу чата (не редактирует старое) → с кнопкой "Завершить диалог"
- `menu:back` и `menu:train` теперь abandon-ят активный диалог в БД перед навигацией
- Старые сообщения с кнопками больше не путают пользователя

---

## Фидбек-сервис

- `max_tokens=4096` (было 2048 — обрезало длинные диалоги)
- `_repair_json()` — чинит обрезанный JSON, балансируя скобки
- Скор пробрасывается в dict как `_streak` (не сохраняется в БД, только для отображения)
- Скейл оценок: 1-2 провал, 3-4 слабо, 5 посредственно, 6-7 хорошо, 8-9 сильно, 10 эталон

---

## Обработка ошибок LLM

| Ошибка | Поведение |
|---|---|
| `asyncio.TimeoutError` | "⏱ ИИ не успел ответить..." |
| `openai.RateLimitError` (429) | "⏳ Исчерпан дневной лимит. Попробуйте через X минут" — время парсится из сообщения ошибки |
| Прочие Exception | "Произошла ошибка. Попробуйте ещё раз." |
| JSON parse error в фидбеке | `_repair_json()` → если не помогло → fallback с оценкой 5.0 |

---

## Docker

```bash
# Полная пересборка (при изменении кода)
docker compose up -d --build

# Только пересоздать бота (при изменении .env)
docker compose up -d bot

# Миграции через alembic
docker compose exec bot alembic upgrade head

# Миграции через SQL напрямую (если alembic не настроен в контейнере)
docker compose exec db psql -U diplomat -d diplomat_ai -c "ALTER TABLE ..."

# Логи
docker compose logs bot -f
```

### Порты
| Порт хоста | Порт контейнера | Назначение |
|---|---|---|
| 9090 | 9090 | Health check (`/health`) |
| 8443 | 8080 | Webhook (не используется пока нет домена) |

### Docker Compose credentials
- PostgreSQL user: `diplomat`, password: `diplomat`, db: `diplomat_ai`

---

## Известные проблемы и решения

| Проблема | Решение |
|---|---|
| `aiogram 3.13.1` требует `pydantic<2.10` | Используем `pydantic==2.9.2` |
| `openai 1.54.4` + `httpx>=0.28` → `proxies` error | Пинним `httpx==0.27.2` |
| LLaMA генерирует CJK-символы | `_CJK_RE.sub("", chunk)` в `dialog_service.py` |
| Gemini free tier: `limit: 0` | Используем Groq |
| `docker compose restart` не перечитывает `.env` | Использовать `docker compose up -d bot` |
| edge-tts → 403 из Docker | Заменили на OpenAI TTS |
| Whisper галлюцинирует на коротких клипах | `prompt=` в API-запросе, говорить от 3+ сек |
| Groq 100k токенов/день заканчивается | Friendly сообщение с таймером; рекомендуется Groq Dev tier (500k/день, бесплатно) |
| Feedback JSON обрезается при длинных диалогах | max_tokens=4096 + _repair_json() |

---

## Что не сделано (технический долг)

- [ ] Деплой на реальный VPS (VDSka.ru IP 217.177.44.251, SSH не настроен — нужно через VNC включить PasswordAuthentication или обратиться в поддержку)
- [ ] Webhook с доменом (сейчас polling)
- [ ] Подписка / монетизация
- [ ] Уровни сложности в выборе сценария
- [ ] Adaptive difficulty — AI подстраивает жёсткость под оценки пользователя
- [ ] Наполнение новыми сценариями (переговоры о повышении зарплаты, конфликт с коллегой)
- [ ] Anthropic streaming — протестировать отдельно
