"""Acordes por cima da sílaba certa no Word.

No texto (e no Cifra Club) os acordes alinham-se com espaços, numa letra de largura fixa. No Word a letra é
Calibri, em que cada letra tem a sua largura, e os espaços deixam de bater certo. Por isso medimos a letra
com a fonte Carlito (as mesmas medidas que a Calibri) e pomos cada acorde numa tabulação no sítio exato.
"""
from __future__ import annotations

import functools
import re

FONT_FILES = (
    "/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf",
    "/usr/share/fonts/crosextra/Carlito-Regular.ttf",
    "C:/Windows/Fonts/calibri.ttf",
)
MEASURE_SIZE = 200  # medir em ponto grande dá mais precisão; depois escala-se


@functools.lru_cache(maxsize=1)
def _font():
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    for path in FONT_FILES:
        try:
            return ImageFont.truetype(path, MEASURE_SIZE)
        except OSError:
            continue
    return None


def available() -> bool:
    return _font() is not None


@functools.lru_cache(maxsize=1)
def _note_font():
    """Negrito e itálico, a letra das indicações a roxo."""
    from PIL import ImageFont
    for path in FONT_FILES:
        try:
            return ImageFont.truetype(path.replace("Regular", "BoldItalic").replace("calibri.", "calibriz."), MEASURE_SIZE)
        except OSError:
            continue
    return _font()


def note_width(text: str, size: float) -> float:
    """Largura de uma indicação a roxo, em pontos."""
    return _note_font().getlength(text) * size / MEASURE_SIZE


def text_width(text: str, size: float) -> float:
    """Largura do texto em pontos, na Calibri com este tamanho."""
    return _font().getlength(text) * size / MEASURE_SIZE


def chord_positions(chords: str, lyric: str, size: float) -> list[tuple[float, str]] | None:
    """"  A     E/G#" sobre "Eu sei que o teu" -> [(posição em pt, "A"), (posição, "E/G#")].

    None quando não dá para alinhar (sem fonte, tabs ou compassos já escritos).
    """
    if not available() or "\t" in chords or "|" in chords or not chords.strip():
        return None
    space = text_width(" ", size)
    positions = []
    end = 0.0
    for found in re.finditer(r"\S+", chords):
        column, chord = found.start(), found.group(0)
        if column <= len(lyric):
            x = text_width(lyric[:column], size)
        else:
            x = text_width(lyric, size) + (column - len(lyric)) * space
        x = max(x, end + (space if positions else 0))  # nunca por cima do acorde anterior
        positions.append((round(x, 1), chord))
        end = x + text_width(chord, size)
    return positions


def spaces_from_positions(parts: list[tuple[float, str]], lyric: str, size: float) -> str:
    """O contrário: acordes em tabulações do Word -> texto com espaços, alinhado com a letra."""
    if not available():
        return "  ".join(chord for _, chord in parts)
    out = ""
    for x, chord in parts:
        column = 0
        while column < len(lyric) and text_width(lyric[:column + 1], size) <= x + 0.5:
            column += 1
        if column >= len(lyric):
            column = len(lyric) + max(0, round((x - text_width(lyric, size)) / text_width(" ", size)))
        column = max(column, len(out) + (1 if out else 0))
        out += " " * (column - len(out)) + chord
    return out
