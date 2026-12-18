"""Casos de uso: criar uma cifra a partir de texto e padronizar um Word existente."""
import io
import re
from dataclasses import dataclass, replace

from application.conversion import convert_musical_text
from application.models import ConversionRequest
from domain.errors import InvalidConversionRequestError
from domain.models import ConversionMode
from domain.music import transpose_chord
from domain.sheet import Block, Line, Song, SongMeta, doubts, organize_blocks, parse_sheet_text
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
            lines.append(Line("chords", convert_musical_text(line.text, request), unsure))
        result.append(replace(block, lines=lines))
    return result


def _filename(meta: SongMeta, singer: str, key: str) -> str:
    safe = re.sub(r'[\\/:*?"<>|]+', "", f"{meta.title} - {singer} - Tom {key}").strip()
    return f"{safe}.docx"


def create_sheets(meta: SongMeta, text: str, chords_key: str, singers: list[tuple[str, str]],
                  require_link: bool = True) -> list[SheetFile]:
    """Uma cifra por pessoa que canta, cada uma no seu tom, sempre numa só página."""
    if not meta.title.strip():
        raise InvalidConversionRequestError("Indique o nome da música.")
    if require_link and not meta.link.strip():
        raise InvalidConversionRequestError("Ponha o link da música (YouTube, Spotify...). É obrigatório.")
    if not text.strip():
        raise InvalidConversionRequestError("Cole a letra com os acordes.")
    if not singers:
        raise InvalidConversionRequestError("Escolha pelo menos uma pessoa que canta e o tom.")
    blocks = organize_blocks(parse_sheet_text(text, chords_key))
    files = []
    for singer, key in singers:
        song_blocks = transpose_blocks(blocks, chords_key, key)
        song = Song(replace(meta, singer=singer, singer_key=key), song_blocks)
        data, report = build_sheet_docx(song)
        files.append(SheetFile(singer, key, _filename(meta, singer, key), data, report, tuple(doubts(song_blocks))))
    return files


def read_existing_docx(file_data: bytes) -> tuple[SongMeta, str, str]:
    """Lê um Word antigo do grupo: devolve os dados do cabeçalho, o texto da cifra e o tom dos acordes."""
    from docx import Document
    document = Document(io.BytesIO(file_data))
    header = document.sections[0].header
    texts = [p.text.strip() for p in header.paragraphs if p.text.strip()]
    meta = SongMeta(title=texts[0] if texts else "")
    chords_key = ""
    for text in texts[1:]:
        artist = ARTIST_RE.search(text)
        if artist:
            meta.artist, meta.original_key = artist.group(1), artist.group(2)
            meta.bpm, meta.time_signature = artist.group(3) or "", artist.group(4) or "4/4"
            continue
        singer = SINGER_RE.match(text)
        if singer and not text.lower().startswith("link"):
            meta.singer, meta.singer_key = singer.group(1), singer.group(2)
            chords_key = singer.group(2)
    for rel in header.part.rels.values():
        if rel.reltype.endswith("/hyperlink"):
            meta.link = rel.target_ref
            break
    lines = []
    for paragraph in document.paragraphs:
        parts = paragraph.text.split("\n")
        if len(parts) > 1:
            parts = [part for part in parts if part.strip()]
        lines.extend(parts)
    return meta, "\n".join(lines), chords_key or meta.original_key


def detect_key(text: str) -> str | None:
    """O Cifra Club escreve 'Tom: G' no início da cifra."""
    match = re.search(rf"^\s*Tom\s*:\s*{KEY}\s*$", text, re.IGNORECASE | re.MULTILINE)
    return match.group(1) if match else None


def standardize_docx(file_data: bytes, singers: list[tuple[str, str]] | None = None,
                     link: str = "") -> list[SheetFile]:
    meta, text, chords_key = read_existing_docx(file_data)
    if link.strip():
        meta.link = link.strip()
    if not chords_key:
        raise InvalidConversionRequestError("Não encontrei o tom no cabeçalho (ex.: 'Ap Daniela – Tom F').")
    singers = singers or [(meta.singer, chords_key)]
    return create_sheets(meta, text, chords_key, singers, require_link=False)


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
