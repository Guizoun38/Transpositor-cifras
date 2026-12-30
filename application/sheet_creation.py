"""Casos de uso: criar uma cifra a partir de texto e padronizar um Word existente."""
import io
import re
from dataclasses import dataclass, replace

from application.conversion import convert_musical_text
from application.models import ConversionRequest
from domain.annotations import put_notes, take_notes
from domain.bars import is_eighth_count
from domain.errors import InvalidConversionRequestError
from domain.models import ConversionMode
from domain.music import is_chord_line, transpose_chord
from docx.oxml.ns import qn

from domain.sheet import (INVISIBLE_RE, NBSP_RE, SINGERS, Block, Line, Song, SongMeta, chords_to_bars, split_artist, doubts, medley_songs,
                          organize_blocks, parse_sheet_text)
from infrastructure.chord_align import available, spaces_from_positions, text_width
from infrastructure.docx_notes import annotated_text, run_groups
from infrastructure.docx_builder import BuildReport, build_sheet_docx

KEY = r"([A-G](?:#|b)?m?)"
ARTIST_RE = re.compile(rf"Artista/Banda:\s*(.*?)\s*[–-]\s*Tom\s*:?\s*{KEY}(?:\s*;\s*Bpm\s*(\d+))?(?:\s*;\s*(\d+/\d+))?", re.I)
SINGER_RE = re.compile(rf"^\s*(.*?)\s*[–-]\s*Tom\s*:?\s*{KEY}\s*$", re.I)


@dataclass(frozen=True)
class SheetFile:
    singer: str
    key: str
    filename: str
    data: bytes
    report: BuildReport
    doubts: tuple[str, ...] = ()


def transpose_blocks(blocks: list[Block], source_key: str, target_key: str) -> list[Block]:
    if source_key == target_key:
        return blocks
    request = ConversionRequest(ConversionMode.CHORDS_TO_CHORDS, source_key, target_key)
    result = []
    for block in blocks:
        lines = []
        for line in block.lines:
            if line.kind != "chords":
                lines.append(line)
                continue
            unsure = []
            for chord in line.unsure:
                try:
                    unsure.append(transpose_chord(chord, source_key, target_key))
                except ValueError:
                    unsure.append(chord)
            lines.append(Line("chords", convert_musical_text(line.text, request), unsure, line.notes))
        result.append(replace(block, lines=lines))
    return result


def _filename(meta: SongMeta, singer: str, key: str) -> str:
    safe = re.sub(r'[\\/:*?"<>|]+', "", f"{meta.title} - {singer} - Tom {key}").strip()
    return f"{safe}.docx"


def create_sheets(meta: SongMeta, text: str, chords_key: str, singers: list[tuple[str, str]],
                  require_link: bool = True) -> list[SheetFile]:
    """Uma cifra por pessoa que canta, cada uma no seu tom, sempre numa só página."""
    songs = medley_songs(text)
    if not meta.title.strip() and len(songs) > 1:
        meta = replace(meta, title=" + ".join(songs))  # medley: "Santidade + Primeira essência + ..."
    if not meta.title.strip():
        raise InvalidConversionRequestError("Indique o nome da música.")
    if require_link and not meta.link.strip():
        raise InvalidConversionRequestError("Ponha o link da música (YouTube, Spotify...). É obrigatório.")
    if not text.strip():
        raise InvalidConversionRequestError("Cole a letra com os acordes.")
    if not singers:
        raise InvalidConversionRequestError("Escolha pelo menos uma pessoa que canta e o tom.")
    blocks = chords_to_bars(organize_blocks(parse_sheet_text(text, chords_key)), meta.time_signature or "4/4")
    files = []
    for singer, key in singers:
        song_blocks = transpose_blocks(blocks, chords_key, key)
        song = Song(replace(meta, singer=singer, singer_key=key), song_blocks)
        data, report = build_sheet_docx(song)
        files.append(SheetFile(singer, key, _filename(meta, singer, key), data, report, tuple(doubts(song_blocks, meta.time_signature.strip() or "4/4"))))
    return files


def _same_name(a: str, b: str) -> bool:
    import unicodedata
    def letters(text):
        text = unicodedata.normalize("NFKD", text)
        return re.sub(r"[^a-z]", "", text.lower())
    return letters(a) == letters(b)


def standard_singer(name: str) -> str:
    """'Ap. Daniela' -> 'Ap Daniela': o nome como está na lista do grupo, se for a mesma pessoa."""
    return next((singer for singer in SINGERS if _same_name(singer, name)), name)


def _header_meta(header) -> tuple[SongMeta, str]:
    texts = [p.text.strip() for p in header.paragraphs if p.text.strip()]
    meta = SongMeta(title=texts[0] if texts else "")
    chords_key = ""
    for text in texts[1:]:
        artist = ARTIST_RE.search(text)
        if artist:
            (meta.artist, meta.author), meta.original_key = split_artist(artist.group(1)), artist.group(2)
            meta.bpm, meta.time_signature = artist.group(3) or "", artist.group(4) or "4/4"
            continue
        singer = SINGER_RE.match(text)
        if singer and not text.lower().startswith(("link", "mapa")):
            meta.singer, meta.singer_key = standard_singer(singer.group(1)), singer.group(2)
            chords_key = singer.group(2)
    for rel in header.part.rels.values():
        if rel.reltype.endswith("/hyperlink"):
            meta.link = rel.target_ref
            break
    return meta, chords_key


def _paragraph_lines(paragraph) -> list[str]:
    parts = annotated_text(paragraph).split("\n")
    if len(parts) > 1:
        parts = [part for part in parts if part.strip()]
    return parts


def _size(paragraph) -> float:
    size = next((run.font.size for note, runs in run_groups(paragraph) if not note for run in runs if run.font.size), None) \
        or paragraph.style.font.size
    return size.pt if size else 10


def _is_fixed_width(paragraph) -> bool:
    fonts = [run.font.name for run in paragraph.runs] + [paragraph.style.font.name]
    return any(re.search(r"mono|courier|consolas", font or "", re.I) for font in fonts)


def _clean(text: str) -> str:
    return NBSP_RE.sub(" ", INVISIBLE_RE.sub("", text))


def _chords_over_lyric(paragraph, following) -> str | None:
    """Os acordes no Word estão no sítio certo à vista: com tabulações ou com espaços, numa letra em que um
    espaço é mais estreito do que uma sílaba. Aqui voltam a ser texto de largura fixa, por cima da mesma sílaba.

    None quando a linha não é de acordes por cima de letra, ou usa as tabulações normais do Word (essas ficam).
    """
    if following is None or "\n" in paragraph.text or not available():
        return None
    text, notes = take_notes(_clean(annotated_text(paragraph)))
    stops = sorted(stop.position.pt for stop in paragraph.paragraph_format.tab_stops)
    if "|" in text or not is_chord_line(text.replace("\t", " ")) or ("\t" not in text and _is_fixed_width(paragraph)):
        return None
    lyric = _clean(following.text.split("\n")[0])
    if not lyric.strip() or lyric.lstrip().startswith("[") or is_chord_line(lyric.replace("\t", " ")) or "\t" in lyric:
        return None
    size, x, parts = _size(paragraph), 0.0, []
    for piece in re.findall(r"\t|[^\S\t]+|\S+", text):
        if piece == "\t":
            x = next((stop for stop in stops if stop > x), None)
            if x is None:
                return None
            continue
        if piece.strip():
            parts.append((x, piece))
        x += text_width(piece, size)
    return put_notes(spaces_from_positions(parts, lyric, size), notes)


def _is_medley_title(paragraph) -> bool:
    """O nome de uma música dentro de um medley: linha a negrito e realçada (amarelo), que não é um [bloco]."""
    text = paragraph.text.strip()
    runs = [run for run in paragraph.runs if run.text.strip()]
    return bool(text) and not text.startswith(("[", "|")) and bool(runs) and all(
        run.font.highlight_color is not None and (run.bold or paragraph.style.font.bold) for run in runs)


def read_docx_songs(file_data: bytes) -> list[tuple[SongMeta, str, str]]:
    """Lê um Word do grupo. Um Word pode ter várias músicas, uma por secção (cada uma com o seu cabeçalho)."""
    from docx import Document
    from docx.text.paragraph import Paragraph
    document = Document(io.BytesIO(file_data))
    groups: list[list[str]] = [[]]
    elements = [element for element in document.element.body.iterchildren() if element.tag == qn("w:p")]
    for position, element in enumerate(elements):
        paragraph = Paragraph(element, document)
        following = Paragraph(elements[position + 1], document) if position + 1 < len(elements) else None
        if is_eighth_count(paragraph.text):
            pass  # a contagem é refeita pela app
        elif _is_medley_title(paragraph):
            groups[-1].append(f"# {paragraph.text.strip()}")
        elif (tabbed := _chords_over_lyric(paragraph, following)) is not None:
            groups[-1].append(tabbed)
        else:
            groups[-1].extend(_paragraph_lines(paragraph))
        properties = element.find(qn("w:pPr"))
        if properties is not None and properties.find(qn("w:sectPr")) is not None:
            groups.append([])
    sections = list(document.sections)
    songs = []
    for index, lines in enumerate(groups[:len(sections)]):
        text = "\n".join(lines)
        if not text.strip():
            continue
        meta, chords_key = _header_meta(sections[index].header)
        songs.append((meta, text, chords_key or meta.original_key))
    return songs


def read_existing_docx(file_data: bytes) -> tuple[SongMeta, str, str]:
    """Lê a primeira música de um Word antigo do grupo: cabeçalho, texto da cifra e tom dos acordes."""
    songs = read_docx_songs(file_data)
    if not songs:
        return SongMeta(), "", ""
    return songs[0]


def detect_key(text: str) -> str | None:
    """O Cifra Club escreve 'Tom: G' no início da cifra."""
    match = re.search(rf"^\s*Tom\s*:\s*{KEY}\s*$", text, re.IGNORECASE | re.MULTILINE)
    return match.group(1) if match else None


def standardize_docx(file_data: bytes, singers: list[tuple[str, str]] | None = None,
                     link: str = "") -> list[SheetFile]:
    """Refaz no padrão cada música do Word (um Word por música e por pessoa)."""
    songs = read_docx_songs(file_data)
    if not songs:
        raise InvalidConversionRequestError("Não encontrei nenhuma cifra neste Word.")
    files = []
    for meta, text, chords_key in songs:
        if link.strip() and len(songs) == 1:
            meta.link = link.strip()
        if not chords_key:
            raise InvalidConversionRequestError(
                f"Não encontrei o tom no cabeçalho de '{meta.title}' (ex.: 'Ap Daniela – Tom F').")
        files.extend(create_sheets(meta, text, chords_key, singers or [(meta.singer, chords_key)],
                                   require_link=False))
    return files


def learn_column_break(file_data: bytes):
    """Vê onde o Gui mudou de coluna num Word dele e devolve isso como exemplo para a app aprender."""
    from docx import Document
    from domain.column_break import example_from_blocks
    from infrastructure.docx_builder import FONT_SIZES, block_heights, column_capacity
    document = Document(io.BytesIO(file_data))
    labels, break_index = 0, None
    for paragraph in document.paragraphs:
        starts_block = paragraph.text.strip().startswith("[")
        has_break = 'w:type="column"' in paragraph._p.xml
        if has_break and break_index is None:
            break_index = labels
        if starts_block:
            labels += 1
    if not break_index:
        return None
    meta, text, chords_key = read_existing_docx(file_data)
    blocks = parse_sheet_text(text, chords_key)
    if break_index >= len(blocks):
        return None
    names = [block.name for block in blocks]
    return example_from_blocks(meta.title, names, block_heights(blocks, FONT_SIZES[0]),
                               column_capacity(blocks, with_map=False), break_index)
