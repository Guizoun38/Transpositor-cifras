"""Modelo de cifra em blocos e regras do padrão do grupo."""
import re
from dataclasses import dataclass, field

from domain.music import is_chord_line, uses_flats

SECTION_NAMES = {
    "intro": "Intro", "introdução": "Intro", "introducao": "Intro",
    "verso": "Verso", "estrofe": "Verso", "parte": "Verso",
    "primeira parte": "Verso 1", "segunda parte": "Verso 2", "terceira parte": "Verso 3",
    "pré-refrão": "Pré-Refrão", "pre-refrão": "Pré-Refrão", "pré refrão": "Pré-Refrão",
    "pre-refrao": "Pré-Refrão", "pré-refrao": "Pré-Refrão",
    "refrão": "Refrão", "refrao": "Refrão", "coro": "Refrão",
    "interlúdio": "Interlúdio", "interludio": "Interlúdio", "interlude": "Interlúdio",
    "instrumental": "Instrumental", "solo": "Instrumental", "intrumental": "Instrumental",
    "instrumental ponte": "Instrumental Ponte", "intrumental ponte": "Instrumental Ponte",
    "ponte": "Ponte", "bridge": "Ponte", "final": "Final", "outro": "Final", "tag": "Tag", "vamp": "Vamp",
}
SHARP_TO_FLAT = {"A#": "Bb", "C#": "Db", "D#": "Eb", "F#": "Gb", "G#": "Ab"}
UNSURE_MARK = "?"
LABEL_RE = re.compile(r"\[\s*([^\]]*?)\s*\]")
REPEAT_RE = re.compile(r"(?<![\w/])(?:(\d+)\s*ª?\s*x|x\s*(\d+))(?!\w)", re.IGNORECASE)
ANNOTATION_RE = re.compile(r"\([^)]*\)")


@dataclass
class Line:
    kind: str  # "chords", "lyrics" ou "note"
    text: str
    unsure: list[str] = field(default_factory=list)


@dataclass
class Block:
    name: str
    repeat: str = ""
    note: str = ""
    lines: list[Line] = field(default_factory=list)
    unsure_name: bool = False

    @property
    def title(self) -> str:
        return " ".join(part for part in (f"[{self.name}]", self.repeat) if part)

    def signature(self):
        return tuple((line.kind, line.text.strip()) for line in self.lines)


@dataclass
class SongMeta:
    title: str = ""
    artist: str = ""
    original_key: str = ""
    bpm: str = ""
    time_signature: str = "4/4"
    link: str = ""
    singer: str = ""
    singer_key: str = ""


@dataclass
class Song:
    meta: SongMeta
    blocks: list[Block]


def normalize_section_name(label: str) -> str:
    label = re.sub(r"\s+", " ", label.strip())
    match = re.fullmatch(r"(.*?)\s*(\d+)", label)
    base, number = (match.group(1), match.group(2)) if match and match.group(1) else (label, "")
    name = SECTION_NAMES.get(base.lower())
    if name is None:
        name = base[:1].upper() + base[1:]
    if number and not name[-1].isdigit():
        name = f"{name} {number}"
    return name


def parse_section_line(text: str):
    """'[Refrão][Interlude] 2x (só voz)' -> blocos, acordes na mesma linha, e se houve dúvida."""
    labels = LABEL_RE.findall(text)
    rest = LABEL_RE.sub(" ", text)
    notes = " ".join(ANNOTATION_RE.findall(rest))
    rest = ANNOTATION_RE.sub(" ", rest)
    repeat_match = REPEAT_RE.search(rest)
    repeat = f"{repeat_match.group(1) or repeat_match.group(2)}x" if repeat_match else ""
    if repeat_match:
        rest = rest[:repeat_match.start()] + rest[repeat_match.end():]
    blocks = [Block(normalize_section_name(label)) for label in labels if label.strip()]
    if not blocks:
        return [], ""
    blocks[-1].repeat = repeat
    blocks[-1].note = notes
    if len(blocks) > 1:
        for block in blocks:
            block.unsure_name = True
    return blocks, rest.strip()


def normalize_chord_line(text: str, key: str | None = None) -> Line:
    unsure = []
    text = text.rstrip()

    def mark(match):
        unsure.append(match.group(1))
        return match.group(1) + " "
    text = re.sub(r"(?<!\S)([A-G][#b]?[^\s|]*?)\?(?=\s|\||$)", mark, text)
    if "|" in text:
        cells = [cell.strip() for cell in text.strip().strip("|").split("|")]
        cells = [re.sub(r"([^\s/])(/{2,})", r"\1 \2", cell) for cell in cells]
        text = "| " + " | ".join(cells) + " |"
    if key and uses_flats(key):
        def to_flat(match):
            flat = SHARP_TO_FLAT[match.group(1)]
            unsure.append(flat + match.group(2))
            return flat + match.group(2)
        text = re.sub(r"(?<![A-Za-z#])([ACDFG]#)(\S*)", to_flat, text)
    return Line("chords", text, unsure)


def _is_chord_text(text: str) -> bool:
    stripped = text.strip().rstrip("?")
    cleaned = re.sub(r"\?(?=\s|\||$)", "", text)
    return is_chord_line(cleaned) or bool(re.fullmatch(r"\|.*\|", stripped))


def parse_sheet_text(text: str, key: str | None = None) -> list[Block]:
    """Lê uma cifra colada (acordes por cima da letra) e divide-a em blocos."""
    blocks: list[Block] = []
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for raw in raw_lines:
        line = raw.rstrip().replace("\t", "    ")
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("["):
            new_blocks, rest = parse_section_line(stripped)
            if new_blocks:
                blocks.extend(new_blocks)
                if rest:
                    blocks[-1].lines.append(normalize_chord_line(rest, key) if _is_chord_text(rest) else Line("lyrics", rest))
                continue
        if not blocks:
            blocks.append(Block("Intro" if _is_chord_text(line) else "Verso 1"))
        if _is_chord_text(line):
            blocks[-1].lines.append(normalize_chord_line(line, key))
        elif re.fullmatch(r"\(.*\)", stripped):
            blocks[-1].lines.append(Line("note", stripped))
        else:
            blocks[-1].lines.append(Line("lyrics", line))
    _strip_lyric_indent(blocks)
    return blocks


def _strip_lyric_indent(blocks):
    for block in blocks:
        for index, line in enumerate(block.lines):
            if line.kind != "lyrics":
                continue
            indent = len(line.text) - len(line.text.lstrip())
            if not indent:
                continue
            line.text = line.text.lstrip()
            if index and block.lines[index - 1].kind == "chords":
                above = block.lines[index - 1]
                lead = len(above.text) - len(above.text.lstrip())
                above.text = above.text[min(indent, lead):]


def base_name(name: str) -> str:
    return re.sub(r"\s*\d+$", "", name)


def organize_blocks(blocks: list[Block]) -> list[Block]:
    """Regras do grupo para numerar e repetir blocos.

    - O mesmo bloco (mesma letra e mesmos acordes) volta a aparecer só com o título.
    - Se o mesmo tipo de bloco muda (outra letra ou outros acordes), passa a ser numerado:
      Verso 1, Verso 2, Refrão 1, Refrão 2...
    - Se só existe uma versão, fica sem número: Refrão, Refrão, Refrão.
    """
    variants: dict[str, list] = {}
    chosen = []
    for block in blocks:
        base = base_name(block.name)
        options = variants.setdefault(base, [])
        signature = block.signature()
        if not signature:
            chosen.append((block, base, len(options) - 1 if options else None, False))
            continue
        if signature in options:
            chosen.append((block, base, options.index(signature), False))
        else:
            options.append(signature)
            chosen.append((block, base, len(options) - 1, True))
    result = []
    for block, base, index, first in chosen:
        if index is None:
            result.append(block)
            continue
        name = f"{base} {index + 1}" if len(variants[base]) > 1 else base
        lines = block.lines if first else []
        result.append(Block(name, block.repeat, block.note, lines, block.unsure_name))
    return result



def doubts(blocks: list[Block]) -> list[str]:
    """O que convém confirmar, para mostrar no ecrã (não vai para o Word)."""
    found = []
    for block in blocks:
        if block.unsure_name:
            found.append(f"o nome do bloco {block.title}")
        for line in block.lines:
            found.extend(f"o acorde {chord} em {block.title}" for chord in line.unsure)
    return found


def song_to_text(blocks: list[Block]) -> str:
    """Texto editável da cifra, no mesmo formato que a app lê."""
    out = []
    for block in blocks:
        title = block.title + (f" {block.note}" if block.note else "")
        out.append(title)
        for line in block.lines:
            text = line.text
            for chord in line.unsure:
                text = re.sub(rf"(?<!\S){re.escape(chord)}( ?)(?=\s|\||$)", chord + UNSURE_MARK, text, count=1)
            out.append(text)
        out.append("")
    return "\n".join(out).strip() + "\n"


# Quem canta: o título faz parte do nome (Ap, Pra., ...). Lista atual do grupo.
SINGERS = ["Ap Daniela", "Pra. Giovanna", "Pra. Érica", "Guilherme"]
