"""Evento: junta várias cifras num só Word para enviar à equipa de louvor.

Cada cifra fica na sua secção, com o seu cabeçalho (nome, artista, link, quem canta e o tom), tal
como nos ficheiros de domingo do Gui. O nome do ficheiro segue o modelo da pasta Eventos:
AAAA-MM-DD_[Nome do evento]_Acordes.docx ou _Nashville.docx (números).
"""
import copy
import datetime as dt
import io
import re

from docx import Document
from docx.enum.section import WD_SECTION
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml.ns import qn

from application.models import ConversionRequest
from application.sheet_creation import read_docx_songs
from application.use_cases import process_document
from domain.errors import InvalidConversionRequestError
from domain.models import ConversionMode
from infrastructure.eighth_count import refresh_document

R_ID = qn("r:id")


def next_sunday(today: dt.date | None = None) -> dt.date:
    """O domingo que está para vir (se hoje for domingo, é hoje)."""
    today = today or dt.date.today()
    return today + dt.timedelta(days=(6 - today.weekday()) % 7)


def event_filename(date: dt.date, name: str, numbers: bool) -> str:
    name = re.sub(r'[\\/:*?"<>|]+', "", name).strip() or "Evento"
    name = re.sub(r"[\s_]+", "_", name)  # espaços viram "_": Culto de Domingo -> Culto_de_Domingo
    return f"{date:%Y-%m-%d}_{name}_{'Nashville' if numbers else 'Acordes'}.docx"


def sheet_key(file_data: bytes) -> str:
    """O tom em que os acordes da cifra estão: o de quem canta, no cabeçalho."""
    songs = read_docx_songs(file_data)
    return songs[0][2] if songs else ""


def to_numbers(file_data: bytes) -> bytes:
    key = sheet_key(file_data)
    if not key:
        raise InvalidConversionRequestError("Não encontrei o tom no cabeçalho de uma das cifras.")
    request = ConversionRequest(ConversionMode.CHORDS_TO_NASHVILLE, key.rstrip("m") if len(key) > 1 and key.endswith("m") else key, None)
    return process_document(file_data, ".docx", request)


def numbers_filename(filename: str) -> str:
    """'Música - Ministro - Tom G.docx' -> 'Música - Ministro - Tom G - Nashville.docx'."""
    return f"{filename.removesuffix('.docx')} - Nashville.docx"


def _copy_links(element, source_part, target_part):
    """As hiperligações (o 'Botão para link da música') apontam para relações da parte de origem."""
    for node in element.iter():
        rel_id = node.get(R_ID)
        if rel_id and rel_id in source_part.rels:
            rel = source_part.rels[rel_id]
            if rel.reltype == RELATIONSHIP_TYPE.HYPERLINK:
                node.set(R_ID, target_part.relate_to(rel.target_ref, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))


def _body_elements(document):
    for element in document.element.body.iterchildren():
        if element.tag == qn("w:sectPr"):
            continue
        element = copy.deepcopy(element)
        for inner in element.findall(".//" + qn("w:sectPr")):  # uma cifra com várias secções fica numa só
            inner.getparent().remove(inner)
        yield element


def _fill_header(section, source_section, source_part):
    header = section.header
    header.is_linked_to_previous = False
    for child in list(header._element):
        header._element.remove(child)
    for child in source_section.header._element.iterchildren():
        element = copy.deepcopy(child)
        _copy_links(element, source_section.header.part, header.part)
        header._element.append(element)


def merge_sheets(files: list[bytes]) -> bytes:
    """Junta as cifras pela ordem dada: cada uma começa numa página nova, com o seu cabeçalho."""
    if not files:
        raise InvalidConversionRequestError("Escolha pelo menos uma cifra.")
    result = Document(io.BytesIO(files[0]))
    for extra in files[1:]:
        source = Document(io.BytesIO(extra))
        section = result.add_section(WD_SECTION.NEW_PAGE)
        _fill_header(section, source.sections[0], source.part)
        anchor = result.element.body.find(qn("w:sectPr"))
        for element in _body_elements(source):
            _copy_links(element, source.part, result.part)
            anchor.addprevious(element)
    refresh_document(result)  # a legenda da contagem só no rodapé das músicas que a têm
    output = io.BytesIO()
    result.save(output)
    return output.getvalue()


def build_event(files: list[bytes], date: dt.date, name: str, numbers: bool) -> tuple[str, bytes]:
    sheets = [to_numbers(data) if numbers else data for data in files]
    return event_filename(date, name, numbers), merge_sheets(sheets)


SINGER_LINE = re.compile(r"^(?P<who>.+?)\s*[–-]\s*Tom\s*:?\s*(?P<key>[A-G][#b]?m?)\s*$")


def retune(file_data: bytes, singer: str, key: str) -> bytes:
    """A mesma cifra para outra pessoa e/ou noutro tom: transpõe os acordes e muda a linha "Nome – Tom X"."""
    current = sheet_key(file_data)
    data = file_data
    if key and current and key != current:
        minor = current.endswith("m") and len(current) > 1
        source, target = (current[:-1], key.rstrip("m")) if minor else (current, key.rstrip("m"))
        data = process_document(file_data, ".docx", ConversionRequest(ConversionMode.CHORDS_TO_CHORDS, source, target))
    if not singer.strip():
        return data
    document = Document(io.BytesIO(data))
    for section in document.sections:
        for paragraph in section.header.paragraphs:
            text = paragraph.text.strip()
            found = SINGER_LINE.match(text)
            if not found or text.lower().startswith(("artista", "link", "mapa")) or not paragraph.runs:
                continue
            new = f"{singer.strip()} – Tom {key or found['key']}"
            paragraph.runs[0].text = new
            for run in paragraph.runs[1:]:
                run.text = ""
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def transpose_sheet(file_data: bytes, song: str, singer: str, key: str, formats) -> list[tuple[str, bytes]]:
    """Uma cifra do grupo noutro tom, com o nome do padrão. formats: True = números do Nashville."""
    if not sheet_key(file_data):
        raise InvalidConversionRequestError("Não encontrei o tom no cabeçalho desta cifra.")
    data = retune(file_data, singer, key)
    filename = f"{song} - {singer} - Tom {key}.docx"
    return [(numbers_filename(filename), to_numbers(data)) if numbers else (filename, data) for numbers in formats]
