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


def test_only_one_name_is_the_artist():
    assert artist_line("", "Gabi Sampaio") == "Gabi Sampaio"
    assert artist_line("  ", "Gabi Sampaio") == "Gabi Sampaio"
    for names in ({"artist": "Gabi Sampaio"}, {"author": "Gabi Sampaio"}):
        meta = SongMeta("Teste", original_key="A", time_signature="4/4", link="https://youtu.be/x", **names)
        sheet = create_sheets(meta, TEXT, "A", [("Guilherme", "A")])[0]
        assert "Artista/Banda: Gabi Sampaio - Tom A; 4/4" in _header(sheet)
        assert read_docx_songs(sheet.data)[0][0].artist == "Gabi Sampaio"


def test_artist_from_cifra_club_head():
    from domain.sheet import head_artist
    text = "Vitorioso És\nGabi Sampaio\nTom: A\n" + TEXT
    assert head_artist(text, "vitorioso es") == "Gabi Sampaio"
    assert head_artist(text, "Outra música") == ""
    assert head_artist(TEXT, "Vitorioso És") == ""


CIFRA = """Vitorioso És
Gabi Sampaio
Composição de Gabi Sampaio. Essa informação está errada?

[Intro]
A E/G# F#m7 Dsus4

[Verso]
A          C#m7   Bb
Lutamos com armas de fé
"""


def _create_page(artist=""):
    from streamlit.testing.v1 import AppTest
    page = AppTest.from_string("from presentation.streamlit_ui import _create_tab\n_create_tab()", default_timeout=120)
    page.run()
    page.text_input[0].set_value("Vitorioso És")
    page.text_input(key="create_artist").set_value(artist)
    next(w for w in page.text_input if w.label.startswith("Link")).set_value("https://youtu.be/x")
    page.text_area(key="sheet_text").set_value(CIFRA)
    page.multiselect(key="create_singers").set_value(["Guilherme"])
    return page.run()


def _click(page, label):
    return next(b for b in page.button if b.label.startswith(label)).click().run()


def test_name_survives_tidying_the_text_and_sheet_comes_in_nashville(monkeypatch):
    import presentation.streamlit_ui as ui
    downloads = []
    monkeypatch.setattr(ui, "_download", lambda label, data, filename, key: downloads.append((label, data, filename)))
    page = _click(_click(_create_page(), "Arrumar"), "Criar cifras")
    assert not page.exception
    assert page.text_input(key="create_artist").value == "Gabi Sampaio"
    assert [name for *_, name in downloads] == ["Vitorioso És - Guilherme - Tom A.docx"]
    downloads.clear()
    page.radio(key="create_format").set_value("Os dois").run()
    assert not page.exception
    assert [name for *_, name in downloads] == ["Vitorioso És - Guilherme - Tom A.docx",
                                                "Vitorioso És - Guilherme - Tom A - Nashville.docx"]
    document = Document(__import__("io").BytesIO(downloads[1][1]))
    lines = [p.text for p in document.paragraphs]
    assert "| 1 / 5/7 / | 6m7 /// | 4sus4 /// |" in lines
    assert "1\t3m7\tb2" in lines
    header = [p.text for p in document.sections[0].header.paragraphs]
    assert "Artista/Banda: Gabi Sampaio; 4/4" in header  # sem tom original escolhido
    assert "Guilherme – Tom A" in header
