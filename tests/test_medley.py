import io

from docx import Document

from application.sheet_creation import create_sheets, read_docx_songs
from domain.sheet import SongMeta, chords_to_bars, organize_blocks, parse_sheet_text, song_map, song_to_text

MEDLEY = """# Santidade
[Verso]
A        D
Luz que vem
[Refrão]
E        A
Canto aqui
# Primeira essência
[Verso]
F#m      D
Outra letra
# Santidade
[Refrão]
"""


def test_medley_blocks_know_their_song_and_number_per_song():
    blocks = organize_blocks(parse_sheet_text(MEDLEY, "A"))
    assert [(b.song, b.name) for b in blocks] == [
        ("Santidade", "Verso"), ("Santidade", "Refrão"), ("Primeira essência", "Verso"), ("Santidade", "Refrão")]
    assert not blocks[-1].lines  # o refrão que volta fica só com o título
    assert song_map(blocks) == "Santidade: Verso · Refrão | Primeira essência: Verso | Santidade: Refrão"
    assert song_to_text(blocks).startswith("# Santidade\n[Verso]")


def test_medley_word_has_highlighted_song_names_and_joined_title():
    meta = SongMeta(artist="John Dias", original_key="A", link="https://youtu.be/x")
    sheet = create_sheets(meta, MEDLEY, "A", [("Ap Daniela", "A")])[0]
    assert sheet.filename == "Santidade + Primeira essência - Ap Daniela - Tom A.docx"
    document = Document(io.BytesIO(sheet.data))
    names = [p for p in document.paragraphs if p.text in ("Santidade", "Primeira essência")]
    assert len(names) == 3
    assert all(run.bold and run.font.highlight_color is not None for p in names for run in p.runs if run.text)
    _, text, _ = read_docx_songs(sheet.data)[0]
    assert "# Primeira essência" in text


def test_instrumental_chords_become_bars():
    blocks = parse_sheet_text("[Solo]\nA  B  G#7  C#m\n[Verso]\nA   B\nLetra", "E")
    bars = chords_to_bars(blocks, "4/4")
    assert bars[0].lines[0].text == "| A /// | B /// | G#7 /// | C#m /// |"
    assert bars[1].lines[0].text.split() == ["A", "B"]
    assert chords_to_bars(blocks, "6/8")[0].lines[0].text.startswith("| A // |")


def test_any_block_without_lyrics_becomes_bars():
    blocks = parse_sheet_text("[Verso]\nA  B\nLetra aqui\n[Ponte]\nC#m  A  E  B", "E")
    bars = chords_to_bars(blocks, "4/4")
    assert bars[1].lines[0].text == "| C#m /// | A /// | E /// | B /// |"
    assert bars[0].lines[0].text.split() == ["A", "B"]


def test_passing_chords_share_the_bar():
    from domain.sheet import bars_line, bars_with_notes
    assert bars_line(["A", "E/G#", "F#m", "D"]) == "| A / E/G# / | F#m /// | D /// |"
    assert bars_line(["Fm", "Eb/G", "Bb", "Cm"]) == "| Fm / Eb/G / | Bb /// | Cm /// |"  # como no Tudo é Perda
    assert bars_line(["D", "D4", "D", "D4"]) == "| D / D4 / | D / D4 / |"  # como no Grato Sou
    assert bars_line(["G", "A", "D/F#", "Bm"]) == "| G /// | A /// | D/F# /// | Bm /// |"  # baixo salta: não é passagem
    assert bars_line(["A", "E/G#", "F#m"], "3/4") == "| A / E/G# | F#m // |"
    blocks, notes = bars_with_notes(parse_sheet_text("[Intro]\nA  E/G#  F#m  D\n[Verso]\nA\nLetra", "A"))
    assert notes == ["E/G# em [Intro]"]


def test_written_bars_get_the_beats():
    blocks = parse_sheet_text("[Intro]\n| A E/G# | F#m |\n[Verso]\nA\nLetra", "A")
    assert chords_to_bars(blocks)[0].lines[0].text == "| A / E/G# / | F#m /// |"
    blocks = parse_sheet_text("[Intro]\n| D / D4 / | D /// |\n[Verso]\nA\nLetra", "A")
    assert chords_to_bars(blocks)[0].lines[0].text == "| D / D4 / | D /// |"


def test_bass_inversion_is_the_same_chorus():
    text = ("[Refrão]\nG        Am       C      D\nTeu amor não falha\n"
            "[Verso]\nEm   C\nOutra letra\n"
            "[Refrão]\nG/B      Am7      C      D4\nTeu amor não falha\n"
            "[Refrão]\nEm       Am       C      D\nTeu amor não falha\n")
    names = [block.name for block in organize_blocks(parse_sheet_text(text, "G"))]
    assert names == ["Refrão 1", "Verso", "Refrão 1", "Refrão 2"]
