import io

import pytest
from docx import Document

from application.catalog import WrongPassword, lock, open_package, unlock
from application.event import retune, sheet_key


def test_package_only_opens_with_the_group_word():
    locked = lock(b"cifras", "ovelha azul")
    assert unlock(locked, " ovelha azul ") == b"cifras"
    with pytest.raises(WrongPassword):
        unlock(locked, "outra")


def _sheet(singer_line: str) -> bytes:
    document = Document()
    header = document.sections[0].header
    header.paragraphs[0].text = "Canção"
    header.add_paragraph("Artista/Banda: Banda X - Tom E; Bpm 70; 4/4")
    header.add_paragraph(singer_line)
    document.add_paragraph("[Verso]")
    document.add_paragraph("E        A")
    document.add_paragraph("Luz que vem")
    data = io.BytesIO()
    document.save(data)
    return data.getvalue()


def test_retune_changes_key_and_who_sings():
    data = retune(_sheet("Ap Daniela – Tom E"), "Guilherme", "G")
    document = Document(io.BytesIO(data))
    header = [p.text for p in document.sections[0].header.paragraphs]
    assert "Guilherme – Tom G" in header
    assert "Artista/Banda: Banda X - Tom E; Bpm 70; 4/4" in header
    assert sheet_key(data) == "G"
    assert any(p.text.split() == ["G", "C"] for p in document.paragraphs)
