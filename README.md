# Volume Balancer

Нормализация громкости MP3/WAV треков до единого уровня по стандарту EBU R128 (LUFS).

## Требования

- Python 3.10+
- ffmpeg

### Установка ffmpeg (если не установлен)

```bash
brew install ffmpeg
```

## Установка

```bash
pip3 install -r requirements.txt
```

## Запуск

```bash
python3 normalize.py /путь/к/папке/с/треками
```

Программа проведёт через три шага:

1. **Анализ** — измеряет текущую громкость каждого трека
2. **Выбор цели** — предлагает пресеты или ввод своего значения
3. **Сохранение** — нормализует и сохраняет треки

## Пресеты громкости

| LUFS | Платформа |
|------|-----------|
| -9   | Громкий мастеринг (клуб) |
| -14  | Spotify, YouTube |
| -16  | Apple Music |
| -23  | EBU R128, вещание |

## Форматы

MP3, WAV, FLAC, AIFF

## Примеры

```bash
# Интерактивный режим (рекомендуется)
python3 normalize.py ~/Music/playlist

# Сразу указать цель и папку назначения
python3 normalize.py ~/Music/playlist --target -14 --output ~/Music/ready

# Перезаписать оригиналы
python3 normalize.py ~/Music/playlist --target -14 --inplace

# Только анализ без изменений
python3 normalize.py ~/Music/playlist --dry-run
```

По умолчанию нормализованные треки сохраняются в подпапку `normalized/` рядом с оригиналами.
