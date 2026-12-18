import io

from docx import Document

from application.sheet_creation import create_sheets, read_existing_docx, standardize_docx
from domain.sheet import SongMeta, collapse_repeats, parse_sheet_text, song_to_text
from infrastructure.docx_builder import FONT_SIZES

PASTED = """[Intro] C  G  Am  F
[Primeira Parte]
C            G
    Hoje eu canto ao sol
Am?          F
    Que nasce no meu lugar
[Refrão] 2x
F       G
Luz que vem
[Refrão][Interlude] 2x
| C/// | % | G/// |
[Refrão] 2x
F       G
Luz que vem
"""


def test_pasted_text_is_split_into_named_blocks():
    blocks = parse_sheet_text(PASTED, "C")
    assert [b.title for b in blocks] == [
        "[Intro]", "[Verso 1]", "[Refrão] 2x", "[Refrão]", "[Interlúdio] 2x", "[Refrão] 2x"]
    assert blocks[0].lines[0].text == "C  G  Am  F"
    assert blocks[1].lines[1].text == "Hoje eu canto ao sol"
    assert blocks[1].lines[2].unsure == ["Am"]
    assert blocks[3].unsure_name and blocks[4].unsure_name
    assert blocks[4].lines[0].text == "| C /// | % | G /// |"


def test_repeated_block_keeps_only_its_title():
    blocks = collapse_repeats(parse_sheet_text(PASTED, "C"))
    assert blocks[-1].title == "[Refrão] 2x"
    assert blocks[-1].lines == []


def test_sharps_become_flats_in_flat_keys_and_are_flagged():
    line = parse_sheet_text("[Ponte]\n A#     C\nLetra", "F")[0].lines[0]
    assert line.text == " Bb     C"
    assert line.unsure == ["Bb"]


def test_text_round_trip_keeps_doubt_marks():
    text = song_to_text(parse_sheet_text(PASTED, "C"))
    assert "Am?" in text
    assert song_to_text(parse_sheet_text(text, "C")) == text


def _header(data):
    return [p.text for p in Document(io.BytesIO(data)).sections[0].header.paragraphs]


def test_one_sheet_per_singer_in_their_key():
    meta = SongMeta("Canção Teste", "Banda X", "D", "72", "4/4", "https://example.com/musica")
    files = create_sheets(meta, PASTED, "C", [("Pra. Giovanna", "D"), ("Guilherme", "C")])
    assert [f.filename for f in files] == [
        "Canção Teste - Pra. Giovanna - Tom D.docx", "Canção Teste - Guilherme - Tom C.docx"]
    header = _header(files[0].data)
    assert header[1] == "Artista/Banda: Banda X – Tom D; Bpm 72; 4/4"
    assert header[3] == "Pra. Giovanna – Tom D"
    body = [p.text for p in Document(io.BytesIO(files[0].data)).paragraphs]
    assert "D  A  Bm  G" in body
    assert all(f.report.fits_one_page for f in files)


def test_long_song_reports_that_it_does_not_fit_instead_of_shrinking_too_much():
    verse = "\n".join(["C         G          Am        F", "Uma linha inventada para encher a página"] * 4)
    text = "\n".join(f"[Verso {i}]\n{verse}" for i in range(1, 20))
    files = create_sheets(SongMeta("Longa"), text, "C", [("Guilherme", "C")])
    assert files[0].report.font_size == FONT_SIZES[-1]
    assert not files[0].report.fits_one_page


def test_existing_group_docx_is_read_and_standardized():
    original = Document()
    header = original.sections[0].header
    header.paragraphs[0].text = "Canção Antiga"
    header.add_paragraph("Artista/Banda: Banda Y - Tom A; Bpm 130; 4/4")
    header.add_paragraph("Link: Botão para link da música")
    header.add_paragraph("Ap Daniela- Tom F ")
    for text in ["[Intro] 2x", "| Dm/// | Bb/// |", "[Verso ] 2x", "Dm        Bb", "    Uma letra inventada"]:
        original.add_paragraph(text)
    source = io.BytesIO()
    original.save(source)
    meta, _, key = read_existing_docx(source.getvalue())
    assert (meta.title, meta.artist, meta.original_key, meta.bpm, meta.singer, key) == (
        "Canção Antiga", "Banda Y", "A", "130", "Ap Daniela", "F")
    files = standardize_docx(source.getvalue(), [("Pra. Érica", "G")])
    body = [p.text for p in Document(io.BytesIO(files[0].data)).paragraphs]
    assert body[:5] == ["[Intro] 2x", "| Em /// | C /// |", "[Verso] 2x", "Em        C", "Uma letra inventada"]
    assert _header(files[0].data)[3] == "Pra. Érica – Tom G"
