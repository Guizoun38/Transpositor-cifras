import io

from docx import Document

from application.sheet_creation import create_sheets, read_docx_songs
from domain.sheet import SongMeta
from infrastructure.chord_align import chord_positions, text_width

LYRIC = "Mmmmm iiiii teu amor"
CHORDS = "A     E/G#        F#m"


def test_chord_goes_over_the_right_letter():
    positions = chord_positions(CHORDS, LYRIC, 10)
    assert positions[0] == (0.0, "A")
    assert abs(positions[1][0] - text_width("Mmmmm ", 10)) < 0.2  # coluna 6 = depois de "Mmmmm "
    assert abs(positions[2][0] - text_width(LYRIC[:18], 10)) < 0.2


def test_word_uses_tab_stops_and_reads_back_the_same():
    meta = SongMeta("Teste", "Banda", "A", "", "4/4", "https://youtu.be/x")
    sheet = create_sheets(meta, f"[Verso]\n{CHORDS}\n{LYRIC}\n", "A", [("Guilherme", "A")])[0]
    document = Document(io.BytesIO(sheet.data))
    chords = next(p for p in document.paragraphs if "E/G#" in p.text)
    assert len(chords.paragraph_format.tab_stops) == 2 and chords.text == "A\tE/G#\tF#m"
    text = read_docx_songs(sheet.data)[0][1]
    assert CHORDS in text


def test_standardizing_keeps_chords_over_the_same_syllable_when_the_word_uses_spaces():
    """Na Calibri um espaço é estreito: 15 espaços não são 15 letras (erro visto na Estações)."""
    import io
    from docx import Document
    from application.sheet_creation import read_docx_songs, standardize_docx
    from infrastructure.chord_align import text_width
    lyric = "Veio até mim com passos suaves"
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Teste"
    document.sections[0].header.add_paragraph("Ap Daniela – Tom Eb")
    for text in ("[Verso]", " " * 15 + "Ab7M" + " " * 20 + "Cm", lyric):
        document.add_paragraph(text)
    output = io.BytesIO()
    document.save(output)
    size = 10
    wanted = [text_width(" " * 15, size), text_width(" " * 15 + "Ab7M" + " " * 20, size)]
    first = standardize_docx(output.getvalue())[0].data
    again = standardize_docx(first)[0].data
    for data in (first, again):
        chords = Document(io.BytesIO(data)).paragraphs[1]
        got = [stop.position.pt for stop in chords.paragraph_format.tab_stops]
        assert chords.text == "\tAb7M\tCm"
        assert all(abs(a - b) < 8 for a, b in zip(got, wanted, strict=True))  # menos de uma letra e meia
    assert read_docx_songs(first)[0][1] == read_docx_songs(again)[0][1]
