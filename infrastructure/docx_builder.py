"""Gera a cifra em Word no padrão do grupo, a partir do modelo tirado das cifras do Gui.

O modelo (assets/modelo_cifra.docx) traz os estilos dele: "Título" no cabeçalho,
"Notas" para os acordes, "Letra" para a letra, "Indicacoes" para as anotações de
dinâmica e "Nota Rodape" para a legenda. A cifra fica sempre numa só página.
"""
import io
import math
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK, WD_COLOR_INDEX
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from domain.annotations import pieces
from domain.bars import eighth_marks, split_bars
from domain.column_break import choose_column_break
from infrastructure.chord_align import chord_positions, note_width, text_width
from infrastructure.docx_notes import NOTE_SIZE, add_note
from infrastructure.eighth_count import COUNT_LINE, fits_column, refresh_document
from domain.sheet import Block, Song, artist_line, song_map, without_annotations, without_lyric_annotations

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "modelo_cifra.docx"
DYNAMICS_COLOR = RGBColor(0x77, 0x20, 0x6D)
# Tamanhos das cifras do Gui: acordes e letra 10 pt, títulos dos blocos 11 pt.
# Só se encolhe para caber numa página, e nunca abaixo de 9 pt.
FONT_SIZES = (10, 9.5, 9)
LEGEND = [
    ("*", "Roxo – Indicações da dinâmica da música (1ªx = Primeira vez; Se aplica a todos os números que têm esse sinal logo após)"),
    ("", "*|///| - Compasso"),
    ("", "*/ - Tempo do compasso"),
]
CM_TO_PT = 28.3465
# Área útil real: o cabeçalho (4 linhas) e o rodapé (3 linhas) empurram o texto
# para lá das margens do modelo.
BODY_HEIGHT_CM = 29.7 - 3.3 - 1.8
TAB_CHARS = 6
MAP_LINE_CM = 0.45
MAP_CHARS_PER_LINE = 110
COUNT_LEGEND_CM = 0.75
# Medida com o medley do Gui (Santidade + Primeira essência + ...): com os blocos colados, as linhas
# ocupam menos do que a conta geral diz.
MEDLEY_FACTOR = 0.93


@dataclass
class BuildReport:
    font_size: float
    fits_one_page: bool
    column_break_before: str = ""


def map_lines(blocks: list[Block]) -> int:
    text = song_map(blocks)
    return max(1, math.ceil((len(text) + 6) / MAP_CHARS_PER_LINE)) if text else 0


def column_capacity(blocks: list[Block] | None = None, with_map: bool = True, time_signature: str = "4/4") -> float:
    height = BODY_HEIGHT_CM
    if with_map and blocks:
        height -= MAP_LINE_CM * map_lines(blocks)
    if any(eighth_marks(line.text, time_signature) for block in blocks or [] for line in block.lines if line.kind == "chords"):
        height -= COUNT_LEGEND_CM  # as duas linhas do rodapé que explicam a contagem
    return height * CM_TO_PT * 0.95


def chars_per_line(size: float) -> int:
    return int(_column_width_pt() / (size * 0.47))


def block_heights(blocks: list[Block], size: float, time_signature: str = "4/4") -> list[float]:
    width = chars_per_line(size)
    heights = []
    medley = any(block.song for block in blocks)
    for index, block in enumerate(blocks):
        height = _block_height(block, size, width, time_signature)
        if medley:  # nos medleys os blocos ficam colados, como nas cifras do Gui
            height = (height - size * 0.7) * MEDLEY_FACTOR
        if _starts_song(blocks, index):  # nome da música do medley (e uma linha em branco antes)
            height += (size + 1) * 1.22 * (2 if index else 1)
        heights.append(height)
    return heights


def _starts_song(blocks: list[Block], index: int) -> bool:
    return bool(blocks[index].song) and (index == 0 or blocks[index - 1].song != blocks[index].song)


def _column_width_pt() -> float:
    return (21.0 - 1.9 - 1.9 - 1.25) / 2 * CM_TO_PT


def _visible_length(text: str) -> int:
    return len(text.replace("\t", " " * TAB_CHARS))


def _block_height(block: Block, size: float, chars_per_line: int, time_signature: str = "4/4") -> float:
    lyric_line = size * 1.22 * 1.15
    chord_line = size * 1.22
    title = block.title + (f" {block.mark}" if block.mark else "")
    height = (size + 1) * 1.22 * max(1, math.ceil(len(title) / chars_per_line)) + size * 0.7
    for item in block.lines:
        if item.kind == "note":
            continue
        if item.kind == "chords":
            counted = eighth_marks(item.text, time_signature)
            rows = split_bars(item.text, fits_column(size, _column_width_pt())) if counted else [item.text]
            height += chord_line * len(rows) + COUNT_LINE * sum(bool(eighth_marks(row, time_signature)) for row in rows)
        elif item.kind == "mark":
            height += chord_line * max(1, math.ceil(len(item.text) / chars_per_line))
        else:
            height += max(1, math.ceil(_visible_length(item.text) / chars_per_line)) * lyric_line
    return height


def fits_one_page(blocks: list[Block], size: float, time_signature: str = "4/4") -> bool:
    column_height = column_capacity(blocks, time_signature=time_signature)
    column, used = 0, 0.0
    for height in block_heights(blocks, size, time_signature):
        if used and used + height > column_height:
            column, used = column + 1, 0.0
        used += height
        while used > column_height:
            column, used = column + 1, used - column_height
        if column > 1:
            return False
    return True


def choose_font_size(blocks: list[Block], time_signature: str = "4/4") -> BuildReport:
    for size in FONT_SIZES:
        if fits_one_page(blocks, size, time_signature):
            return BuildReport(size, True)
    return BuildReport(FONT_SIZES[-1], False)


def _add_hyperlink(paragraph, url, text):
    rel_id = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel_id)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    style = OxmlElement("w:rStyle")
    style.set(qn("w:val"), "Hyperlink")
    props.append(style)
    run.append(props)
    text_el = OxmlElement("w:t")
    text_el.text = text
    run.append(text_el)
    link.append(run)
    paragraph._p.append(link)


def _add_line(paragraph, text: str, notes, size: float):
    """A linha com as indicações a roxo no sítio delas: "Eb break"."""
    for index, piece in pieces(text, notes):
        if index is None:
            paragraph.add_run(piece)
        else:
            add_note(paragraph, f" {piece}" if index else f"{piece} ", size)


def _aligned_chords(paragraph, chords: str, lyric: str, size: float, notes=()):
    """Cada acorde numa tabulação por cima da sílaba certa (a Calibri não tem letras da mesma largura)."""
    positions = chord_positions(chords, lyric, size)
    if not positions:
        _add_line(paragraph, chords, notes, size)
        return
    if notes:
        _aligned_with_notes(paragraph, positions, notes, size)
        return
    text = ""
    for x, chord in positions:
        if x < 0.5 and not text:
            text = chord  # acorde logo no início da linha
            continue
        paragraph.paragraph_format.tab_stops.add_tab_stop(Pt(x))
        text += "\t" + chord
    paragraph.add_run(text)


def _aligned_with_notes(paragraph, positions, notes, size: float):
    """Como _aligned_chords, mas cada indicação vem logo a seguir ao seu acorde e empurra o seguinte se não couber."""
    after = {index: [text for i, text in notes if i == index] for index, _ in notes}
    end = 0.0
    for text in after.get(0, []):
        add_note(paragraph, f"{text} ", size)
        end += note_width(f"{text} ", min(NOTE_SIZE, size))
    for index, (x, chord) in enumerate(positions, 1):
        if x >= 0.5 or end:
            x = max(x, end + (3 if end else 0))
            paragraph.paragraph_format.tab_stops.add_tab_stop(Pt(x))
            chord = "\t" + chord
        paragraph.add_run(chord)
        end = x + text_width(chord.strip(), size)
        for text in after.get(index, []):
            add_note(paragraph, f" {text}", size)
            end += note_width(f" {text}", min(NOTE_SIZE, size))


def _tight(paragraph):
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    return paragraph


def _write_header(document, section, song: Song):
    meta = song.meta
    header = section.header
    title = _tight(header.paragraphs[0])
    title.style = document.styles["Título"]
    title.add_run(meta.title)
    line = _tight(header.add_paragraph(style="Normal"))
    line.add_run("Artista/Banda: ").bold = True
    who = artist_line(meta.artist, meta.author)
    if " · Autor: " in who:  # regra do Gui: "Autor:" a negrito, como "Artista/Banda:"
        artist, author = who.split("Autor: ", 1)
        line.add_run(artist).italic = True
        line.add_run("Autor: ").bold = True
        who = author
    details = f"{who} - Tom {meta.original_key}" if meta.original_key else who
    if meta.bpm:
        details += f"; Bpm {meta.bpm}"
    if meta.time_signature:
        details += f"; {meta.time_signature}"
    line.add_run(details).italic = True
    link = _tight(header.add_paragraph(style="Normal"))
    link.add_run("Link: ").bold = True
    if meta.link:
        _add_hyperlink(link, meta.link, "Botão para link da música")
    singer = _tight(header.add_paragraph(style="Normal"))
    singer.add_run(f"{meta.singer} – ").bold = True
    key = singer.add_run(f"Tom {meta.singer_key}")
    key.bold = True
    key.font.highlight_color = WD_COLOR_INDEX.YELLOW
    route = song_map(song.blocks)
    if route:
        line = _tight(header.add_paragraph(style="Normal"))
        label = line.add_run("Mapa: ")
        label.bold = True
        label.font.size = Pt(9)
        line.add_run(route).font.size = Pt(9)


def _write_footer(document, section):
    footer = section.footer
    for index, (star, text) in enumerate(LEGEND):
        paragraph = footer.paragraphs[0] if index == 0 else footer.add_paragraph()
        paragraph.style = document.styles["Nota Rodape"]
        _tight(paragraph)
        if star:
            paragraph.add_run(star)
            paragraph.add_run(text).font.color.rgb = DYNAMICS_COLOR
        else:
            paragraph.add_run(text)


def build_sheet_docx(song: Song) -> tuple[bytes, BuildReport]:
    time_signature = song.meta.time_signature.strip() or "4/4"
    report = choose_font_size(song.blocks, time_signature)
    size = report.font_size
    document = Document(str(TEMPLATE))
    section = document.sections[0]
    for name in ("Notas", "Letra"):
        document.styles[name].font.size = Pt(size)
    _write_header(document, section, song)
    _write_footer(document, section)
    break_at = None
    if report.fits_one_page:
        break_at = choose_column_break([block.name for block in song.blocks],
                                       block_heights(song.blocks, size, time_signature),
                                       column_capacity(song.blocks, time_signature=time_signature))
    if break_at is not None:
        report.column_break_before = song.blocks[break_at].title
    for index, block in enumerate(song.blocks):
        new_song = _starts_song(song.blocks, index)
        if new_song:
            # Medley: o nome da música a negrito e realçado a amarelo, como nas cifras do Gui,
            # com uma linha em branco antes (menos na primeira).
            if index and index != break_at:
                _tight(document.add_paragraph(style="Letra"))
            name = _tight(document.add_paragraph(style="Normal"))
            if index == break_at:
                name.add_run().add_break(WD_BREAK.COLUMN)
            name.paragraph_format.keep_with_next = True
            run = name.add_run(block.song)
            run.bold = True
            run.font.size = Pt(size + 1)
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW
        title = document.add_paragraph(style="Normal")
        _tight(title)
        if index == break_at and not new_song:
            title.add_run().add_break(WD_BREAK.COLUMN)
        elif index and not new_song and not block.song:
            title.paragraph_format.space_before = Pt(size * 0.7)
        run = title.add_run(block.title)
        run.bold = True
        run.font.size = Pt(size + 1)
        if block.mark:
            add_note(title, f" {block.mark}", size)
        paragraphs = [title]
        lines = [line for line in block.lines if line.kind != "note"]
        for index, line in enumerate(lines):
            if line.kind == "mark":
                paragraph = _tight(document.add_paragraph(style="Letra"))
                add_note(paragraph, line.text, size)
                paragraphs.append(paragraph)
                continue
            style = "Notas" if line.kind == "chords" else "Letra"
            paragraph = _tight(document.add_paragraph(style=style))
            following = lines[index + 1] if index + 1 < len(lines) else None
            if line.kind == "chords" and following is not None and following.kind == "lyrics":
                _aligned_chords(paragraph, without_annotations(line.text), without_lyric_annotations(following.text), size, line.notes)
            else:
                text = without_annotations(line.text) if line.kind == "chords" else without_lyric_annotations(line.text)
                _add_line(paragraph, text, line.notes, size)
            paragraphs.append(paragraph)
        for paragraph in paragraphs[:-1]:
            paragraph.paragraph_format.keep_with_next = True
    refresh_document(document)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue(), report
