import io

from docx import Document

from application.sheet_creation import create_sheets, read_existing_docx, standardize_docx
from domain.sheet import SongMeta, organize_blocks, parse_sheet_text, song_to_text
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
    assert blocks[1].lines[1].text == "    Hoje eu canto ao sol"
    assert blocks[1].lines[2].unsure == ["Am"]
    assert blocks[3].unsure_name and blocks[4].unsure_name
    assert blocks[4].lines[0].text == "| C /// | % | G /// |"


def test_repeated_block_keeps_only_its_title():
    blocks = organize_blocks(parse_sheet_text(PASTED, "C"))
    assert blocks[-1].title == "[Refrão] 2x"
    assert blocks[-1].lines == []


def _titles(text):
    return [(b.title, len(b.lines)) for b in organize_blocks(parse_sheet_text(text, "C"))]


def test_same_chords_but_new_lyrics_is_a_new_numbered_verse():
    text = "[Verso]\nC   G\nPrimeira letra\n[Refrão]\nF  G\nCoro\n[Verso]\nC   G\nSegunda letra\n[Refrão]\nF  G\nCoro"
    assert _titles(text) == [("[Verso 1]", 2), ("[Refrão]", 2), ("[Verso 2]", 2), ("[Refrão]", 0)]


def test_chorus_with_other_chords_becomes_chorus_2_and_repeats_point_to_it():
    text = ("[Refrão]\nF  G\nCoro\n[Refrão]\nF  Am\nCoro\n[Refrão] 2x\n[Refrão]\nF  G\nCoro")
    assert _titles(text) == [("[Refrão 1]", 2), ("[Refrão 2]", 2), ("[Refrão 2] 2x", 0), ("[Refrão 1]", 0)]


def test_doubts_and_annotations_do_not_go_into_the_word_file():
    files = create_sheets(SongMeta("Teste", link="https://example.com"), "[Verso]\nC    G?   (break)\nLetra\n(só voz)", "C", [("Guilherme", "C")])
    document = Document(io.BytesIO(files[0].data))
    assert [p.text for p in document.paragraphs] == ["[Verso]", "C    G", "Letra"]
    highlighted = [r for p in document.paragraphs for r in p.runs if r.font.highlight_color]
    assert highlighted == []
    assert files[0].doubts == ("o acorde G em [Verso]",)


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
    assert header[1] == "Artista/Banda: Banda X - Tom D; Bpm 72; 4/4"
    assert header[3] == "Pra. Giovanna – Tom D"
    body = [p.text for p in Document(io.BytesIO(files[0].data)).paragraphs]
    assert "D  A  Bm  G" in body
    assert all(f.report.fits_one_page for f in files)


def test_long_song_reports_that_it_does_not_fit_instead_of_shrinking_too_much():
    def verse(i):
        return "\n".join(["C         G          Am        F", f"Linha {i} inventada para encher a página"] * 4)
    text = "\n".join(f"[Verso]\n{verse(i)}" for i in range(1, 20))
    files = create_sheets(SongMeta("Longa", link="https://example.com"), text, "C", [("Guilherme", "C")])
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
    files = standardize_docx(source.getvalue(), [("Pra. Erika", "G")])
    body = [p.text for p in Document(io.BytesIO(files[0].data)).paragraphs]
    assert body[:5] == ["[Intro] 2x", "| Em /// | C /// |", "[Verso] 2x", "Em        C", "    Uma letra inventada"]
    assert _header(files[0].data)[3] == "Pra. Erika – Tom G"


def test_tabs_used_to_align_chords_are_kept():
    blocks = parse_sheet_text("[Verso 1]\nEb\t\t  Cm7\nUma letra inventada", "Eb")
    assert blocks[0].lines[0].text == "Eb\t\t  Cm7"


def test_section_names_follow_the_standard_and_flag_corrections():
    blocks = parse_sheet_text("[Solo] 2x\n| G /// |\n[Intrumental Ponte] 2x\n| C /// |\n[Post-Chorus]\nLetra", "C")
    assert [(b.title, b.unsure_name) for b in blocks] == [
        ("[Solo] 2x", False), ("[Instrumental] 2x", True), ("[Pós-Refrão]", False)]


def test_cifra_club_text_is_cleaned():
    text = ("Tom: G\n[Intro] G  D\n\n[Tab - Intro]\nE|-----3-----|\nB|---3---3---|\n\n"
            "[Primeira Parte]\nG         D\nUma letra inventada\n\n[Refrão]\nC    G\nOutra letra\n\n"
            "Composição de Fulano")
    blocks = parse_sheet_text(text, "G")
    assert [b.title for b in blocks] == ["[Intro]", "[Verso 1]", "[Refrão]"]
    assert [line.text for line in blocks[1].lines] == ["G         D", "Uma letra inventada"]


def test_sections_are_guessed_when_the_text_has_no_names():
    text = "\n\n".join([
        "| G /// | D /// |",
        "G     D\nPrimeira estrofe inventada",
        "C     D\nAntes do coro",
        "G     C\nO coro que se repete",
        "| G /// |",
        "G     D\nSegunda estrofe inventada",
        "C     D\nAntes do coro",
        "G     C\nO coro que se repete",
        "Em    C\nUma parte nova no fim",
        "G     C\nO coro que se repete",
        "| G /// | D /// |",
    ])
    blocks = organize_blocks(parse_sheet_text(text, "G"))
    assert [b.title for b in blocks] == [
        "[Intro]", "[Verso 1]", "[Pré-Refrão]", "[Refrão]", "[Interlúdio]", "[Verso 2]",
        "[Pré-Refrão]", "[Refrão]", "[Ponte]", "[Refrão]", "[Final]"]
    assert all(b.unsure_name for b in blocks)


def test_dynamics_notes_leave_the_lyrics_but_backing_vocals_stay():
    from domain.sheet import without_lyric_annotations
    assert without_lyric_annotations("Quem sou eu sem Ti? (Última – Build Up pro Refrão)") == "Quem sou eu sem Ti?"
    assert without_lyric_annotations("Santo, santo (aleluia)") == "Santo, santo (aleluia)"


def test_link_is_required_to_create_a_sheet():
    import pytest
    with pytest.raises(ValueError, match="link"):
        create_sheets(SongMeta("Sem link"), "[Verso]\nC\nLetra", "C", [("Guilherme", "C")])
