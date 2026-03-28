#!/usr/bin/env python3
"""
Volume Balancer — нормализация громкости MP3/WAV треков по EBU R128 (LUFS).
"""

import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
import pyloudnorm as pyln
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
from rich.prompt import Prompt
from rich.text import Text
from rich import box

console = Console()

SUPPORTED = {".mp3", ".wav", ".flac", ".aiff", ".aif"}

PRESETS = [
    ("-9",  "Громкий мастеринг (клуб)"),
    ("-14", "Spotify / YouTube        "),
    ("-16", "Apple Music              "),
    ("-23", "EBU R128 / Вещание       "),
]

LUFS_MIN = -40.0
LUFS_MAX = -5.0


def lufs_bar(lufs: float, width: int = 20) -> Text:
    """Цветная полоска уровня громкости."""
    clamped = max(LUFS_MIN, min(LUFS_MAX, lufs))
    ratio = (clamped - LUFS_MIN) / (LUFS_MAX - LUFS_MIN)
    filled = round(ratio * width)
    bar = "█" * filled + "░" * (width - filled)

    if lufs >= -9:
        color = "bright_red"
    elif lufs >= -14:
        color = "bright_green"
    elif lufs >= -23:
        color = "yellow"
    else:
        color = "bright_black"

    t = Text()
    t.append(bar, style=color)
    return t


def read_audio(path: Path) -> tuple[np.ndarray, int]:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        ret = os.system(
            f'ffmpeg -y -loglevel error -i "{path}" -ar 48000 -ac 2 "{tmp_path}"'
        )
        if ret != 0:
            raise RuntimeError("ffmpeg не смог прочитать файл")
        data, rate = sf.read(tmp_path)
        return data, rate
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def measure_lufs(data: np.ndarray, rate: int) -> float:
    meter = pyln.Meter(rate)
    return meter.integrated_loudness(data)


def normalize_audio(data: np.ndarray, rate: int, current: float, target: float) -> np.ndarray:
    return pyln.normalize.loudness(data, current, target)


def save_audio(data: np.ndarray, rate: int, src_path: Path, dst_path: Path):
    ext = src_path.suffix.lower()
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        sf.write(tmp_path, data, rate, subtype="PCM_24")

        if ext == ".wav":
            cmd = f'ffmpeg -y -loglevel error -i "{tmp_path}" -ar {rate} -c:a pcm_s24le "{dst_path}"'
        elif ext == ".mp3":
            cmd = f'ffmpeg -y -loglevel error -i "{tmp_path}" -codec:a libmp3lame -qscale:a 0 "{dst_path}"'
        elif ext == ".flac":
            cmd = f'ffmpeg -y -loglevel error -i "{tmp_path}" -c:a flac "{dst_path}"'
        elif ext in {".aiff", ".aif"}:
            cmd = f'ffmpeg -y -loglevel error -i "{tmp_path}" -c:a pcm_s24be "{dst_path}"'
        else:
            cmd = f'ffmpeg -y -loglevel error -i "{tmp_path}" "{dst_path}"'

        if os.system(cmd) != 0:
            raise RuntimeError("ffmpeg не смог сохранить файл")
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def find_audio_files(folder: Path) -> list[Path]:
    files = []
    for ext in SUPPORTED:
        files.extend(folder.glob(f"*{ext}"))
        files.extend(folder.glob(f"*{ext.upper()}"))
    return sorted(f for f in set(files) if not f.name.startswith("."))


# ─── UI ───────────────────────────────────────────────────────────────────────

def step_analyze(files: list[Path]) -> list[tuple[Path, np.ndarray | None, int | None, float | None]]:
    results = []
    with Progress(
        SpinnerColumn(),
        TextColumn("[cyan]{task.description}"),
        BarColumn(bar_width=30),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TextColumn("[dim]{task.fields[name]}"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task("Анализ треков...", total=len(files), name="")
        for path in files:
            progress.update(task, name=path.name[:40])
            try:
                data, rate = read_audio(path)
                lufs = measure_lufs(data, rate)
                results.append((path, data, rate, lufs))
            except Exception as e:
                console.print(f"  [red]✗[/red] {path.name}: {e}")
                results.append((path, None, None, None))
            progress.advance(task)
    return results


def show_analysis_table(results: list, folder: Path):
    table = Table(
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
        border_style="dim",
        expand=False,
        padding=(0, 1),
    )
    table.add_column("Трек", style="white", no_wrap=True, max_width=45)
    table.add_column("Формат", style="dim", justify="center")
    table.add_column("LUFS", justify="right", style="bold")
    table.add_column("Уровень", justify="left", min_width=22)

    valid = 0
    for path, data, rate, lufs in results:
        ext = path.suffix.upper().lstrip(".")
        if lufs is None:
            table.add_row(path.name, ext, "[red]ОШИБКА[/red]", "")
            continue
        valid += 1
        lufs_str = f"{lufs:+.1f}"
        if lufs >= -9:
            lufs_colored = f"[bright_red]{lufs_str}[/bright_red]"
        elif lufs >= -14:
            lufs_colored = f"[bright_green]{lufs_str}[/bright_green]"
        elif lufs >= -23:
            lufs_colored = f"[yellow]{lufs_str}[/yellow]"
        else:
            lufs_colored = f"[bright_black]{lufs_str}[/bright_black]"
        table.add_row(path.name, ext, lufs_colored, lufs_bar(lufs))

    console.print()
    console.print(Panel(
        table,
        title=f"[bold]Треки в [cyan]{folder.name}[/cyan][/bold]",
        subtitle=f"[dim]Найдено: {valid}/{len(results)} треков[/dim]",
        border_style="cyan",
    ))


def ask_target() -> float:
    console.print()
    console.print("[bold]Выбери целевую громкость:[/bold]")
    console.print()

    for i, (lufs, label) in enumerate(PRESETS, 1):
        bar = lufs_bar(float(lufs), width=12)
        console.print(f"  [bold cyan]{i}[/bold cyan]  {bar}  [yellow]{lufs} LUFS[/yellow]  [dim]{label}[/dim]")

    console.print(f"  [bold cyan]5[/bold cyan]  Ввести своё значение")
    console.print()

    while True:
        choice = Prompt.ask(
            "[bold]Выбор[/bold]",
            choices=["1", "2", "3", "4", "5"],
            default="2",
        )
        if choice in ("1", "2", "3", "4"):
            return float(PRESETS[int(choice) - 1][0])

        # Свой ввод
        while True:
            raw = Prompt.ask(f"  Введи значение LUFS [{LUFS_MAX:.0f} .. {LUFS_MIN:.0f}]")
            try:
                val = float(raw)
                if LUFS_MIN <= val <= LUFS_MAX:
                    return val
                console.print(f"  [red]Вне диапазона ({LUFS_MIN} .. {LUFS_MAX})[/red]")
            except ValueError:
                console.print("  [red]Введи число, например: -14[/red]")


def ask_output(folder: Path) -> tuple[bool, Path | None]:
    console.print()
    console.print("[bold]Куда сохранить результат?[/bold]")
    console.print()
    console.print(f"  [bold cyan]1[/bold cyan]  Новая папка [green]normalized/[/green] рядом с треками")
    console.print(f"  [bold cyan]2[/bold cyan]  Перезаписать оригиналы")
    console.print(f"  [bold cyan]3[/bold cyan]  Указать свою папку")
    console.print()

    choice = Prompt.ask("[bold]Выбор[/bold]", choices=["1", "2", "3"], default="1")

    if choice == "1":
        return False, folder / "normalized"
    if choice == "2":
        confirm = Prompt.ask(
            "  [yellow]Оригиналы будут перезаписаны. Продолжить?[/yellow]",
            choices=["да", "нет"],
            default="нет",
        )
        if confirm == "да":
            return True, None
        return ask_output(folder)

    # Своя папка
    raw = Prompt.ask("  Путь к папке")
    return False, Path(raw).expanduser().resolve()


def step_normalize(results: list, target_lufs: float, inplace: bool, output: Path | None):
    valid = [(p, d, r, l) for p, d, r, l in results if d is not None]
    dst_label = "оригиналы" if inplace else str(output)

    console.print()
    console.print(Panel(
        f"[bold]Цель:[/bold] [yellow]{target_lufs:+.1f} LUFS[/yellow]   "
        f"[bold]Сохранение:[/bold] [cyan]{dst_label}[/cyan]",
        border_style="green",
    ))
    console.print()

    errors = []
    with Progress(
        SpinnerColumn(),
        TextColumn("[green]{task.description}"),
        BarColumn(bar_width=30),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TextColumn("[dim]{task.fields[name]}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Нормализация...", total=len(valid), name="")
        for path, data, rate, lufs in valid:
            progress.update(task, name=path.name[:40])
            try:
                normalized = normalize_audio(data, rate, lufs, target_lufs)
                if inplace:
                    tmp_dst = path.with_suffix(path.suffix + ".tmp")
                    save_audio(normalized, rate, path, tmp_dst)
                    tmp_dst.replace(path)
                else:
                    save_audio(normalized, rate, path, output / path.name)
            except Exception as e:
                errors.append((path.name, str(e)))
            progress.advance(task)

    console.print()
    if errors:
        for name, err in errors:
            console.print(f"  [red]✗[/red] {name}: {err}")
    console.print(f"[bold green]✓ Готово![/bold green] Обработано {len(valid) - len(errors)}/{len(valid)} треков.")
    if not inplace and output:
        console.print(f"  Папка: [cyan]{output.resolve()}[/cyan]")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(add_help=True, description="Volume Balancer — нормализация LUFS")
    parser.add_argument("folder", nargs="?", default=".", help="Папка с треками")
    args = parser.parse_args()

    folder = Path(args.folder).resolve()
    if not folder.exists():
        console.print(f"[red]Папка не найдена:[/red] {folder}")
        sys.exit(1)

    console.print()
    console.print(Panel(
        "[bold white]Volume Balancer[/bold white]\n[dim]Нормализация громкости треков по EBU R128[/dim]",
        border_style="cyan",
        padding=(0, 2),
    ))

    files = find_audio_files(folder)
    if not files:
        console.print(f"[red]Нет аудиофайлов в папке:[/red] {folder}")
        sys.exit(1)

    # 1. Анализ
    results = step_analyze(files)

    # 2. Таблица с текущей громкостью
    show_analysis_table(results, folder)

    valid = [r for r in results if r[1] is not None]
    if not valid:
        console.print("[red]Нет треков для обработки.[/red]")
        sys.exit(1)

    # 3. Выбор целевой громкости
    target_lufs = ask_target()

    # 4. Выбор куда сохранять
    inplace, output = ask_output(folder)

    # 5. Нормализация
    step_normalize(results, target_lufs, inplace, output)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[dim]Прервано.[/dim]")
        sys.exit(0)
