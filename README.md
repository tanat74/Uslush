# Uslush — Telegram-бот для транскрипции аудио и видео

Telegram-бот принимает голосовые сообщения, видеокружки и видео, отправляет их
на распознавание на сервер GigaAM, OpenAI-совместимый сервер или Wyoming-сервер
и возвращает текст в чат.

Версия с поддержкой Wyoming/faster-whisper сохранена в [архивном теге `v1.0.0-wyoming-archive`](https://github.com/tanat74/Uslush/tree/v1.0.0-wyoming-archive).

## Возможности

- Голосовые и видеокружки принимаются без имени файла. Для аудиозаписей, видео и документов бот проверяет последнее расширение без учёта регистра: например WAV, MP3, OGG, M4A, WebM, MP4 или FLAC. Полный список — `MEDIA_EXTENSIONS` в `bot/handlers.py`. Если расширение отсутствует или не поддерживается, в личном чате бот подскажет, какой файл отправить, а в группе или канале пропустит вложение без ответа.
- Файлы больше 20 МБ отклоняются сразу: у Bot API лимит скачивания `getFile`
- Асинхронная очередь с дедупликацией: у одного пользователя в обработке не более одной задачи
- Постепенный вывод расшифровки для SSE и итоговый текст для JSON и Wyoming
- Режимы работы: **polling** (по умолчанию) и **webhook**
- Опциональный список разрешённых Telegram user ID
- Один Docker-образ и один контейнер приложения

## Архитектура

Список расширений относится к самостоятельным записям, которые могут содержать звук.
Основание — [документация входных форматов FFmpeg](https://ffmpeg.org/ffmpeg-formats.html#Demuxers).
Изображения, субтитры и плейлисты не принимаются, хотя FFmpeg умеет их читать.
Расширение разрешает попытку распознавания; результат зависит от звуковой дорожки
и декодеров в сборке FFmpeg. Команды
`ffmpeg -demuxers` и `ffmpeg -decoders` показывают доступные входные форматы и декодеры.

```text
Telegram → Handler → DeduplicationQueue → Worker → GigaAM (HTTP → SSE)
                                            ├──→ FFmpeg → OpenAI (HTTP → JSON/SSE)
                                            └──→ FFmpeg → Wyoming (TCP → Transcript)
```

GigaAM сам декодирует исходный файл. Для OpenAI и Wyoming бот запускает FFmpeg
на время обработки записи и сохраняет результат во временный файл: PCM signed
16-bit LE, 16 кГц, один канал. OpenAI получает этот PCM в контейнере WAV,
а Wyoming — порциями в `AudioChunk`. В простое FFmpeg не запущен,
соединения с ASR-серверами не удерживаются, модели работают на стороне серверов.

## Быстрый старт (Docker)

1. Создайте файл окружения и укажите токен:

```bash
cp .env.example .env
```

2. В `.env` укажите `BOT_TOKEN` и настройки выбранного сервера. Пример для режима
   GigaAM, который используется по умолчанию:

```env
BOT_TOKEN=your-telegram-bot-token
GIGAAM_BASE_URL=http://gigaam.example:8770
```

3. Загрузите образ и запустите единственный контейнер:

```bash
docker compose pull
docker compose up -d --no-build
```

Для локальной сборки:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

## Подключение GigaAM

Для отдельно запущенного `docker-gigaam-server` укажите в `.env`:

```env
GIGAAM_BASE_URL=http://host.docker.internal:8770
GIGAAM_MODEL=gigaam-v3-e2e-rnnt
```

Адрес задаётся без `/v1`. В примере сервер работает на хосте Docker Desktop.
Для удалённого сервера подставьте его DNS-имя или IP, доступный из контейнера.
Если на сервере включена авторизация, задайте `GIGAAM_API_KEY`. После изменения
конфигурации пересоздайте контейнер: `docker compose up -d`.

Бот загружает исходный файл на `POST /v1/audio/transcriptions`. Во время обработки
ответ «Распознаю…» заменяется первым сегментом, затем обновляется примерно раз в
две секунды. Длинный текст продолжается в следующем сообщении. Короткая запись
может прийти одним сегментом. При обрыве уже полученный текст сохраняется с пометкой.

## Подключение Pulsar или другого Wyoming-сервера

Для прямого TCP-подключения к Pulsar укажите в `.env`:

```env
ASR_PROVIDER=wyoming
WYOMING_HOST=192.168.88.140
WYOMING_PORT=10201
ASR_LANGUAGE=ru
ASR_TIMEOUT=300
```

Адрес и порт должны быть доступны из контейнера бота. Бот не передаёт имя
модели: сервер выбирает свою модель по умолчанию. Расшифровка приходит одним
итоговым ответом после загрузки звука.

## Подключение OpenAI-совместимого сервера

```env
ASR_PROVIDER=openai
OPENAI_BASE_URL=http://asr.example:8000/v1
OPENAI_MODEL=whisper-1
# OPENAI_API_KEY=your-api-key
# ASR_LANGUAGE=ru
# OPENAI_STREAM=true
```

Укажите API-префикс без `/audio/transcriptions`. Если указан только адрес
сервера, бот добавит `/v1`. По умолчанию ожидается JSON с полем `text`.
Включите `OPENAI_STREAM=true`, если сервер и модель поддерживают SSE для
транскрипции. Учитывайте ограничения сервера на размер загружаемого WAV:
после декодирования файл может быть больше исходной записи.

## Публикация образа в GitHub Container Registry

Workflow `.github/workflows/docker-publish.yml` запускает тесты, собирает образ
для `linux/amd64` и `linux/arm64` и публикует его как:

```text
ghcr.io/OWNER/REPOSITORY:latest
```

Для приватного пакета перед `docker compose pull` выполните:

```bash
echo YOUR_GITHUB_TOKEN | docker login ghcr.io -u YOUR_GITHUB_USER --password-stdin
```

Токену достаточно права `read:packages`. Для публичного пакета авторизация не нужна.

## Ручной запуск

Нужен Python 3.11, а для OpenAI и Wyoming — `ffmpeg` в `PATH`.
Перед запуском экспортируйте переменные из настроенного `.env` (пример для Bash):

```bash
pip install -r requirements.txt
set -a; source .env; set +a
python -m bot.main
```

## Переменные окружения

| Переменная | Обязательная | По умолчанию | Описание |
|---|---|---|---|
| `BOT_TOKEN` | Да | — | Токен Telegram-бота от BotFather |
| `ASR_PROVIDER` | Нет | `gigaam` | `gigaam`, `openai` или `wyoming` |
| `ASR_LANGUAGE` | Нет | пусто | Язык для OpenAI и Wyoming, например `ru`; пусто — выбор на стороне сервера |
| `ASR_TIMEOUT` | Нет | `300` | Для OpenAI и Wyoming: лимит в секундах отдельно на декодирование и запрос к серверу |
| `WYOMING_HOST` | При `wyoming` | — | DNS-имя или IP сервера |
| `WYOMING_PORT` | Нет | `10201` | TCP-порт Wyoming |
| `OPENAI_BASE_URL` | При `openai` | — | HTTP(S)-адрес API, например `https://api.openai.com/v1` |
| `OPENAI_MODEL` | Нет | `whisper-1` | Модель, настроенная на сервере |
| `OPENAI_API_KEY` | Нет | — | Bearer-токен сервера |
| `OPENAI_STREAM` | Нет | `false` | Запросить SSE, если сервер и модель его поддерживают |
| `GIGAAM_BASE_URL` | При `gigaam` | — | Базовый URL без `/v1` |
| `GIGAAM_MODEL` | Нет | `gigaam-v3-e2e-rnnt` | Модель, включённая на сервере |
| `GIGAAM_API_KEY` | Нет | — | Bearer-токен сервера |
| `GIGAAM_TIMEOUT` | Нет | `300` | Сетевой таймаут, в том числе ожидание очередного блока ответа, секунды |
| `ALLOWED_USER_IDS` | Нет | пусто (все) | Telegram user ID через запятую |
| `BOT_MODE` | Нет | `polling` | `polling` или `webhook` |
| `POLL_INTERVAL` | Нет | `60` | Пауза в секундах между запросами `getUpdates` |
| `WEBHOOK_URL` | При webhook | — | Публичный HTTPS URL webhook |
| `WEBHOOK_PORT` | Нет | `8443` | Локальный порт webhook-сервера |

## Webhook-режим

```env
BOT_MODE=webhook
WEBHOOK_URL=https://example.com/bot
WEBHOOK_PORT=8443
```

## Тесты

```bash
pip install -r requirements-dev.txt
pytest
```

Unit-тесты не требуют доступных ASR-серверов или Telegram.

## Структура проекта

```text
Uslush/
├── bot/
│   ├── main.py          # Точка входа
│   ├── config.py        # Конфигурация из env
│   ├── handlers.py      # Обработчики Telegram-сообщений
│   ├── queue.py         # Очередь с дедупликацией
│   ├── worker.py        # Фоновый воркер транскрипции
│   ├── asr.py           # Общий интерфейс и выбор ASR-клиента
│   ├── audio.py         # Декодирование через FFmpeg
│   ├── gigaam.py        # HTTP-клиент GigaAM, чтение SSE
│   ├── openai.py        # OpenAI-совместимый HTTP-клиент
│   └── wyoming.py       # Прямой TCP-клиент Wyoming
├── tests/               # Unit-тесты
├── Dockerfile
├── docker-compose.yml
├── docker-compose.build.yml
├── requirements.txt
├── requirements-dev.txt
└── .env.example
```

## Поведение бота

- После постановки в очередь бот показывает индикатор «печатает»
- Если новое сообщение вытесняет ещё не обработанное от того же пользователя → «Предыдущее необработанное сообщение заменено этим.»
- Пустая транскрипция → «Речь не распознана.»
- Таймаут до получения текста → «Распознавание заняло слишком много времени. Попробуйте ещё раз.»
- ASR-сервер недоступен → «Сервер распознавания недоступен. Попробуйте позже.»
- Прочая ошибка скачивания или распознавания → «Ошибка при транскрипции. Попробуйте ещё раз.»
- Пользователь не из `ALLOWED_USER_IDS` → «Доступ запрещён.»
- Текстовые и прочие сообщения игнорируются
