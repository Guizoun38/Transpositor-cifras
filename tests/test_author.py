from docx import Document

from application.sheet_creation import create_sheets, read_docx_songs
from domain.sheet import SongMeta, artist_line, composer, split_artist

TEXT = "[Verso]\nA      E\nLetra da música\n"


def _header(sheet):
    return [p.text for p in Document(__import__("io").BytesIO(sheet.data)).sections[0].header.paragraphs]


def test_author_only_when_different():
    assert artist_line("Gabi Sampaio", "Gabi Sampaio") == "Gabi Sampaio"
    assert artist_line("Gabi Sampaio", "") == "Gabi Sampaio"
    assert artist_line("Ministério Zoe", "Fulano e Sicrano") == "Ministério Zoe · Autor: Fulano e Sicrano"
    assert artist_line("Fernandinho", "fernandinho ") == "Fernandinho"


def test_composer_from_cifra_club():
    assert composer("Vitorioso És\nComposição de Gabi Sampaio. Essa informação está errada?\n[Intro]") == "Gabi Sampaio"
    assert composer("Composição: Ana e Rui\n") == "Ana e Rui"
    assert composer(TEXT) == ""


def test_split_artist():
    assert split_artist("Ministério Zoe · Autor: Fulano") == ("Ministério Zoe", "Fulano")
    assert split_artist("Gabi Sampaio") == ("Gabi Sampaio", "")


def test_header_and_read_back():
    meta = SongMeta("Teste", "Ministério Zoe", "A", "72", "4/4", "https://youtu.be/x", author="Fulano")
    sheet = create_sheets(meta, TEXT, "A", [("Guilherme", "A")])[0]
    assert any("Ministério Zoe · Autor: Fulano - Tom A" in line for line in _header(sheet))
    read = read_docx_songs(sheet.data)[0][0]
    assert (read.artist, read.author) == ("Ministério Zoe", "Fulano")
    same = create_sheets(SongMeta("Teste", "Gabi", "A", "", "4/4", "https://youtu.be/x", author="Gabi"),
                         TEXT, "A", [("Guilherme", "A")])[0]
    assert not any("Autor" in line for line in _header(same))


def test_author_label_is_bold():
    meta = SongMeta("Teste", "Ministério Zoe", "A", "", "4/4", "https://youtu.be/x", author="Fulano")
    sheet = create_sheets(meta, TEXT, "A", [("Guilherme", "A")])[0]
    header = Document(__import__("io").BytesIO(sheet.data)).sections[0].header
    line = next(p for p in header.paragraphs if "Autor" in p.text)
    assert [r.text for r in line.runs if r.bold][:2] == ["Artista/Banda: ", "Autor: "]


def test_version_in_title_and_file_name():
    from domain.sheet import version_title
    assert version_title("O Teu Amor Não Falha", "Templo Soul") == "O Teu Amor Não Falha (Versão Templo Soul)"
    assert version_title("O Teu Amor Não Falha", "versão do Templo Soul") == "O Teu Amor Não Falha (Versão Templo Soul)"
    assert version_title("O Teu Amor Não Falha", "") == "O Teu Amor Não Falha"
    meta = SongMeta(version_title("O Teu Amor Não Falha", "Templo Soul"), "Templo Soul", "A", "", "4/4",
                    "https://youtu.be/x", author="Nívia Soares")
    sheet = create_sheets(meta, TEXT, "A", [("Guilherme", "A")])[0]
    assert sheet.filename.startswith("O Teu Amor Não Falha (Versão Templo Soul) - Guilherme - Tom A")
