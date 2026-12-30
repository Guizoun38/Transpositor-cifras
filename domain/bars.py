"""Compassos escritos com | e /: quantas posições têm e quando se contam em colcheias.

Cada acorde e cada / é uma posição. Em 4/4, um compasso com 4 posições conta-se em tempos (| F / G / |) e um
com 8 conta-se em colcheias, 1 & 2 & 3 & 4 & (| C // F // G / |: C no 1, F no "e" do 2, G no 4).
Em 3/4 e 6/8 o normal são 3 posições (| A // |) e com 6 conta-se 1 & 2 & 3 & (regra do Gui).
"""
import re

from domain.music import CHORD_RE, NASHVILLE_RE

# Compasso -> a contagem por cima quando tem o dobro das posições normais.
COUNTS = {"4/4": "1&2&3&4&", "3/4": "1&2&3&", "6/8": "1&2&3&"}
_ROOT_RE = re.compile(r"[b#]?[1-7]|[A-G][#b]?")
# O que o Gui escrevia à frente do bloco para avisar das colcheias; agora vai sempre no rodapé.
EIGHTHS_NOTE_RE = re.compile(r"[\s(]*(?:4/4\s*,?\s*)?contar em colcheias.*$", re.IGNORECASE)


def is_eighth_count(text: str) -> bool:
    """A linha de contagem por cima dos compassos: "1 & 2 & 3 & 4 &" ou "1 & 2 & 3 &" (uma ou mais vezes)."""
    return bool(re.fullmatch(r"(?:1&2&3&(?:4&)?)+", re.sub(r"\s+", "", text)))


def bar_positions(bar: str) -> list[tuple[int, int]] | None:
    """Onde está cada posição do compasso (início e fim, em caracteres). Num acorde conta só a nota: o centro
    do número fica por cima do A de "Am7". None se houver algo que não é acorde nem / (%, 2x...)."""
    positions = []
    for match in re.finditer(r"\S+", bar):
        token, start = match.group(), match.start()
        chord = token.rstrip("/")
        slashes_from = start + len(chord)
        if chord:
            name = chord.rstrip("?")
            if re.fullmatch(r"\d+x", name, re.I) or not (CHORD_RE.fullmatch(name) or NASHVILLE_RE.fullmatch(name)):
                return None
            positions.append((start, start + _ROOT_RE.match(name).end()))
        positions += [(index, index + 1) for index in range(slashes_from, match.end())]
    return positions


def _bars(text: str):
    """(início, texto) de cada compasso da linha, entre dois |."""
    pipes = [match.start() for match in re.finditer(r"\|", text)]
    return [(a + 1, text[a + 1:b]) for a, b in zip(pipes, pipes[1:])]


def eighth_marks(text: str, time_signature: str = "4/4") -> list[tuple[int, int, str]]:
    """Os números e & a pôr por cima da linha: (início, fim, marca). Vazio se não houver colcheias."""
    count = COUNTS.get(time_signature.strip(), "")
    marks = []
    for start, bar in _bars(text):
        positions = bar_positions(bar)
        if positions and len(positions) == len(count):
            marks += [(start + a, start + b, mark) for (a, b), mark in zip(positions, count)]
    return marks


def odd_bars(text: str, time_signature: str = "4/4") -> list[str]:
    """Compassos com / em que as posições não batem certo (em 4/4, nem 4 nem 8; em 3/4 e 6/8, nem 3 nem 6)."""
    time_signature = time_signature.strip()
    full = len(COUNTS.get(time_signature, ""))
    if not full:
        return []
    found = []
    for _, bar in _bars(text):
        positions = bar_positions(bar)
        if positions and "/" in re.sub(r"\S/[A-G1-7#b]", "", bar) and len(positions) not in (full // 2, full):
            found.append(f"| {bar.strip()} | ({len(positions)} posições; em {time_signature} são {full // 2}, ou {full} em colcheias)")
    return found


def split_bars(text: str, fits) -> list[str]:
    """Parte uma linha de compassos comprida em várias, sempre num |. fits(texto) diz se cabe na coluna."""
    bars = [bar.strip() for _, bar in _bars(text)]
    if not bars or fits(text) or text.count("|") != len(bars) + 1 or text.strip()[0] != "|" or text.strip()[-1] != "|":
        return [text]
    lines: list[list[str]] = [[]]
    for bar in bars:
        if lines[-1] and not fits("| " + " | ".join(lines[-1] + [bar]) + " |"):
            lines.append([])
        lines[-1].append(bar)
    return ["| " + " | ".join(line) + " |" for line in lines]
