"""Modelo de cifra em blocos e regras do padrão do grupo."""
import re
from dataclasses import dataclass, field

from domain.music import is_chord_line, uses_flats

# Nomes de secções usados pelo grupo e pela MultiTracks (com sinónimos e os do Cifra Club).
SECTION_NAMES = {
    "intro": "Intro", "introdução": "Intro", "introducao": "Intro",
    "verso": "Verso", "verse": "Verso", "estrofe": "Verso", "parte": "Verso",
    "primeira parte": "Verso 1", "segunda parte": "Verso 2", "terceira parte": "Verso 3", "quarta parte": "Verso 4",
    "pré-refrão": "Pré-Refrão", "pre-refrão": "Pré-Refrão", "pré refrão": "Pré-Refrão",
    "pre-refrao": "Pré-Refrão", "pré-refrao": "Pré-Refrão", "pre-chorus": "Pré-Refrão", "pre chorus": "Pré-Refrão",
    "refrão": "Refrão", "refrao": "Refrão", "coro": "Refrão", "chorus": "Refrão",
    "pós-refrão": "Pós-Refrão", "pos-refrão": "Pós-Refrão", "pós-refrao": "Pós-Refrão", "post-chorus": "Pós-Refrão",
    "ponte": "Ponte", "bridge": "Ponte",
    "interlúdio": "Interlúdio", "interludio": "Interlúdio", "interlude": "Interlúdio",
    "instrumental": "Instrumental", "intrumental": "Instrumental",
    "solo": "Solo", "turnaround": "Turnaround", "vamp": "Vamp", "tag": "Tag", "rap": "Rap",
    "final": "Final", "fim": "Final", "outro": "Final", "ending": "Final",
}
KNOWN_SECTIONS = {"Intro", "Verso", "Pré-Refrão", "Refrão", "Pós-Refrão", "Ponte", "Interlúdio",
                  "Instrumental", "Solo", "Turnaround", "Vamp", "Tag", "Rap", "Final"}
# Nomes que não existem no padrão e que passam ao mais próximo, com aviso.
SECTION_FIXES = {"instrumental ponte": "Instrumental", "intrumental ponte": "Instrumental"}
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
        return tuple((line.kind, re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", line.text)).strip())
                     for line in self.lines if line.kind != "note")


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


def normalize_section_name(label: str) -> tuple[str, bool]:
    """Devolve o nome no padrão e se convém confirmar (nome desconhecido ou corrigido)."""
    label = re.sub(r"\s+", " ", label.strip())
    match = re.fullmatch(r"(.*?)\s*(\d+)", label)
    base, number = (match.group(1), match.group(2)) if match and match.group(1) else (label, "")
    if base.lower() in SECTION_FIXES:
        return SECTION_FIXES[base.lower()] + (f" {number}" if number else ""), True
    name = SECTION_NAMES.get(base.lower())
    unsure = name is None
    if name is None:
        name = base[:1].upper() + base[1:]
    if number and not name[-1].isdigit():
        name = f"{name} {number}"
    return name, unsure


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
    blocks = []
    for label in labels:
        if label.strip():
            name, unsure = normalize_section_name(label)
            blocks.append(Block(name, unsure_name=unsure))
    if not blocks:
        return [], ""
    blocks[-1].repeat = repeat
    blocks[-1].note = notes
    if len(blocks) > 1:
        for block in blocks:
            block.unsure_name = True
    return blocks, rest.strip()


DYNAMICS_WORDS = re.compile(
    r"\b(build|ritmo|entra|entram|todos|break|cai|cresce|crescer|segura|mant[ée]m|guitarra|baixo|bateria|"
    r"teclas|riff|tema|frase|voz|s[óo]|pp|mp|mf|ff|forte|suave|[uú]ltima|primeira|\d+\s*ª?\s*x)\b",
    re.IGNORECASE)


def without_lyric_annotations(text: str) -> str:
    """Tira da letra só os parênteses que são indicações de dinâmica; um coro entre parênteses fica."""
    return re.sub(r"\s*\(([^)]*)\)", lambda m: "" if DYNAMICS_WORDS.search(m.group(1)) else m.group(0), text).rstrip()


def without_annotations(text: str) -> str:
    """Por agora o grupo não usa anotações de dinâmica na cifra: ficam de fora do Word.

    Quando voltarem, vão no bloco a que se referem, com o estilo "Indicacoes" (roxo) do modelo.
    """
    return re.sub(r"\s*\([^)]*\)", "", text).rstrip()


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
    stripped = without_annotations(text).strip().rstrip("?")
    cleaned = re.sub(r"\?(?=\s|\||$)", "", without_annotations(text))
    return bool(stripped) and (is_chord_line(cleaned) or bool(re.fullmatch(r"\|.*\|", stripped)))


# Linhas que o Cifra Club põe à volta da cifra e que não fazem parte dela.
NOISE_RE = re.compile(r"^\s*(tom|capotraste|afinação|afinacao|composição|composicao|colaboração|colaboracao|"
                      r"cifra|exibir cifra|simplificar)\b.*$", re.IGNORECASE)
TAB_LINE_RE = re.compile(r"^\s*[EADGBe]?\|?[-0-9|hpbr/\\~x()\s]{6,}$")


def _is_noise(line: str) -> bool:
    stripped = line.strip()
    if NOISE_RE.match(stripped):
        return True
    return "---" in stripped and bool(TAB_LINE_RE.match(stripped.replace("|", "")))


def parse_sheet_text(text: str, key: str | None = None) -> list[Block]:
    """Lê uma cifra colada (acordes por cima da letra) e divide-a em blocos.

    Funciona com o texto das cifras do grupo e com o texto copiado do Cifra Club.
    Se o texto não tiver nomes de blocos, a app separa pelas linhas em branco e adivinha os nomes.
    Os tabs de alinhamento dos acordes mantêm-se.
    """
    raw_lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    if not any(line.strip().startswith("[") and LABEL_RE.search(line) for line in raw_lines):
        return guess_sections(_split_on_blank_lines(raw_lines, key))
    blocks: list[Block] = []
    skipping_tab = False
    for line in raw_lines:
        stripped = line.strip()
        if not stripped or _is_noise(line):
            continue
        if stripped.startswith("["):
            if re.match(r"\[\s*tab\b", stripped, re.IGNORECASE):
                skipping_tab = True
                continue
            new_blocks, rest = parse_section_line(stripped)
            if new_blocks:
                skipping_tab = False
                blocks.extend(new_blocks)
                if rest:
                    blocks[-1].lines.append(normalize_chord_line(rest, key) if _is_chord_text(rest) else Line("lyrics", rest))
                continue
        if skipping_tab:
            continue
        if not blocks:
            blocks.append(Block("Intro" if _is_chord_text(line) else "Verso", unsure_name=True))
        blocks[-1].lines.append(_classify(line, key))
    return blocks


def _classify(line: str, key: str | None) -> Line:
    if _is_chord_text(line):
        return normalize_chord_line(line, key)
    if re.fullmatch(r"\(.*\)", line.strip()):
        return Line("note", line.strip())
    return Line("lyrics", line)


def _split_on_blank_lines(raw_lines, key) -> list[Block]:
    blocks, current = [], []
    for line in raw_lines + [""]:
        if not line.strip() or _is_noise(line):
            if current:
                blocks.append(Block("?", lines=current))
                current = []
            continue
        current.append(_classify(line, key))
    return blocks


def _lyrics_key(block: Block) -> str:
    return " ".join(line.text.strip().lower() for line in block.lines if line.kind == "lyrics")


def _bars(block: Block) -> int:
    return sum(max(1, line.text.count("|") - 1) for line in block.lines if line.kind == "chords")


def guess_sections(blocks: list[Block]) -> list[Block]:
    """Analisador simples de secções, com as regras da MultiTracks.

    - Só acordes: no início é Intro, no fim é Final; a meio é Turnaround se repete a Intro,
      Interlúdio se for curto (até 2 compassos) e Instrumental se for mais comprido.
    - Letra: a que mais se repete é o Refrão; a que vem sempre antes do Refrão é o Pré-Refrão;
      letra nova que só aparece depois do segundo Refrão é a Ponte; o resto são Versos.
    Todos os nomes adivinhados ficam marcados para confirmar no ecrã.
    """
    if not blocks:
        return blocks
    counts: dict[str, int] = {}
    for block in blocks:
        lyrics = _lyrics_key(block)
        if lyrics:
            counts[lyrics] = counts.get(lyrics, 0) + 1
    repeated = [lyrics for lyrics, count in counts.items() if count > 1]
    chorus = max(repeated, key=lambda lyrics: (counts[lyrics], -list(counts).index(lyrics))) if repeated else None
    intro_chords = None
    chorus_seen = 0
    for index, block in enumerate(blocks):
        lyrics = _lyrics_key(block)
        block.unsure_name = True
        if not lyrics:
            chords = block.signature()
            if index == 0:
                block.name, intro_chords = "Intro", chords
            elif index == len(blocks) - 1:
                block.name = "Final"
            elif chords == intro_chords:
                block.name = "Turnaround"
            else:
                block.name = "Interlúdio" if _bars(block) <= 2 else "Instrumental"
            continue
        if lyrics == chorus:
            block.name = "Refrão"
            chorus_seen += 1
            continue
        following = next((_lyrics_key(b) for b in blocks[index + 1:] if _lyrics_key(b)), None)
        if chorus and following == chorus and counts[lyrics] > 1:
            block.name = "Pré-Refrão"
        elif chorus_seen >= 2 and counts[lyrics] == 1 and lyrics not in _earlier(blocks, index):
            block.name = "Ponte"
        else:
            block.name = "Verso"
    return blocks


def _earlier(blocks, index):
    return {_lyrics_key(b) for b in blocks[:index]}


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


def song_map(blocks: list[Block]) -> str:
    """O mapa da música, como no QMe: a ordem dos blocos numa só linha."""
    return " · ".join(" ".join(part for part in (block.name, block.repeat) if part) for block in blocks)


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
SINGERS = ["Ap Daniela", "Pra. Giovanna", "Pra. Erika", "Guilherme"]
