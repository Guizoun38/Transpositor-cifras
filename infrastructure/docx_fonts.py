"""Põe todo o Word na letra Calibri, a das cifras do grupo.

Os Word do grupo têm os estilos em Calibri, mas o texto "Normal" (cabeçalho, nomes dos blocos) usa a
letra do tema (Aptos no Office novo). No PDF essa letra não existe e saía outra, feia. Com tudo em
Calibri, o Word e o PDF ficam iguais (no PDF a Calibri é a Carlito, com as mesmas medidas).
"""
import io
import re
import zipfile

FONT = "Calibri"
_THEME_FONT = re.compile(r'(<a:(?:latin) typeface=")[^"]*(")')
_DEFAULTS = re.compile(r"(<w:rPrDefault>\s*<w:rPr>)(.*?)(</w:rPr>)", re.S)
_RFONTS = re.compile(r"<w:rFonts\b[^>]*/>")
_THEME_ATTRS = re.compile(r'\s+w:(?:asciiTheme|hAnsiTheme)="[^"]*"')


def _fix_styles(xml: str) -> str:
    fonts = f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>'
    if _DEFAULTS.search(xml):
        def defaults(match):
            body = _RFONTS.sub("", match.group(2))
            return match.group(1) + fonts + body + match.group(3)
        xml = _DEFAULTS.sub(defaults, xml, count=1)
    # estilos que pedem a letra do tema (títulos do Word) passam também a Calibri
    xml = re.sub(r"<w:rFonts\b([^>]*)/>",
                 lambda m: f'<w:rFonts{_THEME_ATTRS.sub("", m.group(1))} w:ascii="{FONT}" w:hAnsi="{FONT}"/>'
                 if "asciiTheme" in m.group(1) and 'w:ascii="' not in m.group(1) else m.group(0), xml)
    return xml


def use_calibri(data: bytes) -> bytes:
    try:
        source = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return data
    output = io.BytesIO()
    with source, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == "word/styles.xml":
                content = _fix_styles(content.decode("utf-8")).encode("utf-8")
            elif item.filename.startswith("word/theme/") and item.filename.endswith(".xml"):
                content = _THEME_FONT.sub(rf"\g<1>{FONT}\g<2>", content.decode("utf-8")).encode("utf-8")
            target.writestr(item, content)
    return output.getvalue()
