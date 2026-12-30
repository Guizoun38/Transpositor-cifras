"""Indicações para os músicos (break, ataque 5x, só voz...): a roxo no Word, sem parênteses (regra do Gui).

No texto da app escrevem-se entre chavetas, logo a seguir ao acorde ou ao nome do bloco: "Eb {break}",
"[Ponte] 2x {só voz}". Nunca são letra nem acordes: guarda-se a seguir a que acorde vêm (o 1.º, o 2.º...), e por
isso ficam no sítio certo quando os acordes mudam de tamanho.
"""
import re

NOTE_RE = re.compile(r"^\{([^{}\n]*)\} ?| ?\{([^{}\n]*)\}")
_WORD_RE = re.compile(r"[^\s|]+")

Notes = tuple[tuple[int, str], ...]


def _words(text: str):
    return [match for match in _WORD_RE.finditer(text) if match.group().strip("/")]


def take_notes(text: str) -> tuple[str, Notes]:
    """"Eb {break}   Cm" -> ("Eb   Cm", ((1, "break"),)): o texto sem indicações e onde elas estavam."""
    clean, notes, last = "", [], 0
    for match in NOTE_RE.finditer(text):
        clean += text[last:match.start()]
        last = match.end()
        note = (match.group(1) or match.group(2) or "").strip()
        if note:
            notes.append((len(_words(clean)), note))
    return clean + text[last:], tuple(notes)


def put_notes(text: str, notes: Notes) -> str:
    """O contrário de take_notes."""
    return "".join(f"{' ' if index else ''}{{{piece}}}{'' if index else ' '}" if index is not None else piece
                   for index, piece in pieces(text, notes))


def pieces(text: str, notes: Notes) -> list[tuple[int | None, str]]:
    """A linha aos bocados: (None, música) ou (n.º do acorde, indicação)."""
    if not notes:
        return [(None, text)]
    ends = [0] + [match.end() for match in _words(text)]
    result, last = [], 0
    for index, note in sorted(notes, key=lambda item: item[0]):
        index = min(index, len(ends) - 1)
        if ends[index] > last:
            result.append((None, text[last:ends[index]]))
            last = ends[index]
        result.append((index, note))
    if text[last:]:
        result.append((None, text[last:]))
    return result
