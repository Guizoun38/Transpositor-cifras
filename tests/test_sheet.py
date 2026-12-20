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
    assert [p.text for p in document.paragraphs] == ["[Verso]", "C\tG", "Letra"]  # acordes em tabulações, por cima da sílaba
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
    assert "| D /// | A /// | Bm /// | G /// |" in body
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
    assert body[:5] == ["[Intro] 2x", "| Em /// | C /// |", "[Verso] 2x", "Em\tC", "    Uma letra inventada"]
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


def test_song_map_lists_blocks_in_order():
    from domain.sheet import Block, song_map
    blocks = [Block("Intro", "1x"), Block("Verso 1"), Block("Refrão", "2x"), Block("Ponte")]
    assert song_map(blocks) == "Intro 1x · Verso 1 · Refrão 2x · Ponte"


def test_column_break_prefers_second_part_around_seventy_percent():
    from domain.column_break import choose_column_break
    names = ["Intro", "Verso 1", "Refrão", "Verso 2", "Refrão", "Interlúdio", "Ponte", "Refrão"]
    heights = [10, 20, 20, 20, 5, 5, 20, 5]  # capacidade 100, coluna 1 a 75% antes do Interlúdio
    assert choose_column_break(names, heights, 100) == 5


def test_column_break_none_when_everything_fits_in_column_one():
    from domain.column_break import choose_column_break
    assert choose_column_break(["Intro", "Verso", "Refrão"], [10, 20, 20], 100) is None


def test_column_break_falls_back_to_space_when_no_second_part():
    from domain.column_break import choose_column_break
    names = ["Intro", "Verso 1", "Refrão", "Verso 2", "Refrão"]
    heights = [10, 40, 40, 40, 10]
    assert choose_column_break(names, heights, 100) == 3  # depois do refrão, coluna 1 a 90%


def test_generated_word_has_map_and_column_break():
    import io
    from docx import Document
    from application.sheet_creation import create_sheets, learn_column_break
    from domain.sheet import SongMeta
    verse = "\n".join(["G       D", "Linha da letra numero um bem comprida"] * 6)
    text = "\n\n".join([
        "[Intro]\nG D Em C", f"[Verso 1]\n{verse}", f"[Refrão]\n{verse}x", f"[Verso 2]\n{verse}y",
        f"[Refrão]\n{verse}x", "[Interlúdio]\n| G /// | D /// |", f"[Ponte]\n{verse}z", f"[Refrão]\n{verse}x",
    ])
    meta = SongMeta(title="Teste", artist="Banda", original_key="G", link="https://exemplo.pt")
    sheet = create_sheets(meta, text, "G", [("Guilherme", "A")])[0]
    header = " ".join(p.text for p in Document(io.BytesIO(sheet.data)).sections[0].header.paragraphs)
    assert "Mapa: Intro · Verso 1 · Refrão · Verso 2 · Refrão · Interlúdio · Ponte · Refrão" in header
    assert sheet.report.column_break_before.startswith("[Interlúdio]")
    example = learn_column_break(sheet.data)
    assert example.after == "Interlúdio" and example.before == "Refrão"


CIFRA_CLUB_HEAD = """Vitorioso És
Gabi Sampaio

[Intro] A

[Primeira Parte]
   A
Lutamos com armas de fé
          D    Bm7
Nós O adoramos

[Refrão]
F#m7           D
     Vitorioso és

[Segunda Parte]
A
O inferno não prevaleceu

[Refrão]

[Terceira Parte]
D                E           F#m7
  Como um trovão,  impetuoso
( F#m7  C#m7 )

[Refrão Final]
F#m7           D
     Vitorioso és
F#m7           D
     Vitorioso és
"""


def test_cifra_club_title_and_artist_are_not_a_verse():
    from domain.sheet import song_head
    assert song_head(CIFRA_CLUB_HEAD) == ["Vitorioso És", "Gabi Sampaio"]
    blocks = organize_blocks(parse_sheet_text(CIFRA_CLUB_HEAD, "A"))
    assert blocks[0].name == "Intro"
    assert all("Gabi Sampaio" not in line.text for block in blocks for line in block.lines)


def test_late_new_verse_becomes_bridge_and_final_double_chorus_is_2x():
    from domain.sheet import song_map
    blocks = organize_blocks(parse_sheet_text(CIFRA_CLUB_HEAD, "A"))
    assert song_map(blocks) == "Intro · Verso 1 · Refrão · Verso 2 · Refrão · Ponte · Refrão 2x"
    assert blocks[-1].lines == []


def test_chords_in_parentheses_are_kept():
    from domain.sheet import without_annotations
    assert without_annotations("( F#m7  C#m7 )") == "( F#m7  C#m7 )"
    assert without_annotations("Ab7M (ataque 5x)") == "Ab7M"


def test_guess_key_from_chords():
    from domain.sheet import guess_key
    assert guess_key(CIFRA_CLUB_HEAD) == "A"
    assert guess_key("[Intro]\n| Bb /// | Eb /// | Gm /// | F /// |\nBb   Eb9\nletra") == "Bb"


def test_invisible_characters_and_lyrics_like_alleluia():
    text = "[Ponte 2] 2x\n\u200bEm7\u00a0\u00a0D/F#\n\u200bAle__luia!\nG   Bm  A\nAlelu___ia!"
    block = parse_sheet_text(text)[0]
    assert [line.kind for line in block.lines] == ["chords", "lyrics", "chords", "lyrics"]
    assert "\u200b" not in block.lines[0].text and "\u00a0" not in block.lines[0].text


def test_block_written_only_with_bars_repeats_the_sung_block():
    text = ("[Pré-Refrão]\nB    D#m\nNem correntes\n[Refrão]\nF#  C#\nNa escuridão\n"
            "[Pré-Refrão]\n| B /// | D#m /// |\n[Ponte 1]\nG\nEstamos juntando\n[Ponte 2]\nEm\nAleluia\n"
            "[Ponte 1] 2x\n| G /// |\n[Ponte 1] 6x")
    assert _titles(text) == [("[Pré-Refrão]", 2), ("[Refrão]", 2), ("[Pré-Refrão]", 0), ("[Ponte 1]", 2),
                             ("[Ponte 2]", 2), ("[Ponte 1] 2x", 0), ("[Ponte 1] 6x", 0)]


def test_word_with_several_songs_gives_one_file_per_song():
    import io
    from docx import Document
    from docx.enum.section import WD_SECTION
    from application.sheet_creation import read_docx_songs, standardize_docx
    document = Document()
    songs = [("Salmos 126", "Bb", "[Intro]\n| Bb /// | Eb /// |"), ("Em Teu Nome", "G", "[Intro]\n| Em /// | C /// |")]
    for index, (title, key, body) in enumerate(songs):
        section = document.sections[0] if index == 0 else document.add_section(WD_SECTION.NEW_PAGE)
        section.header.is_linked_to_previous = False
        header = section.header
        header.paragraphs[0].text = title
        header.add_paragraph(f"Artista/Banda: Banda - Tom {key}; Bpm 120; 4/4")
        header.add_paragraph(f"Ap. Daniela – Tom {key}")
        for line in body.split("\n"):
            document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    found = read_docx_songs(buffer.getvalue())
    assert [(meta.title, meta.singer, key) for meta, _, key in found] == [
        ("Salmos 126", "Ap Daniela", "Bb"), ("Em Teu Nome", "Ap Daniela", "G")]
    files = standardize_docx(buffer.getvalue())
    assert [item.filename for item in files] == ["Salmos 126 - Ap Daniela - Tom Bb.docx",
                                                 "Em Teu Nome - Ap Daniela - Tom G.docx"]


def test_repeat_with_one_extra_closing_chord_is_only_the_title():
    text = ("[Refrão 2]\nG   A   Bm\nToda a Terra\nF#m\nDo conhecimento\n[Ponte]\nG\nEstamos\n"
            "[Refrão 2]\nG   A   Bm\nToda a Terra\nF#m   (Break)\nDo conhecimento   D\n")
    text = text.replace("Do conhecimento   D\n", "Do conhecimento\n").replace("F#m   (Break)", "F#m  D (Break)")
    assert _titles(text) == [("[Refrão]", 4), ("[Ponte]", 2), ("[Refrão]", 0)]


def test_zip_names_with_accents_are_readable_on_windows():
    import io
    import zipfile
    from application.zip_files import zip_for_windows
    data = zip_for_windows([("Estações - Ap Daniela - Tom Eb.docx", b"x"), ("Vitorioso és.pdf", b"y")])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        assert all(not info.flag_bits & 0x800 for info in infos)
        raw = [info.filename.encode("cp437").decode("cp850") for info in infos]
    assert raw == ["Estações - Ap Daniela - Tom Eb.docx", "Vitorioso és.pdf"]


def test_next_sunday_and_event_filename():
    import datetime as dt
    from application.event import event_filename, next_sunday
    assert next_sunday(dt.date(2026, 12, 18)) == dt.date(2026, 12, 20)
    assert next_sunday(dt.date(2026, 12, 20)) == dt.date(2026, 12, 20)
    assert event_filename(dt.date(2026, 12, 20), "CD", False) == "2026-12-20_CD_Acordes.docx"
    assert event_filename(dt.date(2026, 12, 20), "Culto de Domingo", True) == "2026-12-20_Culto_de_Domingo_Nashville.docx"


def test_event_joins_sheets_in_order_with_their_own_headers_and_numbers():
    import datetime as dt
    import io
    from docx import Document
    from application.event import build_event
    from application.sheet_creation import create_sheets
    from domain.sheet import SongMeta
    files = []
    for title, key in (("Primeira", "G"), ("Segunda", "D")):
        meta = SongMeta(title=title, artist="Banda", original_key=key, link=f"https://youtu.be/{title}")
        files.append(create_sheets(meta, f"[Intro]\n| {key} /// |\n[Verso]\n{key}\nLetra", key, [("Guilherme", key)])[0].data)
    name, data = build_event(files[::-1], dt.date(2026, 12, 20), "CD", True)
    document = Document(io.BytesIO(data))
    assert name == "2026-12-20_CD_Nashville.docx"
    assert [s.header.paragraphs[0].text for s in document.sections] == ["Segunda", "Primeira"]
    links = [r.target_ref for s in document.sections for r in s.header.part.rels.values() if r.reltype.endswith("hyperlink")]
    assert links == ["https://youtu.be/Segunda", "https://youtu.be/Primeira"]
    assert "| 1 /// |" in [p.text for p in document.paragraphs]
