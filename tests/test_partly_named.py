"""Cifras coladas em que só alguns blocos trazem nome."""
from domain.sheet import organize_blocks, parse_sheet_text, song_to_text

VERSE_1 = "A   E\nPor onde eu for\nD   A\nBenção me seguirá\n"
VERSE_2 = "A   E\nOs meus celeiros\nD   A\nSe encherão\n"
CHORUS = "E   D\nPor todo lado\nE   A\nSou abençoado\n"
BRIDGE = "D   E\nToda sorte de bênçãos\nD   E\nPreparou para mim\n"


def _titles(text):
    return [(block.title, len(block.lines)) for block in organize_blocks(parse_sheet_text(text, "A"))]


def test_only_intro_named_splits_the_rest_on_blank_lines():
    text = "\n".join(["Música\nAutor\n\nTom: A\n\n[Intro] A  E  D\n        A  E  D\n", VERSE_1, VERSE_2, CHORUS,
                      "( A  E  D )\n( A  E  D )\n", VERSE_1, CHORUS, BRIDGE, CHORUS])
    expected = [("[Intro]", 2), ("[Verso 1]", 4), ("[Verso 2]", 4), ("[Refrão]", 4), ("[Interlúdio]", 2),
                ("[Verso 1]", 0), ("[Refrão]", 0), ("[Ponte]", 4), ("[Refrão]", 0)]
    assert _titles(text) == expected
    blocks = parse_sheet_text(text, "A")
    assert not blocks[0].unsure_name and all(block.unsure_name for block in blocks[1:])
    # Depois de arrumado, arrumar outra vez não muda nada.
    tidy = song_to_text(organize_blocks(blocks))
    assert song_to_text(organize_blocks(parse_sheet_text(tidy, "A"))) == tidy


def test_named_chorus_stays_the_chorus_and_unnamed_verses_are_found():
    text = "\n".join(["[Intro] A  E\n", VERSE_1, "[Refrão]", CHORUS, VERSE_2, "[Refrão]\n"])
    assert _titles(text) == [("[Intro]", 1), ("[Verso 1]", 4), ("[Refrão]", 4), ("[Verso 2]", 4), ("[Refrão]", 0)]


def test_unnamed_start_before_the_first_name():
    text = "\n".join([VERSE_1, VERSE_2, "[Refrão]", CHORUS])
    assert _titles(text) == [("[Verso 1]", 4), ("[Verso 2]", 4), ("[Refrão]", 4)]


def test_unnamed_verse_when_a_later_verse_has_a_name():
    text = "\n".join(["[Intro] A  E\n", VERSE_1 + VERSE_2, "[Segunda Parte]", BRIDGE])
    assert _titles(text) == [("[Intro]", 1), ("[Verso 1]", 8), ("[Verso 2]", 4)]


def test_fully_named_sheet_keeps_blank_lines_inside_a_block():
    text = "\n".join(["[Intro]\nA  E\n\nD  E\n", "[Verso]", VERSE_1, VERSE_2, "[Refrão]", CHORUS, BRIDGE])
    assert _titles(text) == [("[Intro]", 2), ("[Verso]", 8), ("[Refrão]", 8)]


def test_short_sung_intro_in_a_named_sheet_stays_in_the_intro():
    text = "\n".join(["[Intro]\nA  E\n\nA  E\nOh oh oh\n", "[Verso]", VERSE_1, "[Refrão]", CHORUS])
    assert _titles(text) == [("[Intro]", 3), ("[Verso]", 4), ("[Refrão]", 4)]
