"""Contagem em colcheias no Word: 1 & 2 & 3 & 4 & a roxo e em letra mínima, por cima dos compassos de 8 posições.

Regras do Gui: cada número fica por cima do seu acorde ou da sua /, sem afastar as barras, e a explicação vai no
rodapé. A contagem é sempre refeita a partir dos acordes: por isso continua alinhada depois de transpor (C -> C#),
de passar a números ou de editar a cifra.
"""
import copy
import io
import re

from docx import Document
from docx.enum.text import WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph

from domain.bars import eighth_marks, is_eighth_count, split_bars
from infrastructure.chord_align import available, text_width

PURPLE = RGBColor(0x77, 0x20, 0x6D)
COUNT_SIZE = 5
COUNT_LINE = 5.5
LEGEND = (
    "1 & 2 & 3 & 4 & – Compasso 4/4 contado em colcheias: 8 posições, cada / = 1 colcheia",
    "Só os compassos com a contagem por cima se leem em colcheias; nos outros, cada / = 1 tempo",
)
TIME_RE = re.compile(r"\b(\d{1,2}/\d{1,2})\b")


def fits_column(size: float, width: float):
    return lambda text: not available() or text_width(text, size) <= width


def _size(paragraph) -> float:
    size = next((run.font.size for run in paragraph.runs if run.font.size), None)
    style = paragraph.style
    while size is None and style is not None:
        size, style = style.font.size, style.base_style
    return size.pt if size else 10


def _column_width(section) -> float:
    width = (section.page_width - section.left_margin - section.right_margin) / 12700
    columns = section._sectPr.find(qn("w:cols"))
    count = int(columns.get(qn("w:num")) or 1) if columns is not None else 1
    space = float(columns.get(qn("w:space")) or 720) / 20 if columns is not None else 0
    return (width - space * (count - 1)) / count


def _time_signature(section) -> str:
    for paragraph in section.header.paragraphs:
        if re.search(r"artista|banda|bpm", paragraph.text, re.I) and (found := TIME_RE.search(paragraph.text)):
            return found.group(1)
    return "4/4"


def _put_count(paragraph, size: float):
    text = paragraph.text
    indent = paragraph.paragraph_format.left_indent
    left = indent.pt if indent else 0
    count = paragraph.insert_paragraph_before(style=paragraph.style)
    look = count.paragraph_format
    look.left_indent = indent
    look.space_before, look.space_after = paragraph.paragraph_format.space_before, Pt(0)
    paragraph.paragraph_format.space_before = Pt(0)
    look.line_spacing_rule, look.line_spacing = WD_LINE_SPACING.EXACTLY, Pt(COUNT_LINE)
    look.keep_with_next = True
    line = ""
    for start, end, mark in eighth_marks(text):
        centre = (text_width(text[:start], size) + text_width(text[:end], size)) / 2
        look.tab_stops.add_tab_stop(Pt(left + centre), WD_TAB_ALIGNMENT.CENTER)
        line += "\t" + mark
    run = count.add_run(line)
    run.font.size, run.font.color.rgb = Pt(COUNT_SIZE), PURPLE
    run.font.bold = run.font.italic = False


def _split(paragraph, size: float, width: float) -> list:
    """Se os compassos não cabem na coluna, passam para a linha de baixo (senão a contagem ficava torta)."""
    lines = split_bars(paragraph.text, fits_column(size, width))
    if len(lines) == 1:
        return [paragraph]
    result = [paragraph]
    for _ in lines[1:]:
        element = copy.deepcopy(paragraph._p)
        properties = element.find(qn("w:pPr"))
        for section in properties.findall(qn("w:sectPr")) if properties is not None else []:
            properties.remove(section)
        result[-1]._p.addnext(element)
        result.append(Paragraph(element, paragraph._parent))
    own = paragraph._p.pPr.find(qn("w:sectPr")) if paragraph._p.pPr is not None else None
    if own is not None:  # o fim da secção fica na última linha
        result[-1]._p.get_or_add_pPr().append(own)
    for item, text in zip(result, lines):
        item.runs[0].text = text
        for run in item.runs[1:]:
            run._r.getparent().remove(run._r)
        if item is not result[-1]:
            item.paragraph_format.keep_with_next = True
        if item is not result[0]:
            item.paragraph_format.space_before = Pt(0)
    return result


def _is_plain(paragraph) -> bool:
    """Linha só de compassos, sem tabulações, quebras nem o nome do bloco à frente."""
    text = paragraph.text
    return text.lstrip().startswith("|") and not re.search(r"[\t\n]", text) and len(paragraph._p.findall(qn("w:r"))) == len(paragraph.runs) \
        and paragraph._p.find(qn("w:hyperlink")) is None


def _refresh_legend(document, wanted: bool):
    for index, section in enumerate(document.sections):
        footer = section.footer
        if index and footer.is_linked_to_previous:
            continue
        paragraphs = footer.paragraphs
        present = [p for p in paragraphs if p.text.lstrip("*").strip() in LEGEND]
        if wanted and len(present) == len(LEGEND):
            continue
        for paragraph in present:
            paragraph._p.getparent().remove(paragraph._p)
        if not wanted:
            continue
        style = next((p.style for p in reversed(paragraphs) if p.text.strip()), None)
        for text in LEGEND:
            paragraph = footer.add_paragraph(style=style)
            paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(0)
            paragraph.add_run("*")
            paragraph.add_run(text).font.color.rgb = PURPLE


def refresh_document(document) -> bool:
    """Refaz a contagem no Word aberto. Diz se mudou alguma coisa."""
    if not available():
        return False
    changed = counted = False
    sections = list(document.sections)
    current = 0
    for element in [e for e in document.element.body.iterchildren() if e.tag == qn("w:p")]:
        paragraph = Paragraph(element, document._body)
        section = sections[min(current, len(sections) - 1)]
        properties = element.find(qn("w:pPr"))
        ends_section = properties is not None and properties.find(qn("w:sectPr")) is not None
        if ends_section:
            current += 1
        if is_eighth_count(paragraph.text) and not ends_section:
            following = element.getnext()
            if following is not None and following.tag == qn("w:p"):  # devolve o espaço que era da linha de baixo
                below, before = Paragraph(following, document._body), paragraph.paragraph_format.space_before
                if before is not None and "|" in below.text:
                    below.paragraph_format.space_before = before
            element.getparent().remove(element)
            changed = True
            continue
        if not _is_plain(paragraph) or not eighth_marks(paragraph.text) or _time_signature(section) != "4/4":
            continue
        size = _size(paragraph)
        for line in _split(paragraph, size, _column_width(section)):
            if eighth_marks(line.text):
                _put_count(line, size)
        changed = counted = True
    if counted or changed:
        _refresh_legend(document, counted)
    return changed


def refresh_counts(data: bytes) -> bytes:
    document = Document(io.BytesIO(data))
    if not refresh_document(document):
        return data
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()
