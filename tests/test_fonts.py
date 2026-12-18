import io

from docx import Document
from lxml import etree

from infrastructure.docx_fonts import use_calibri


def test_everything_in_calibri():
    document = Document()
    document.add_paragraph("[Verso]")
    data = io.BytesIO()
    document.save(data)
    fixed = Document(io.BytesIO(use_calibri(data.getvalue())))
    defaults = fixed.styles.element.find(
        ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPrDefault")
    xml = etree.tostring(defaults).decode()
    assert 'w:ascii="Calibri"' in xml
    assert "asciiTheme" not in xml
