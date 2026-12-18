"""Gera a cifra em Word no padrão do grupo: A4, duas colunas, uma só página."""
import io
import math
import re
from dataclasses import dataclass

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_COLOR_INDEX
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from domain.sheet import Block, Song

CHORD_COLOR = RGBColor(0xBF, 0x4E, 0x14)
DYNAMICS_COLOR = RGBColor(0x70, 0x30, 0xA0)
FONT = "Calibri"
FONT_SIZES = (12, 11.5, 11, 10.5, 10, 9.5, 9)  # 9 pt é o mínimo: abaixo disso fica difícil de ler
PAGE_W, PAGE_H = 21.0, 29.7
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM, COLUMN_GAP = 1.3, 3.0, 1.9, 1.0
LEGEND = [
    "*Roxo – Indicações da dinâmica da música (1ªx = Primeira vez; Se aplica a todos os números que têm esse sinal logo após)",
    "*|///| - Compasso",
    "*/ - Tempo do compasso",
]
UNSURE_LEGEND = "*Verde – Acorde ou bloco por confirmar"
CM_TO_PT = 28.3465


@dataclass
class BuildReport:
    font_size: float
    fits_one_page: bool


def _block_height(block: Block, size: float, chars_per_line: int) -> float:
    line = size * 1.22
    height = (size + 1) * 1.22 + size * 0.7
    for item in block.lines:
        rows = 1 if item.kind == "chords" else max(1, math.ceil(len(item.text) / chars_per_line))
        height += rows * line
    return height


def fits_one_page(blocks: list[Block], size: float) -> bool:
    column_height = (PAGE_H - MARGIN_TOP - MARGIN_BOTTOM) * CM_TO_PT * 0.95
    column_width = (PAGE_W - 2 * MARGIN_X - COLUMN_GAP) / 2 * CM_TO_PT
    chars_per_line = int(column_width / (size * 0.47))
    column, used = 0, 0.0
    for block in blocks:
        height = _block_height(block, size, chars_per_line)
        if used and used + height > column_height:
            column, used = column + 1, 0.0
        used += height
        while used > column_height:
            column, used = column + 1, used - column_height
        if column > 1:
            return False
    return True


def choose_font_size(blocks: list[Block]) -> BuildReport:
    for size in FONT_SIZES:
        if fits_one_page(blocks, size):
            return BuildReport(size, True)
    return BuildReport(FONT_SIZES[-1], False)


def _style(document, name, size, color=None, bold=False):
    styles = document.styles
    style = styles[name] if name in [s.name for s in styles] else styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = styles["Normal"]
    style.font.name = FONT
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)
    style.font.size = Pt(size)
    style.font.bold = bold
    if color is not None:
        style.font.color.rgb = color
    style.paragraph_format.space_before = Pt(0)
    style.paragraph_format.space_after = Pt(0)
    style.paragraph_format.line_spacing = 1.0
    return style


def _add_hyperlink(paragraph, url, text):
    rel_id = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel_id)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    style = OxmlElement("w:rStyle")
    style.set(qn("w:val"), "Hyperlink")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    props.extend([style, color, underline])
    run.append(props)
    text_el = OxmlElement("w:t")
    text_el.text = text
    run.append(text_el)
    link.append(run)
    paragraph._p.append(link)


def _write_header(section, song: Song):
    meta = song.meta
    header = section.header
    first = header.paragraphs[0]
    title = first.add_run(meta.title)
    title.bold = True
    title.font.size = Pt(16)
    line = header.add_paragraph()
    line.add_run("Artista/Banda: ").bold = True
    details = f"{meta.artist} – Tom {meta.original_key}" if meta.original_key else meta.artist
    if meta.bpm:
        details += f"; Bpm {meta.bpm}"
    if meta.time_signature:
        details += f"; {meta.time_signature}"
    line.add_run(details).italic = True
    link = header.add_paragraph()
    link.add_run("Link: ").bold = True
    if meta.link:
        _add_hyperlink(link, meta.link, "Botão para link da música")
    singer = header.add_paragraph()
    singer.add_run(f"{meta.singer} – ").bold = True
    key = singer.add_run(f"Tom {meta.singer_key}")
    key.bold = True
    key.font.highlight_color = WD_COLOR_INDEX.YELLOW
    for paragraph in header.paragraphs:
        paragraph.paragraph_format.space_after = Pt(0)


def _write_footer(section, has_unsure):
    footer = section.footer
    lines = LEGEND + ([UNSURE_LEGEND] if has_unsure else [])
    for index, text in enumerate(lines):
        paragraph = footer.paragraphs[0] if index == 0 else footer.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(0)
        run = paragraph.add_run(text)
        run.italic = True
        run.font.size = Pt(7.5)
        if text.startswith("*Roxo"):
            run.font.color.rgb = DYNAMICS_COLOR
        if text.startswith("*Verde"):
            run.font.highlight_color = WD_COLOR_INDEX.BRIGHT_GREEN


def _add_runs(paragraph, text, unsure=()):
    """Escreve o texto, com dúvidas a verde e indicações entre parênteses a roxo."""
    marks = []
    for match in re.finditer(r"\([^)]*\)", text):
        marks.append((match.start(), match.end(), "note"))
    position = 0
    for chord in unsure:
        match = re.compile(rf"(?<!\S){re.escape(chord)}(?=\s|\||$)").search(text, position)
        if match:
            marks.append((match.start(), match.end(), "unsure"))
            position = match.end()
    marks.sort()
    cursor = 0
    for start, end, kind in marks:
        if start < cursor:
            continue
        if start > cursor:
            paragraph.add_run(text[cursor:start])
        run = paragraph.add_run(text[start:end])
        if kind == "note":
            run.font.color.rgb = DYNAMICS_COLOR
            run.italic = True
        else:
            run.font.highlight_color = WD_COLOR_INDEX.BRIGHT_GREEN
        cursor = end
    if cursor < len(text):
        paragraph.add_run(text[cursor:])


def build_sheet_docx(song: Song) -> tuple[bytes, BuildReport]:
    report = choose_font_size(song.blocks)
    size = report.font_size
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(PAGE_W), Cm(PAGE_H)
    section.left_margin = section.right_margin = Cm(MARGIN_X)
    section.top_margin, section.bottom_margin = Cm(MARGIN_TOP), Cm(MARGIN_BOTTOM)
    section.header_distance, section.footer_distance = Cm(0.8), Cm(0.5)
    columns = section._sectPr.find(qn("w:cols"))
    if columns is None:
        columns = OxmlElement("w:cols")
        section._sectPr.append(columns)
    columns.set(qn("w:num"), "2")
    columns.set(qn("w:space"), str(int(COLUMN_GAP * 567)))
    _style(document, "Normal", size)
    _style(document, "Secção", size + 1, bold=True)
    _style(document, "Notas", size, CHORD_COLOR)
    _style(document, "Letra", size, RGBColor(0, 0, 0))
    has_unsure = any(block.unsure_name or any(line.unsure for line in block.lines) for block in song.blocks)
    _write_header(section, song)
    _write_footer(section, has_unsure)
    body = document.paragraphs[0] if document.paragraphs else None
    for index, block in enumerate(song.blocks):
        title = body if (index == 0 and body is not None) else document.add_paragraph()
        title.style = document.styles["Secção"]
        if index:
            title.paragraph_format.space_before = Pt(size * 0.7)
        title_run = title.add_run(block.title)
        if block.unsure_name:
            title_run.font.highlight_color = WD_COLOR_INDEX.BRIGHT_GREEN
        if block.note:
            title.add_run(" ")
            note = title.add_run(block.note)
            note.font.color.rgb = DYNAMICS_COLOR
            note.italic = True
        paragraphs = [title]
        for line in block.lines:
            style = {"chords": "Notas", "lyrics": "Letra", "note": "Letra"}[line.kind]
            paragraph = document.add_paragraph(style=style)
            _add_runs(paragraph, line.text, line.unsure)
            paragraphs.append(paragraph)
        for paragraph in paragraphs[:-1]:
            paragraph.paragraph_format.keep_with_next = True
    output = io.BytesIO()
    document.save(output)
    return output.getvalue(), report
