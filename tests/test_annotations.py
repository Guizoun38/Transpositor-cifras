"""Indicações a roxo (break, ataque 5x, só voz): não se perdem ao mudar de tom, na setlist nem ao padronizar."""
import datetime as dt
import io

import pytest
from docx import Document
from docx.shared import Pt

from application.event import build_event, retune, to_numbers
from application.sheet_creation import create_sheets, read_docx_songs, standardize_docx
from domain.annotations import put_notes, take_notes
from domain.sheet import SongMeta, organize_blocks, parse_sheet_text, song_to_text
from infrastructure.docx_notes import PURPLE, run_groups
from infrastructure.word_to_pdf import docx_to_pdf, soffice_path

META = SongMeta("Teste", "Banda", "Eb", "70", "4/4", "https://example.com")
TEXT = """[Refrão]
   Eb          Bb
Jesus, as estações
[Ponte] 2x {só voz}
Ab         Bb
Desde que Você chegou
{entra restantes instrumentos}
Gm
Tudo novo
[Ponte] 2x {“Tribal”}
[Refrão]
   Eb {break}  Bb {ataque 5x}
Jesus, as estações
[Solo]
| Eb {break} // Ab // Bb / | Eb /// |
"""


def _make(text=TEXT):
    return create_sheets(META, text, "Eb", [("Ap Daniela", "Eb")])[0].data


def _body(data):
    return [p.text for p in Document(io.BytesIO(data)).paragraphs]


def _notes(data):
    return ["".join(r.text for r in runs).strip() for p in Document(io.BytesIO(data)).paragraphs
            for note, runs in run_groups(p) if note]


NOTES = ["só voz", "entra restantes instrumentos", "“Tribal”", "break", "ataque 5x", "break"]


@pytest.mark.parametrize("line", ["Eb {break}   Cm", "{só voz} Eb", "  Eb Bb {a} {b}", "| Eb {break} /// |", "Letra {build}", "Eb"])
def test_notes_go_out_and_back_in(line):
    clean, notes = take_notes(line)
    assert "{" not in clean and put_notes(clean, notes) == line


def test_notes_are_small_purple_and_without_brackets():
    data = _make()
    assert _notes(data) == NOTES
    for paragraph in Document(io.BytesIO(data)).paragraphs:
        for note, runs in run_groups(paragraph):
            if note:
                assert all((r.font.size, r.font.color.rgb, r.bold, r.italic) == (Pt(9), PURPLE, True, True) for r in runs)
    assert not any(c in "".join(_body(data)) for c in "{}()")


def test_a_repeated_block_with_notes_is_written_in_full():
    body = _body(_make())
    assert body.count("Jesus, as estações") == 2 and body.count("Desde que Você chegou") == 1
    text = "[Refrão]\nEb {break}\nLetra\n[Refrão]\nEb {break}\nLetra\n[Refrão]\nEb\nLetra"
    assert [(b.title, len(b.lines)) for b in organize_blocks(parse_sheet_text(text, "Eb"))] == \
        [("[Refrão]", 2), ("[Refrão]", 0), ("[Refrão]", 0)]


def test_chords_next_to_a_note_change_key_and_the_note_stays():
    data = _make()
    higher, numbers = retune(data, "Guilherme", "F"), to_numbers(data)
    assert _notes(higher) == _notes(numbers) == NOTES
    assert [t.replace("\t", " ").split() for t in _body(higher) if "break" in t] == \
        [["F", "break", "C", "ataque", "5x"], "| F break // Bb // C / | F /// |".split()]
    assert "| 1 break // 4 // 5 / | 1 /// |" in _body(numbers)
    _, event = build_event([data, higher], dt.date(2027, 1, 3), "Ensaio", False)
    assert _notes(event) == NOTES * 2


def test_standardizing_keeps_the_notes():
    data = _make()
    assert _body(standardize_docx(data)[0].data) == _body(data)
    assert _notes(standardize_docx(data, [("Guilherme", "F")])[0].data) == NOTES


def test_old_sheets_with_brackets_and_split_runs():
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Teste"
    document.sections[0].header.add_paragraph("Ap Daniela – Tom Eb")

    def line(*parts):
        paragraph = document.add_paragraph()
        for text, purple in parts:
            run = paragraph.add_run(text)
            if purple:
                run.font.color.rgb = PURPLE
    line(("[Ponte] 2x ", False), ("(aguenta a ", True), ("Bb", False), (" antes)", True))
    line(("A", False), ("b", False), ("(ataque", True), (" 5x)", True), ("     Cm", False))
    line(("Letra", False))
    line(("Bb", True), (" (break)", True))
    line(("Mais letra", False))
    output = io.BytesIO()
    document.save(output)
    assert _body(retune(output.getvalue(), "", "F")) == \
        ["[Ponte] 2x (aguenta a Bb antes)", "Bb(ataque 5x)     Dm", "Letra", "C (break)", "Mais letra"]
    text = read_docx_songs(output.getvalue())[0][1].split("\n")
    assert text[0] == "[Ponte] 2x {aguenta a Bb antes}" and text[1].startswith("Ab {ataque 5x} ")


def test_count_stays_over_the_chords_after_a_note():
    paragraphs = Document(io.BytesIO(_make())).paragraphs
    count = next(p for p in paragraphs if p.text.startswith("\t1\t&"))
    stops = [stop.position.pt for stop in count.paragraph_format.tab_stops]
    assert len(stops) == 8 and stops == sorted(stops) and stops[1] - stops[0] > 25  # o espaço do "break"


def test_text_box_keeps_the_notes():
    blocks = organize_blocks(parse_sheet_text(TEXT, "Eb"))
    assert song_to_text(organize_blocks(parse_sheet_text(song_to_text(blocks), "Eb"))) == song_to_text(blocks)
    assert "[Ponte] 2x {só voz}" in song_to_text(blocks)


@pytest.mark.skipif(not soffice_path(), reason="precisa do LibreOffice")
def test_pdf_chord_next_to_a_note_changes_key():
    import pymupdf
    from application.models import ConversionRequest
    from application.use_cases import process_document
    from domain.models import ConversionMode
    pdf = docx_to_pdf(_make("[Refrão]\nEb {ataque 5x}\nJesus"))
    result = process_document(pdf, ".pdf", ConversionRequest(ConversionMode.CHORDS_TO_CHORDS, "Eb", "F"))
    words = [word[4] for word in pymupdf.open(stream=result, filetype="pdf")[0].get_text("words")]
    assert "F" in words and "ataque" in words and "5x" in words
