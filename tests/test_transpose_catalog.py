"""O separador Transpor também abre as cifras do grupo, com a mesma palavra da setlist."""
import io

import pytest
from docx import Document
from streamlit.testing.v1 import AppTest

import application.catalog as catalog
from application.event import sheet_key
from tests.test_catalog import _sheet

WORD = "Canção - Ap Daniela - Tom E.docx"


@pytest.fixture
def page(tmp_path, monkeypatch):
    import streamlit as st
    st.cache_data.clear()
    (tmp_path / WORD).write_bytes(_sheet("Ap Daniela – Tom E"))
    rows = [{"song": "Canção", "who": "Ap Daniela", "key": "E", "word": WORD}]
    locked = catalog.lock(catalog.build_package(str(tmp_path), rows), "ovelha azul")
    monkeypatch.setattr(catalog, "download_package", lambda *_: locked)
    monkeypatch.setattr("presentation.streamlit_ui.download_package", lambda *_: locked)
    monkeypatch.setattr("presentation.streamlit_ui.docx_to_pdf", lambda _: None)
    script = ("from presentation.streamlit_ui import _event_tab, _transpose_tab\n"
              "_transpose_tab()\n_event_tab()")
    page = AppTest.from_string(script, default_timeout=120).run()
    page.radio(key="transpose_source").set_value("Cifras do grupo").run()
    yield page
    st.cache_data.clear()


def _has(widgets, key):
    return any(widget.key == key for widget in widgets)


def test_library_stays_closed_without_the_right_word(page):
    assert not page.exception and not _has(page.selectbox, "transpose_song")
    page.text_input(key="transpose_group_word").set_value("outra").run()
    assert [e.value for e in page.error] == ["A palavra do grupo não está certa."]
    assert not _has(page.selectbox, "transpose_song") and "group_word" not in page.session_state


@pytest.mark.parametrize("prefix", ["transpose", "event"])
def test_the_word_opens_both_tabs(page, prefix):
    page.text_input(key=f"{prefix}_group_word").set_value("ovelha azul").run()
    assert not page.exception
    assert _has(page.selectbox, "transpose_song") and _has(page.multiselect, "event_songs")


def test_transposes_a_sheet_from_the_library(page):
    page.text_input(key="transpose_group_word").set_value("ovelha azul").run()
    page.selectbox(key="transpose_song").set_value("Canção — Ap Daniela (Tom E)").run()
    assert page.selectbox(key=f"transpose_key_{WORD}").value == "E"
    page.selectbox(key=f"transpose_who_{WORD}").set_value("Guilherme")
    page.selectbox(key=f"transpose_key_{WORD}").set_value("G")
    page.radio(key="transpose_format").set_value("Os dois").run()
    page.button(key="transpose_make").click().run()
    assert not page.exception and not page.error
    chords, numbers = page.session_state["transposed"][1]
    assert chords[0] == "Canção - Guilherme - Tom G.docx"
    assert numbers[0] == "Canção - Guilherme - Tom G - Nashville.docx"
    assert sheet_key(chords[1]) == "G"
    lines = lambda data: [p.text.split() for p in Document(io.BytesIO(data)).paragraphs]
    assert ["G", "C"] in lines(chords[1]) and ["1", "4"] in lines(numbers[1])
    page.selectbox(key=f"transpose_key_{WORD}").set_value("A").run()
    assert not page.success  # o resultado antigo sai do ecrã ao mudar o tom


def test_setlist_goes_to_live_only_with_the_key(page, monkeypatch):
    sent = []
    monkeypatch.setattr("presentation.streamlit_ui.send_setlist", lambda *args: sent.append(args))
    monkeypatch.delenv("LIVE_TOKEN", raising=False)
    page.text_input(key="event_group_word").set_value("ovelha azul").run()
    page.multiselect(key="event_songs").set_value(["Canção — Ap Daniela (Tom E)"]).run()
    assert not page.exception and not _has(page.button, "event_live_save")
    monkeypatch.setenv("LIVE_TOKEN", "chave")
    page.run()
    page.button(key="event_live_save").click().run()
    assert not page.exception and page.success
    content, word, token = sent[0]
    assert (word, token, content["e"]) == ("ovelha azul", "chave", "Culto de Domingo")
    assert content["i"] == [{"f": WORD, "t": "Canção", "w": "Ap Daniela", "k": "E"}]
    page.button(key="event_live_remove").click().run()
    assert sent[1][0]["i"] == [] and sent[1][0]["id"] == content["id"]
