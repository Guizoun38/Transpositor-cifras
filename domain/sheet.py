"""Modelo de cifra em blocos e regras do padrão do grupo."""
import re
import unicodedata
from dataclasses import replace
from dataclasses import dataclass, field

from domain.annotations import Notes, put_notes, take_notes
from domain.bars import EIGHTHS_NOTE_RE, is_eighth_count, odd_bars
from domain.music import NOTE_TO_SEMITONE, is_chord_line, parse_chord, uses_flats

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
    "refrão final": "Refrão", "refrao final": "Refrão", "coro final": "Refrão",
}
KNOWN_SECTIONS = {"Intro", "Verso", "Pré-Refrão", "Refrão", "Pós-Refrão", "Ponte", "Interlúdio",
                  "Instrumental", "Solo", "Turnaround", "Vamp", "Tag", "Rap", "Final"}
# Nomes que não existem no padrão e que passam ao mais próximo, com aviso.
SECTION_FIXES = {"instrumental ponte": "Instrumental", "intrumental ponte": "Instrumental",
                 "instrumento": "Instrumental", "violino": "Instrumental", "teclado": "Instrumental",
                 "guitarra": "Instrumental"}
LYRIC_SECTIONS = {"Verso", "Pré-Refrão", "Refrão", "Pós-Refrão", "Ponte", "Tag", "Rap"}
INVISIBLE_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
NBSP_RE = re.compile("[\u00a0\u202f\u2007]")
SHARP_TO_FLAT = {"A#": "Bb", "C#": "Db", "D#": "Eb", "F#": "Gb", "G#": "Ab"}
UNSURE_MARK = "?"
LABEL_RE = re.compile(r"\[\s*([^\]]*?)\s*\]")
REPEAT_RE = re.compile(r"(?<![\w/])(?:(\d+)\s*ª?\s*x|x\s*(\d+))(?!\w)", re.IGNORECASE)
ANNOTATION_RE = re.compile(r"\([^)]*\)")


@dataclass
class Line:
    kind: str  # "chords", "lyrics", "note" (não vai para o Word) ou "mark" (indicação sozinha numa linha)
    text: str
    unsure: list[str] = field(default_factory=list)
    notes: Notes = ()  # indicações a roxo dentro da linha: (a seguir a que acorde, texto)


@dataclass
class Block:
    name: str
    repeat: str = ""
    note: str = ""
    lines: list[Line] = field(default_factory=list)
    unsure_name: bool = False
    song: str = ""  # num medley: a música a que o bloco pertence
    mark: str = ""  # indicação a roxo à frente do nome

    @property
    def title(self) -> str:
        return " ".join(part for part in (f"[{self.name}]", self.repeat) if part)

    def signature(self):
        return tuple((line.kind, re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", line.text)).strip())
                     for line in self.lines if line.kind not in ("note", "mark"))

    def inner_notes(self):
        """As indicações dentro do bloco (não a do título)."""
        return tuple((index, line.kind == "mark" and line.text, line.notes)
                     for index, line in enumerate(self.lines) if line.notes or line.kind == "mark")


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
    author: str = ""  # quem compôs; vazio ou igual ao artista = só se escreve o artista


@dataclass
class Song:
    meta: SongMeta
    blocks: list[Block]


def normalize_section_name(label: str) -> tuple[str, bool]:
    """Devolve o nome no padrão e se convém confirmar (nome desconhecido ou corrigido)."""
    label = re.sub(r"\s+", " ", label.strip())
    label = re.sub(r"\s*-\s*", "-", label)
    label = label.split("=")[0].strip() or label  # "[instrumental = refrão]"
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

    Acordes entre parênteses, como "( F#m7  C#m7 )", são acordes e ficam.
    Quando voltarem, as anotações vão no bloco a que se referem, com o estilo "Indicacoes" (roxo) do modelo.
    """
    def keep_chords(match):
        inner = match.group(1)
        return match.group(0) if inner.strip() and is_chord_line(inner) else ""
    return re.sub(r"\s*\(([^)]*)\)", keep_chords, text).rstrip()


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
    text = take_notes(text)[0]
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


MEDLEY_RE = re.compile(r"^\s*#+\s*(?P<song>[^#].*?)\s*#*\s*$")


def medley_songs(text: str) -> list[str]:
    """As músicas de um medley, pela ordem em que aparecem (linhas "# Nome da música")."""
    found = []
    for line in text.splitlines():
        match = MEDLEY_RE.match(line)
        if match and match["song"] not in found:
            found.append(match["song"])
    return found


def medley_title(blocks: list[Block]) -> str:
    songs = []
    for block in blocks:
        if block.song and block.song not in songs:
            songs.append(block.song)
    return " + ".join(songs)


def parse_sheet_text(text: str, key: str | None = None) -> list[Block]:
    """Lê uma cifra colada (acordes por cima da letra) e divide-a em blocos.

    Funciona com o texto das cifras do grupo e com o texto copiado do Cifra Club.
    Se o texto não tiver nomes de blocos, a app separa pelas linhas em branco e adivinha os nomes.
    Se só tiver alguns (ex.: só "[Intro]"), esses ficam e o resto separa-se da mesma maneira.
    Os tabs de alinhamento dos acordes mantêm-se.
    Num medley, cada música começa com uma linha "# Nome da música" (como o título realçado das
    cifras do Gui); os blocos ficam a saber a que música pertencem.
    """
    text = NBSP_RE.sub(" ", INVISIBLE_RE.sub("", text))
    if medley_songs(text):
        blocks, song, part = [], "", []
        for line in text.replace("\r\n", "\n").split("\n") + ["# fim"]:
            match = MEDLEY_RE.match(line)
            if not match:
                part.append(line)
                continue
            if "\n".join(part).strip():
                blocks.extend(replace(block, song=song) for block in parse_sheet_text("\n".join(part), key))
            song, part = match["song"], []
        return blocks
    raw_lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    raw_lines = _without_head(raw_lines)
    # A contagem 1 & 2 & 3 & 4 & nunca é letra: a app volta a pô-la no Word, já alinhada.
    raw_lines = [EIGHTHS_NOTE_RE.sub("", line) if line.lstrip().startswith("[") else line
                 for line in raw_lines if not is_eighth_count(line)]
    if not any(line.strip().startswith("[") and LABEL_RE.search(line) for line in raw_lines):
        return guess_sections(_split_on_blank_lines(raw_lines, key))
    blocks: list[Block] = []
    unnamed_start = False
    breaks: dict[int, list[int]] = {}  # por bloco: as linhas que vêm logo a seguir a uma linha em branco
    skipping_tab = False
    for line in raw_lines:
        stripped = line.strip()
        if not stripped and blocks and blocks[-1].lines:
            breaks.setdefault(len(blocks) - 1, []).append(len(blocks[-1].lines))
        if not stripped or _is_noise(line):
            continue
        if stripped.startswith("["):
            if re.match(r"\[\s*tab\b", stripped, re.IGNORECASE):
                skipping_tab = True
                continue
            title, marks = take_notes(stripped)
            new_blocks, rest = parse_section_line(title)
            if new_blocks:
                new_blocks[-1].mark = "; ".join(note for _, note in marks)
                skipping_tab = False
                blocks.extend(new_blocks)
                if rest:
                    blocks[-1].lines.append(normalize_chord_line(rest, key) if _is_chord_text(rest) else Line("lyrics", rest))
                continue
        if skipping_tab:
            continue
        if not blocks:
            unnamed_start = True
            blocks.append(Block("Intro" if _is_chord_text(line) else "Verso", unsure_name=True))
        blocks[-1].lines.append(_classify(line, key))
    return _split_partly_named(blocks, breaks, unnamed_start)


MIN_UNNAMED_LYRICS = 4


def _split_partly_named(blocks: list[Block], breaks: dict[int, list[int]], unnamed_start: bool) -> list[Block]:
    """Cifras em que só alguns blocos têm nome (ex.: "[Intro]" e depois a música toda sem nomes).

    Sinais de que faltam nomes: letra separada por uma linha em branco dentro de um bloco instrumental,
    ou letra antes do primeiro nome. Sem esses sinais nada muda, porque uma cifra com os nomes todos pode
    ter linhas em branco dentro de um bloco. Se a cifra já tem versos com nome, é preciso haver pelo menos
    MIN_UNNAMED_LYRICS linhas de letra sem nome, e os blocos de letra com nome não se partem.
    """
    def stanzas(index: int) -> list[list[Line]]:
        lines = blocks[index].lines
        cuts = [0, *sorted(set(breaks.get(index, []))), len(lines)]
        return [lines[a:b] for a, b in zip(cuts, cuts[1:]) if a < b]

    def sung(lines: list[Line]) -> int:
        return sum(line.kind == "lyrics" for line in lines)

    has_named_verse = any(base_name(block.name) == "Verso" for block in blocks[1 if unnamed_start else 0:])
    loose: dict[int, tuple[list[Line], list[list[Line]]]] = {}  # bloco -> (o que fica, estrofes sem nome)
    for index, block in enumerate(blocks):
        parts = stanzas(index)
        if unnamed_start and index == 0:
            keep, rest = [], parts
        elif base_name(block.name) in KNOWN_SECTIONS - LYRIC_SECTIONS:
            first = next((i for i, part in enumerate(parts) if i > 0 and sung(part)), len(parts))
            keep, rest = [line for part in parts[:first] for line in part], parts[first:]
        else:
            continue
        lyrics = sum(sung(part) for part in rest)
        if lyrics >= (MIN_UNNAMED_LYRICS if has_named_verse else 1):
            loose[index] = keep, rest
    if not loose:
        return blocks
    result = []
    for index, block in enumerate(blocks):
        if index in loose:
            keep, rest = loose[index]
        elif has_named_verse or base_name(block.name) not in LYRIC_SECTIONS:
            keep, rest = block.lines, []
        else:
            parts = stanzas(index)
            keep, rest = (parts[0] if parts else []), parts[1:]
        if not (unnamed_start and index == 0):
            result.append(replace(block, lines=keep))
        result.extend(Block(UNNAMED, lines=part) for part in rest)
    return guess_sections(result)


UNNAMED = "?"  # bloco ainda sem nome, à espera de guess_sections
HEAD_MAX_LINES = 4


COMPOSER_RE = re.compile(r"^\s*composi[çc][ãa]o\s*(?:de|:)?\s*(?P<who>.+?)\s*\.?\s*(?:essa informa.*)?$", re.I)
AUTHOR_SPLIT_RE = re.compile(r"\s*·\s*Autor(?:es)?\s*:\s*", re.I)


def composer(text: str) -> str:
    """O autor que o Cifra Club escreve na linha "Composição de Fulano e Sicrano."."""
    for line in INVISIBLE_RE.sub("", text).splitlines():
        found = COMPOSER_RE.match(line)
        if found:
            return found.group("who").strip().rstrip(".")
    return ""


def same_person(a: str, b: str) -> bool:
    letters = lambda s: re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode())
    return letters(a) == letters(b)


def artist_line(artist: str, author: str) -> str:
    """Regra do Gui: o artista/banda é quem interpreta; o autor só se escreve se for outra pessoa.

    Se só há um nome, seja artista ou autor, é essa pessoa que interpreta."""
    artist, author = artist.strip(), author.strip()
    if artist and author and not same_person(artist, author):
        return f"{artist} · Autor: {author}"
    return artist or author


def split_artist(text: str) -> tuple[str, str]:
    """"Ministério Zoe · Autor: Fulano" -> ("Ministério Zoe", "Fulano")."""
    parts = AUTHOR_SPLIT_RE.split(text.strip(), maxsplit=1)
    if text.strip().lower().startswith("autor"):
        return "", AUTHOR_SPLIT_RE.sub("", " · " + text.strip())
    return parts[0].strip(), (parts[1].strip() if len(parts) > 1 else "")


def version_title(title: str, version: str = "") -> str:
    """Regra do Gui: outra versão da mesma música leva "(Versão X)" à frente do nome; sem nada = a original."""
    title, version = title.strip(), re.sub(r"^\(?\s*vers[ãa]o\s*(d[aoe]s?\s+)?", "", version.strip(), flags=re.I).rstrip(")").strip()
    if not version or re.search(r"\(vers[ãa]o", title, re.I):
        return title
    return f"{title} (Versão {version})"


def song_head(text: str) -> list[str]:
    """As linhas do topo que o Cifra Club põe antes da cifra: título e autor."""
    lines = [line.strip() for line in INVISIBLE_RE.sub("", text).splitlines()]
    head = []
    for line in lines:
        if not line:
            continue
        if line.startswith("[") or _is_chord_text(line) or _is_noise(line):
            break
        head.append(line)
        if len(head) > HEAD_MAX_LINES:
            return []
    else:
        return []
    return head


def head_artist(text: str, title: str) -> str:
    """O artista que o Cifra Club põe por baixo do nome da música, se a 1.ª linha for mesmo esse nome."""
    head = song_head(text)
    return head[1] if len(head) == 2 and title.strip() and same_person(head[0], title) else ""


def _without_head(raw_lines: list[str]) -> list[str]:
    """Tira o título e o autor do topo (o Cifra Club põe-nos antes da cifra). Não são um bloco."""
    head = song_head("\n".join(raw_lines))
    if not head:
        return raw_lines
    seen = 0
    for index, line in enumerate(raw_lines):
        if line.strip() and not _is_noise(line):
            seen += 1
            if seen == len(head):
                return raw_lines[index + 1:]
    return raw_lines


def _classify(line: str, key: str | None) -> Line:
    line, notes = take_notes(line)
    if notes:
        if not line.strip():
            return Line("mark", "; ".join(note for _, note in notes))
        return replace(_classify(line.rstrip(), key), notes=notes)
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
                blocks.append(Block(UNNAMED, lines=current))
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
    Os blocos que já trazem nome ficam com ele e ajudam a adivinhar os outros.
    """
    if not blocks:
        return blocks
    named = {_lyrics_key(block): block.name for block in reversed(blocks)
             if block.name != UNNAMED and _lyrics_key(block)}
    named_choruses = [lyrics for lyrics, name in named.items() if base_name(name) == "Refrão"]
    counts: dict[str, int] = {}
    for block in blocks:
        lyrics = _lyrics_key(block)
        if lyrics:
            counts[lyrics] = counts.get(lyrics, 0) + 1
    repeated = [lyrics for lyrics, count in counts.items() if count > 1 and lyrics not in named]
    chorus = max(repeated, key=lambda lyrics: (counts[lyrics], -list(counts).index(lyrics))) if repeated else None
    choruses = set(named_choruses) or ({chorus} if chorus else set())

    def is_chorus(block: Block) -> bool:
        return base_name(block.name) == "Refrão" or _lyrics_key(block) in choruses

    def before_chorus(position: int) -> bool:
        following = next((b for b in blocks[position + 1:] if _lyrics_key(b) or is_chorus(b)), None)
        return following is not None and is_chorus(following)

    intro_chords = None
    chorus_seen = 0
    for index, block in enumerate(blocks):
        lyrics = _lyrics_key(block)
        if block.name != UNNAMED:
            chorus_seen += is_chorus(block)
            if base_name(block.name) == "Intro" and intro_chords is None:
                intro_chords = _chords_key(block)
            continue
        block.unsure_name = True
        if lyrics in named:
            block.name = named[lyrics]
            chorus_seen += is_chorus(block)
            continue
        if not lyrics:
            chords = _chords_key(block)
            if index == 0:
                block.name, intro_chords = "Intro", chords
            elif index == len(blocks) - 1:
                block.name = "Final"
            elif chords == intro_chords:
                block.name = "Turnaround"
            else:
                block.name = "Interlúdio" if _bars(block) <= 2 else "Instrumental"
            continue
        if lyrics in choruses:
            block.name = "Refrão"
            chorus_seen += 1
            continue
        if counts[lyrics] > 1 and all(before_chorus(i) for i, b in enumerate(blocks) if _lyrics_key(b) == lyrics):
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


def _chords_key(block: Block) -> tuple:
    return tuple(" ".join(line.text.split()) for line in block.lines if line.kind == "chords")


def _has_lyrics(block: Block) -> bool:
    return any(line.kind == "lyrics" for line in block.lines)


def _chord_tokens(line: Line) -> list[str]:
    return without_annotations(line.text).replace("|", " ").split()


def _is_small_variation(previous: Block, block: Block) -> bool:
    """Mesma letra e os mesmos acordes, só com um acorde a mais no fim de alguma linha (ex.: o acorde final)."""
    if _lyrics_key(previous) != _lyrics_key(block) or previous.signature() == block.signature():
        return False
    old = [line for line in previous.lines if line.kind == "chords"]
    new = [line for line in block.lines if line.kind == "chords"]
    if len(old) != len(new):
        return False
    extra = 0
    for old_line, new_line in zip(old, new):
        before, after = _chord_tokens(old_line), _chord_tokens(new_line)
        if after[:len(before)] != before:
            return False
        extra += len(after) - len(before)
    return extra <= 2


def fix_common_mistakes(blocks: list[Block]) -> list[Block]:
    """Erros que o Cifra Club e as cifras antigas costumam ter.

    - Um verso novo, com acordes que nenhum verso teve, depois de pelo menos dois refrões, é a Ponte.
    - Um bloco que é outro bloco tocado duas vezes seguidas (o "Refrão Final") fica só o título com 2x.
    - O mesmo bloco com um ou dois acordes a mais no fim (ex.: o acorde que fecha a música) é uma
      repetição: fica só o título.
    - Um bloco de letra escrito só com os compassos (ex.: [Pré-Refrão] | B /// | D#m /// |), quando esse
      bloco já apareceu com letra, é o mesmo bloco: fica só o título.
    Tudo o que é mudado fica como dúvida para confirmar.
    """
    result = []
    choruses: dict[str, int] = {}
    for block in blocks:
        base = base_name(block.name)
        earlier = [b for b in result if b.song == block.song and base_name(b.name) == base and b.lines]
        if (base == "Verso" and _has_lyrics(block) and choruses.get(block.song, 0) >= 2
                and all(_chords_key(b) != _chords_key(block) for b in earlier)
                and _lyrics_key(block) not in {_lyrics_key(b) for b in result}):
            block = replace(block, name="Ponte", unsure_name=True)
            base = "Ponte"
            earlier = [b for b in result if b.song == block.song and base_name(b.name) == base and b.lines]
        if block.lines and not _has_lyrics(block) and base in LYRIC_SECTIONS:
            with_lyrics = [b for b in earlier if _has_lyrics(b)]
            same_name = [b for b in with_lyrics if b.name == block.name]
            with_lyrics = same_name or with_lyrics
            if with_lyrics:
                block = replace(block, name=with_lyrics[-1].name, lines=list(with_lyrics[-1].lines), unsure_name=True)
        for previous in earlier:
            if _has_lyrics(block) and _is_small_variation(previous, block):
                block = replace(block, name=previous.name, lines=list(previous.lines), unsure_name=True)
                break
        signature = block.signature()
        for previous in earlier:
            half = previous.signature()
            if half and signature == half + half:
                block = replace(block, name=previous.name, repeat="2x", lines=list(previous.lines), unsure_name=True)
                break
        if base == "Refrão":
            choruses[block.song] = choruses.get(block.song, 0) + 1
        result.append(block)
    return result


def _chord_core(chord: str) -> str:
    """O "corpo" do acorde: a nota e se é menor/diminuto. G, G/B, G7 e Gsus4 contam como G (regra do Gui:
    uma inversão do baixo ou uma variante da nota não fazem um refrão novo)."""
    try:
        root, suffix, _ = parse_chord(chord.rstrip("?"))
    except Exception:  # não é um acorde
        return chord
    if re.match(r"(dim|º|°|o(?![a-z]))", suffix or ""):
        return root + "º"
    return root + ("m" if re.match(r"m(?!aj)", suffix or "") else "")


def core_signature(block: Block):
    """Assinatura para numerar: a letra e a sequência dos acordes, sem baixos nem variantes."""
    result = []
    for kind, text in block.signature():
        if kind == "chords":
            tokens = [_chord_core(token) for token in text.replace("|", " ").split() if not re.fullmatch(r"/+|%", token)]
            # A mesma nota repetida seguida (G G/B -> G G) conta uma vez: só a sequência importa.
            text = " ".join(token for index, token in enumerate(tokens) if index == 0 or token != tokens[index - 1])
        result.append((kind, text))
    return tuple(result)


def organize_blocks(blocks: list[Block]) -> list[Block]:
    """Regras do grupo para numerar e repetir blocos.

    - O mesmo bloco (mesma letra e mesmos acordes) volta a aparecer só com o título. Um baixo invertido
      (G -> G/B) ou uma variante (G -> G7) não conta como acordes diferentes.
    - Se o mesmo tipo de bloco muda (outra letra ou outros acordes), passa a ser numerado:
      Verso 1, Verso 2, Refrão 1, Refrão 2...
    - Se só existe uma versão, fica sem número: Refrão, Refrão, Refrão.
    """
    variants: dict[str, list] = {}
    shown: dict[tuple, set] = {}  # as indicações com que cada bloco já apareceu por inteiro
    by_original_name: dict[str, int] = {}
    chosen = []
    for block in fix_common_mistakes(blocks):
        base = (block.song, base_name(block.name))
        options = variants.setdefault(base, [])
        signature = core_signature(block)
        if not signature:
            # Só o título: "[Ponte 1] 6x" volta a ser a Ponte 1, não a última Ponte que apareceu.
            last = len(options) - 1 if options else None
            index = by_original_name.get((block.song, block.name), last) if block.name[-1:].isdigit() else last
            chosen.append((block, base, index, False))
            continue
        if signature in options:
            index, first = options.index(signature), False
        else:
            options.append(signature)
            index, first = len(options) - 1, True
        by_original_name.setdefault((block.song, block.name), index)
        chosen.append((block, base, index, first))
    result = []
    for block, base, index, first in chosen:
        if index is None:
            result.append(block)
            continue
        name = f"{base[1]} {index + 1}" if len(variants[base]) > 1 else base[1]
        # Regra do Gui: um bloco repetido com indicações diferentes lá dentro escreve-se inteiro.
        seen, notes = shown.setdefault((base, index), set()), block.inner_notes()
        lines = block.lines if first or (notes and notes not in seen) else []
        if lines:
            seen.add(notes)
        result.append(Block(name, block.repeat, block.note, lines, block.unsure_name, block.song, block.mark))
    return result


# Barras de cada compasso depois do acorde, como nas cifras do Gui: em 4/4 "| A /// |".
BEATS = {"2/4": 1, "3/4": 2, "4/4": 3, "6/8": 2, "12/8": 3}


def _units(time_signature: str) -> int:
    """Quantos sítios tem um compasso: o acorde e as barras. Em 4/4 "| A /// |" são 4."""
    return BEATS.get(time_signature.strip(), 3) + 1


def _bar(chords: list[tuple[str, int]]) -> str:
    """[("A", 3), ("E/G#", 1)] -> "A // E/G#": cada acorde seguido das barras dos tempos que dura."""
    return " ".join(chord + (" " + "/" * (length - 1) if length > 1 else "") for chord, length in chords)


def split_bar(chords: list[str], time_signature: str = "4/4") -> str:
    """Os acordes de um só compasso, repartidos pelos tempos.

    1 acorde: "A ///"; 2 acordes: metade e metade ("A / E/G# /"); em 3/4 "A / E/G#";
    3 acordes em 4/4: "A / B C"; tantos acordes como tempos: um por tempo.
    """
    units = _units(time_signature)
    chords = chords[:units]
    if len(chords) == 1:
        return _bar([(chords[0], units)])
    first = units - (len(chords) - 1) if len(chords) > 2 else (units + 1) // 2
    lengths = [first] + [1] * (len(chords) - 1) if len(chords) > 2 else [first, units - first]
    return _bar(list(zip(chords, lengths)))


def _pitch(note: str | None):
    return NOTE_TO_SEMITONE.get(note) if note else None


def _chord_parts(chord: str):
    try:
        root, suffix, bass = parse_chord(chord.rstrip("?"))
    except Exception:  # não é um acorde (ex.: "2x")
        return None
    return _pitch(root), suffix, _pitch(bass) if bass else _pitch(root)


def _step(a: int, b: int) -> int:
    """Distância mais curta de a até b, com sinal (em meios-tons)."""
    return (b - a + 6) % 12 - 6


def is_passing(previous: str, chord: str, following: str | None) -> bool:
    """Nota de passagem: um acorde curto que liga dois acordes.

    - baixo que anda por graus: A  E/G#  F#m (Lá, Sol#, Fá#) ou Fm  Eb/G  Bb;
    - o mesmo acorde com uma nota a mais (sus/4/9) que volta ao acorde: D  D4  D.
    """
    before, now, after = _chord_parts(previous), _chord_parts(chord), _chord_parts(following) if following else None
    if not before or not now:
        return False
    if "/" in chord and after:
        first, second = _step(before[2], now[2]), _step(now[2], after[2])
        return 0 < abs(first) <= 2 and 0 < abs(second) <= 3 and (first > 0) == (second > 0)
    same_root = now[0] == before[0] and now[1] != before[1]
    return same_root and bool(re.search(r"sus|4|9|add", now[1])) and not re.search(r"sus|4|9|add", before[1])


def bars_line(chords: list[str], time_signature: str = "4/4", passing: list[str] | None = None) -> str:
    """Acordes soltos -> compassos. Um acorde por compasso, mas a nota de passagem fica no compasso do
    acorde anterior, na segunda metade: A E/G# F#m -> | A / E/G# / | F#m /// |."""
    bars: list[list[str]] = []
    for index, chord in enumerate(chords):
        following = chords[index + 1] if index + 1 < len(chords) else None
        if bars and len(bars[-1]) == 1 and is_passing(bars[-1][0], chord, following):
            bars[-1].append(chord)
            if passing is not None:
                passing.append(chord)
        else:
            bars.append([chord])
    return "| " + " | ".join(split_bar(bar, time_signature) for bar in bars) + " |"


def _normalise_bars(text: str, time_signature: str) -> str:
    """"| A E/G# | F#m |" (sem as barras dos tempos) -> "| A / E/G# / | F#m /// |". Compassos já com / ficam."""
    inner = text.strip().strip("|")
    bars = [bar.split() for bar in inner.split("|")]
    if any(not _chord_parts(token) for bar in bars for token in bar):  # já tem tempos, %, 2x...
        return text
    return "| " + " | ".join(split_bar(bar, time_signature) for bar in bars if bar) + " |"


def _bar_tokens(line: Line) -> list[str]:
    tokens = [token.strip("()") for token in _chord_tokens(line)]
    return [token for token in tokens if token and _chord_parts(token)]


def bars_with_notes(blocks: list[Block], time_signature: str = "4/4") -> tuple[list[Block], list[str]]:
    """Regra do Gui: qualquer bloco sem letra (Intro, Interlúdio, Vamp, Instrumental...) vai em compassos.

    Devolve também as notas de passagem que a app encontrou, para as mostrar no ecrã a confirmar.
    """
    result, notes = [], []
    for block in blocks:
        if block.lines and not _has_lyrics(block):
            lines = []
            for line in block.lines:
                tokens = _bar_tokens(line) if line.kind == "chords" else []
                if tokens and "|" not in line.text:
                    passing: list[str] = []
                    line = Line("chords", bars_line(tokens, time_signature, passing), line.unsure, line.notes)
                    notes.extend(f"{chord} em {block.title}" for chord in passing)
                elif tokens and "|" in line.text:
                    line = Line("chords", _normalise_bars(without_annotations(line.text), time_signature), line.unsure, line.notes)
                lines.append(line)
            block = replace(block, lines=lines)
        result.append(block)
    return result, notes


def chords_to_bars(blocks: list[Block], time_signature: str = "4/4") -> list[Block]:
    """Os blocos sem letra em compassos: A B -> | A /// | B /// |."""
    return bars_with_notes(blocks, time_signature)[0]


def song_map(blocks: list[Block]) -> str:
    """O mapa da música, como no QMe: a ordem dos blocos numa só linha.

    Num medley, cada música aparece com o seu nome: "Santidade: Intro · Verso | Primeira essência: Refrão".
    """
    parts: list[tuple[str, list[str]]] = []
    for block in blocks:
        if not parts or parts[-1][0] != block.song:
            parts.append((block.song, []))
        parts[-1][1].append(" ".join(part for part in (block.name, block.repeat) if part))
    return " | ".join((f"{song}: " if song else "") + " · ".join(names) for song, names in parts)


def doubts(blocks: list[Block], time_signature: str = "") -> list[str]:
    """O que convém confirmar, para mostrar no ecrã (não vai para o Word)."""
    found = []
    for block in blocks:
        if block.unsure_name:
            found.append(f"o nome do bloco {block.title}")
        for line in block.lines:
            found.extend(f"o acorde {chord} em {block.title}" for chord in line.unsure)
            if time_signature and line.kind == "chords":
                found.extend(f"os tempos do compasso {bar} em {block.title}" for bar in odd_bars(line.text, time_signature))
    return found


def song_to_text(blocks: list[Block]) -> str:
    """Texto editável da cifra, no mesmo formato que a app lê."""
    out = []
    song = ""
    for block in blocks:
        if block.song and block.song != song:
            out.append(f"# {block.song}")
            song = block.song
        title = block.title + (f" {block.note}" if block.note else "") + (f" {{{block.mark}}}" if block.mark else "")
        out.append(title)
        for line in block.lines:
            text = line.text
            for chord in line.unsure:
                text = re.sub(rf"(?<!\S){re.escape(chord)}( ?)(?=\s|\||$)", chord + UNSURE_MARK, text, count=1)
            out.append(f"{{{text}}}" if line.kind == "mark" else put_notes(text, line.notes))
        out.append("")
    return "\n".join(out).strip() + "\n"


# Quem canta: o título faz parte do nome (Ap, Pra., ...). Lista atual do grupo.
MAJOR_STEPS = (0, 2, 4, 5, 7, 9)  # I ii iii IV V vi
NOTE_INDEX = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6,
              "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11}
KEY_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def guess_key(text: str) -> str | None:
    """Adivinha o tom pelos acordes: o tom em que mais acordes "pertencem", com peso no 1.º e no último."""
    roots = []
    for line in INVISIBLE_RE.sub("", text).splitlines():
        if line.strip().startswith("["):
            line = LABEL_RE.sub(" ", line)
        if not line.strip() or not _is_chord_text(line):
            continue
        for token in re.findall(r"(?<![A-Za-z#])([A-G][#b]?)(m(?!aj)|)", without_annotations(line)):
            roots.append((NOTE_INDEX[token[0]], token[1] == "m"))
    if len(roots) < 3:
        return None
    best, best_score = None, None
    for tonic in range(12):
        score = 0.0
        for root, minor in roots:
            step = (root - tonic) % 12
            if step in MAJOR_STEPS:
                score += 1 + (0.3 if minor == (step in (2, 4, 9)) else 0)
        score += 2 * (roots[0][0] == tonic) + 2 * (roots[-1][0] == tonic)
        if best_score is None or score > best_score:
            best, best_score = tonic, score
    return KEY_NAMES[best]


SINGERS = ["Ap Daniela", "Pra. Giovanna", "Pra. Erika", "Guilherme"]
