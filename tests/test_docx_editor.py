import io
import zipfile

import pytest
from docx import Document

from application.event import merge_sheets
from application.sheet_creation import create_sheets, read_existing_docx
from domain.sheet import SongMeta
from infrastructure.docx_editor import DocxEditError, open_for_editing, save_edited

TEXT = """[Intro]
G D Em C
[Verso]
G              D
Grande é o Senhor
Em         C
Digno de louvor
[Refrão] 2x
C        D
Aleluia, aleluia
"""


@pytest.fixture
def sheet():
    meta = SongMeta("Grande", "Banda", "G", "70", "4/4", "https://example.com/musica")
    return create_sheets(meta, TEXT, "G", [("Ap Daniela", "G")])[0].data


def text_of(paragraph):
    return "".join(run["t"] for run in paragraph["runs"])


def find(paragraphs, text):
    return next(i for i, p in enumerate(paragraphs) if text in text_of(p))


def xml(data, name):
    return zipfile.ZipFile(io.BytesIO(data)).read(name)


def test_saving_without_changes_keeps_the_document(sheet):
    parts = open_for_editing(sheet)["parts"]
    saved = save_edited(sheet, parts)
    names = [n for n in zipfile.ZipFile(io.BytesIO(sheet)).namelist() if n.startswith("word/") and n.endswith(".xml")]
    assert [n for n in names if xml(sheet, n) != xml(saved, n)] == []


def test_page_model_has_columns_header_and_looks(sheet):
    model = open_for_editing(sheet)
    section = model["sections"][0]
    assert len(section["cols"]) == 2 and round(section["w"]) == 595
    assert text_of(model["parts"][section["header"]][0]) == "Grande"
    assert set(model["examples"]) == {"block", "chords", "lyrics"}
    chords = model["parts"]["b0"][find(model["parts"]["b0"], "Senhor") - 1]
    assert chords["look"]["tabs"] and chords["runs"][0]["f"]["sz"] == 10


def test_changed_text_keeps_the_original_format(sheet):
    parts = open_for_editing(sheet)["parts"]
    line = parts["b0"][find(parts["b0"], "Senhor")]
    line["runs"][0]["t"] = "Santo é o Senhor"
    title = parts["b0"][find(parts["b0"], "[Refrão]")]
    title["runs"][0]["t"] = "[Refrão] 3x"
    document = Document(io.BytesIO(save_edited(sheet, parts)))
    lyric = next(p for p in document.paragraphs if p.text == "Santo é o Senhor")
    block = next(p for p in document.paragraphs if p.text == "[Refrão] 3x")
    assert lyric.style.name == "Letra" and block.runs[0].bold


def test_new_lines_removed_lines_and_moved_chords(sheet):
    model = open_for_editing(sheet)
    body, example = model["parts"]["b0"], model["examples"]["chords"]
    at = find(body, "Senhor")
    body[at - 1]["tabs"] = [100.0]
    new = {"pid": example["pid"], "brk": "column", "cont": False, "tabs": [50.0],
           "runs": [{"rid": example["seed"]["rid"], "t": "\tA/C#", "link": None}]}
    body.insert(at + 1, new)
    del body[find(body, "Digno")]
    document = Document(io.BytesIO(save_edited(sheet, model["parts"])))
    texts = [p.text for p in document.paragraphs]
    assert "Digno de louvor" not in texts
    added = next(p for p in document.paragraphs if "A/C#" in p.text)
    assert added.style.name == "Notas" and 'w:type="column"' in added._p.xml
    assert [round(s.position.pt) for s in added.paragraph_format.tab_stops] == [50]
    moved = document.paragraphs[texts.index("Grande é o Senhor") - 1]
    assert [round(s.position.pt) for s in moved.paragraph_format.tab_stops] == [100]


def test_format_changes_and_link(sheet):
    parts = open_for_editing(sheet)["parts"]
    line = parts["b0"][find(parts["b0"], "Aleluia")]
    line["runs"][0]["o"] = {"b": True, "hl": "yellow", "sz": 12}
    header = next(name for name in parts if name.startswith("h") and any("Link" in text_of(p) for p in parts[name]))
    link = parts[header][find(parts[header], "Link")]
    link["runs"][-1]["t"] = "Ouvir a música"
    saved = save_edited(sheet, parts)
    document = Document(io.BytesIO(saved))
    run = next(p for p in document.paragraphs if p.text.startswith("Aleluia")).runs[0]
    assert run.bold and run.font.highlight_color and run.font.size.pt == 12
    assert read_existing_docx(saved)[0].link == "https://example.com/musica"
    assert "Ouvir a música" in xml(saved, "word/header1.xml").decode()


def test_event_with_several_sheets_keeps_each_header(sheet):
    event = merge_sheets([sheet, sheet])
    model = open_for_editing(event)
    second = model["sections"][1]
    model["parts"][second["header"]][0]["runs"][0]["t"] = "Outra"
    model["parts"]["b0"].pop()  # a última linha da 1.ª cifra é onde o Word guarda o fim da secção
    document = Document(io.BytesIO(save_edited(event, model["parts"])))
    assert [s.header.paragraphs[0].text for s in document.sections] == ["Grande", "Outra"]


def test_wrong_file_or_changes_are_refused(sheet):
    with pytest.raises(DocxEditError):
        open_for_editing(b"isto nao e um Word")
    parts = open_for_editing(sheet)["parts"]
    parts["b0"][0]["pid"] = 9999
    with pytest.raises(DocxEditError):
        save_edited(sheet, parts)
    with pytest.raises(DocxEditError):
        save_edited(sheet, {})
