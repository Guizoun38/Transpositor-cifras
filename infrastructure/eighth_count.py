"""Contagem em colcheias no Word, a roxo e em letra mínima, por cima dos compassos: 1 & 2 & 3 & 4 & nos de
8 posições (4/4) e 1 & 2 & 3 & nos de 6 posições (3/4 e 6/8).

Regras do Gui: cada número fica por cima do seu acorde ou da sua /, sem afastar as barras, e a explicação vai no
rodapé. A contagem é sempre refeita a partir dos acordes: por isso continua alinhada depois de transpor (C -> C#),
de passar a números ou de editar a cifra.
"""
import copy
import io
import re

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph

from domain.bars import COUNTS, eighth_marks, is_eighth_count, split_bars
from infrastructure.chord_align import available, note_width, text_width
from infrastructure.docx_notes import run_groups

RELATION = qn("r:id").removesuffix("id")
PURPLE = RGBColor(0x77, 0x20, 0x6D)
COUNT_SIZE = 5
COUNT_LINE = 5.5
LEGEND = {time: f"{' '.join(count)} – Compasso {time} contado em colcheias: {len(count)} posições, cada / = 1 colcheia"
          for time, count in COUNTS.items()}
LEGEND_END = "Só os compassos com a contagem por cima se leem em colcheias; nos outros, cada / = 1 tempo"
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


def _music(paragraph, size: float) -> tuple[str, list[tuple[int, float]]]:
    """A linha sem as indicações a roxo, e a largura que cada indicação ocupa: (posição no texto, largura)."""
    text, widths = "", []
    for note, runs in run_groups(paragraph):
        if note:
            widths.append((len(text), sum(note_width(run.text, run.font.size.pt if run.font.size else size) for run in runs)))
        else:
            text += "".join(run.text for run in runs)
    return text, widths


def _put_count(paragraph, size: float, time_signature: str):
    text, notes = _music(paragraph, size)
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
    for start, end, mark in eighth_marks(text, time_signature):
        centre = (text_width(text[:start], size) + text_width(text[:end], size)) / 2
        centre += sum(width for position, width in notes if position <= start)
        look.tab_stops.add_tab_stop(Pt(left + centre), WD_TAB_ALIGNMENT.CENTER)
        line += "\t" + mark
    run = count.add_run(line)
    run.font.size, run.font.color.rgb = Pt(COUNT_SIZE), PURPLE
    run.font.bold = run.font.italic = False


def _split(paragraph, size: float, width: float) -> list:
    """Se os compassos não cabem na coluna, passam para a linha de baixo (senão a contagem ficava torta)."""
    if any(note for note, _ in run_groups(paragraph)):  # não se parte: a indicação perdia o sítio
        return [paragraph]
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


def _own_footer(section, source):
    """Dá à secção um rodapé só dela, igual ao que estava a herdar."""
    footer = section.footer
    footer.is_linked_to_previous = False
    for child in list(footer._element):
        footer._element.remove(child)
    for child in source._element.iterchildren():
        element = copy.deepcopy(child)
        for node in element.iter():
            for name, value in node.attrib.items():
                if name.startswith(RELATION) and value in source.part.rels:
                    rel = source.part.rels[value]
                    target = rel.target_ref if rel.is_external else rel.target_part
                    node.set(name, footer.part.relate_to(target, rel.reltype, is_external=rel.is_external))
        footer._element.append(element)


def _write_legend(footer, wanted: list[str]):
    paragraphs = footer.paragraphs
    present = [p for p in paragraphs if p.text.lstrip("*").strip() in (*LEGEND.values(), LEGEND_END)]
    if [p.text.lstrip("*").strip() for p in present] == wanted:
        return
    for paragraph in present:
        paragraph._p.getparent().remove(paragraph._p)
    if not wanted:
        return
    style = next((p.style for p in reversed(paragraphs) if p.text.strip()), None)
    for text in wanted:
        paragraph = footer.add_paragraph(style=style)
        paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(0)
        paragraph.add_run("*")
        paragraph.add_run(text).font.color.rgb = PURPLE


def _refresh_legend(sections, times: list[set[str]]):
    """No rodapé de cada música (secção), uma linha por cada tipo de contagem que ela usa. Sem contagem, nenhuma."""
    times = list(times)
    for index in range(1, len(sections)):  # secções na mesma página partilham o rodapé
        if sections[index].start_type == WD_SECTION.CONTINUOUS:
            start = index - 1
            while start and sections[start].start_type == WD_SECTION.CONTINUOUS:
                start -= 1
            joined = times[start] | times[index]
            times[start:index + 1] = [joined] * (index + 1 - start)
    linked = [bool(index) and section.footer.is_linked_to_previous for index, section in enumerate(sections)]
    for index in range(len(sections) - 1, 0, -1):
        if linked[index] and times[index] != times[index - 1]:
            owner = index - 1
            while linked[owner]:
                owner -= 1
            _own_footer(sections[index], sections[owner].footer)
            linked[index] = False
    for section, inherits, used in zip(sections, linked, times):
        if not inherits:
            _write_legend(section.footer, [text for time, text in LEGEND.items() if time in used] + ([LEGEND_END] if used else []))


def refresh_document(document) -> bool:
    """Refaz a contagem no Word aberto. Diz se mudou alguma coisa."""
    if not available():
        return False
    changed = False
    sections = list(document.sections)
    times = [set() for _ in sections]
    current = 0
    for element in [e for e in document.element.body.iterchildren() if e.tag == qn("w:p")]:
        paragraph = Paragraph(element, document._body)
        index = min(current, len(sections) - 1)
        section = sections[index]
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
        if not _is_plain(paragraph):
            continue
        size, time_signature = _size(paragraph), _time_signature(section)
        if not eighth_marks(_music(paragraph, size)[0], time_signature):
            continue
        for line in _split(paragraph, size, _column_width(section)):
            if eighth_marks(_music(line, size)[0], time_signature):
                _put_count(line, size, time_signature)
        changed = True
        times[index].add(time_signature)
    if changed:
        _refresh_legend(sections, times)
    return changed


def refresh_counts(data: bytes) -> bytes:
    document = Document(io.BytesIO(data))
    if not refresh_document(document):
        return data
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()
