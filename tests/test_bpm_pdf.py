import io

import pytest
from docx import Document

from infrastructure.bpm_lookup import best_match, find_bpm, search_link
from infrastructure.word_to_pdf import docx_to_pdf, soffice_path


def test_best_match_wants_same_title_and_artist_with_bpm():
    songs = [
        {"title": "Bondade de Deus", "tempo": "", "artist": {"name": "Isaias Saad"}},
        {"title": "Bondade de Deus", "tempo": "68", "artist": {"name": "Outra Banda"}},
        {"title": "Bondade de Deus", "tempo": "70", "artist": {"name": "Isaías Saad"}},
    ]
    assert best_match(songs, "bondade de deus", "Isaias Saad")["tempo"] == "70"
    assert best_match(songs, "Outra música", "Isaias Saad") is None


def test_without_key_there_is_no_search():
    assert find_bpm("Bondade de Deus", "Isaias Saad", "") is None
    assert "multitracks" in search_link("Bondade de Deus", "Isaias Saad")


@pytest.mark.skipif(not soffice_path(), reason="sem LibreOffice")
def test_word_becomes_pdf():
    document = Document()
    document.add_paragraph("Verso")
    data = io.BytesIO()
    document.save(data)
    assert docx_to_pdf(data.getvalue()).startswith(b"%PDF")
