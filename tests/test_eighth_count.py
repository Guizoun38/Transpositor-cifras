"""Contagem em colcheias: 1 & 2 & 3 & 4 & por cima dos compassos de 8 posições (regras do Gui, 30/12/2026)."""
import datetime as dt
import io

import pytest
from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT

from application.event import build_event, retune, to_numbers
from application.models import ConversionRequest
from application.conversion import convert_musical_text
from application.sheet_creation import create_sheets, read_docx_songs, standardize_docx
from domain.bars import bar_positions, eighth_marks, is_eighth_count, odd_bars, split_bars
from domain.models import ConversionMode
from domain.sheet import SongMeta, parse_sheet_text
from infrastructure.chord_align import text_width
from infrastructure.docx_editor import open_for_editing, save_edited
from infrastructure.eighth_count import LEGEND, LEGEND_END, PURPLE, refresh_counts

BAR = "| C // F // G / |"
COUNT = "\t1\t&\t2\t&\t3\t&\t4\t&"
META = SongMeta("Teste", "Banda", "C", "70", "4/4", "https://example.com")


def _make(text, key="C", meta=META):
    return create_sheets(meta, text, "C", [("Ap Daniela", key)])[0]


def _body(data):
    return [p.text for p in Document(io.BytesIO(data)).paragraphs]


def _footer(data, song=0):
    return [p.text for p in Document(io.BytesIO(data)).sections[song].footer.paragraphs]


def _assert_aligned(data):
    """Cada marca está centrada na nota ou na / da linha de baixo."""
    paragraphs = Document(io.BytesIO(data)).paragraphs
    checked = 0
    for count, chords in zip(paragraphs, paragraphs[1:]):
        if not is_eighth_count(count.text):
            continue
        stops = list(count.paragraph_format.tab_stops)
        size = chords.style.font.size.pt
        marks = eighth_marks(chords.text)
        assert count.text == "".join("\t" + mark for _, _, mark in marks)
        for stop, (start, end, _) in zip(stops, marks, strict=True):
            centre = (text_width(chords.text[:start], size) + text_width(chords.text[:end], size)) / 2
            assert stop.alignment == WD_TAB_ALIGNMENT.CENTER
            assert stop.position.pt == pytest.approx(centre, abs=0.06)
        checked += 1
    return checked


def test_positions_of_the_example():
    marks = [(BAR[a:b], mark) for a, b, mark in eighth_marks(BAR)]
    assert marks == [("C", "1"), ("/", "&"), ("/", "2"), ("F", "&"), ("/", "3"), ("/", "&"), ("G", "4"), ("/", "&")]


@pytest.mark.parametrize("bar,count", [("C ///", 4), ("C / / /", 4), ("Dm///", 4), ("F / G /", 4), ("Am // G/B // C /", 8),
                                       ("/// C /// /", 8), ("1 // 4 // 5/7 /", 8), ("%", None), ("2x", None)])
def test_a_slash_is_a_beat_but_not_in_a_bass_note(bar, count):
    positions = bar_positions(bar)
    assert (len(positions) if positions is not None else None) == count


def test_word_gets_a_small_purple_count_only_over_the_eighth_bars():
    data = _make(f"[Solo] 2x\n| Am /// | F /// | C // F // G / | C /// |\n\n[Final]\n| C /// |").data
    assert _body(data) == ["[Solo] 2x", COUNT, "| Am /// | F /// | C // F // G / | C /// |", "[Final]", "| C /// |"]
    run = Document(io.BytesIO(data)).paragraphs[1].runs[0]
    assert run.font.size.pt == 5 and run.font.color.rgb == PURPLE
    assert _assert_aligned(data) == 1
    assert _footer(data)[-2:] == ["*" + LEGEND["4/4"], "*" + LEGEND_END]


def test_sheets_without_eighths_stay_the_same():
    data = _make("[Solo]\n| C / / / | F / G / |").data
    assert _body(data) == ["[Solo]", "| C / / / | F / G / |"]
    assert len(_footer(data)) == 3
    assert refresh_counts(data) is data


@pytest.mark.parametrize("time", ["3/4", "6/8"])
def test_three_beat_bars_count_to_three_when_they_have_six_positions(time):
    meta = SongMeta("T", "B", "C", "", time, "https://example.com")
    data = _make("[Solo]\n| Am // | C // F // |", meta=meta).data
    count = "\t1\t&\t2\t&\t3\t&"
    assert _body(data) == ["[Solo]", count, "| Am // | C // F // |"]
    assert _footer(data)[-2:] == [f"*1 & 2 & 3 & – Compasso {time} contado em colcheias: 6 posições, cada / = 1 colcheia",
                                  "*" + LEGEND_END]
    higher = retune(data, "Guilherme", "C#")
    assert _body(higher) == ["[Solo]", count, "| A#m // | C# // F# // |"] and len(_footer(higher)) == 5
    normal = _make("[Solo]\n| Am // | C // |", meta=meta).data
    assert _body(normal) == ["[Solo]", "| Am // | C // |"] and len(_footer(normal)) == 3
    assert "4 posições; em " + time in _make("[Solo]\n| Am /// |", meta=meta).doubts[0]


def test_event_explains_in_each_song_only_its_own_count():
    six = SongMeta("T", "B", "C", "", "6/8", "https://example.com")
    files = [_make("[Solo]\n| C // F // |", meta=six).data, _make(f"[Solo]\n{BAR}").data, _make(f"[Final]\n{BAR}").data]
    _, data = build_event(files, dt.date(2027, 1, 3), "Ensaio", False)
    assert _footer(data)[3:] == ["*" + LEGEND["6/8"], "*" + LEGEND_END]
    assert _footer(data, 1)[3:] == _footer(data, 2)[3:] == ["*" + LEGEND["4/4"], "*" + LEGEND_END]


def test_other_time_signatures_are_not_counted():
    data = _make(f"[Solo]\n{BAR}", meta=SongMeta("T", "B", "C", "", "12/8", "https://example.com")).data
    assert _body(data) == ["[Solo]", BAR]


def test_count_and_warning_written_by_hand_are_not_lyrics():
    text = ("[Instrumental] 4/4, contar em colcheias (1 & 2 & 3 & 4 &), cada / = 1 colcheia\n"
            "  1 & 2 & 3 & 4 &\n| C / / F / / G / |\n| C F |")
    block, = parse_sheet_text(text, "C")
    assert [(line.kind, line.text) for line in block.lines] == [("chords", "| C / / F / / G / |"), ("chords", "| C F |")]
    assert _body(_make(text).data) == ["[Instrumental]", COUNT, "| C / / F / / G / |", "| C / F / |"]


def test_count_follows_the_chords_when_they_change_size():
    data = _make(f"[Solo]\n| Am // G/B // C / |").data
    higher = retune(data, "Guilherme", "C#")
    assert _body(higher)[1:] == [COUNT, "| A#m // G#/C // C# / |"]
    numbers = to_numbers(data)
    assert _body(numbers)[1:] == [COUNT, "| 6m // 5/7 // 1 / |"]
    for result in (data, higher, numbers):
        assert _assert_aligned(result) == 1
        assert len(_footer(result)) == 5


def test_long_lines_are_split_at_a_bar_so_the_count_stays_on_top():
    data = _make(f"[Solo]\n| C // F // G / | C // F // G / | C // F // G / | C // F // G / |", "C#").data
    lines = [text for text in _body(data) if text.startswith("|")]
    assert len(lines) == 2 and "".join(lines).count("C#") == 4
    assert _assert_aligned(data) == 2
    assert split_bars("| C /// |", lambda text: False) == ["| C /// |"]


def test_reading_a_sheet_back_ignores_the_count():
    data = _make(f"[Solo]\n{BAR}").data
    assert read_docx_songs(data)[0][1] == f"[Solo]\n{BAR}"
    assert _body(standardize_docx(data)[0].data) == _body(data)


def test_event_puts_the_legend_only_in_the_song_that_has_the_count():
    plain = _make("[Solo]\n| C /// |").data
    files = [plain, _make(f"[Solo]\n{BAR}").data, plain]
    _, data = build_event(files, dt.date(2027, 1, 3), "Ensaio", False)
    assert _footer(data) == _footer(data, 2) == _footer(plain)
    assert _footer(data, 1) == [*_footer(plain), "*" + LEGEND["4/4"], "*" + LEGEND_END]
    assert _footer(refresh_counts(data), 1) == _footer(data, 1)
    assert _body(data).count(COUNT) == 1


def test_count_is_redone_after_editing():
    data = _make(f"[Solo]\n{BAR}").data
    parts = open_for_editing(data)["parts"]
    line = next(p for p in parts["b0"] if p["runs"] and p["runs"][0]["t"] == BAR)
    line["runs"][0]["t"] = "| C#m7 // F // G / |"
    result = refresh_counts(save_edited(data, parts))
    assert _body(result) == ["[Solo]", COUNT, "| C#m7 // F // G / |"]
    assert _assert_aligned(result) == 1
    line["runs"][0]["t"] = "| C /// |"
    result = refresh_counts(save_edited(data, parts))
    assert _body(result) == ["[Solo]", "| C /// |"] and len(_footer(result)) == 3


def test_wrong_number_of_positions_is_a_doubt():
    assert odd_bars("| C // F // G | F / G / | G/B | C F |") == ["| C // F // G | (7 posições; em 4/4 são 4, ou 8 em colcheias)"]
    assert "7 posições" in _make("[Solo]\n| C // F // G |").doubts[0]


def test_counting_beats_is_not_nashville():
    request = ConversionRequest(ConversionMode.NASHVILLE_TO_CHORDS, None, "D")
    for text in ("1 2 3", "1 2 3 4 5 6", "1 2 3 4", "1 2 3 4 5 6 7 8", "  1 & 2 & 3 & 4 &"):
        assert convert_musical_text(text, request) == text
    assert convert_musical_text("| 1 // 4 // 5 / |", request) == "| D // G // A / |"
    assert convert_musical_text("1 4 5 1", request) == "D G A D"
