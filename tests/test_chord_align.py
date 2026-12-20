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
