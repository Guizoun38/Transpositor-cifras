"""Cria ou atualiza o Excel "Setlist e Cifras.xlsx" a partir da pasta Cifras Acordes.

Lê cada Word "Música - Ministro - Tom X.docx" (e o PDF com o mesmo nome), tira do cabeçalho o
artista, o tom original, o Bpm, o compasso e o link do YouTube, e escreve:
  - "Cifras": uma linha por cifra (por ministro), com filtros;
  - "Por música": uma linha por música, com o tom de cada ministro e os tons femininos/masculinos;
  - "Setlist": a folha que o Gui preenche (escolhe música e ministro; tom e links aparecem sozinhos).
A folha "Setlist" nunca é apagada: ao atualizar, só "Cifras" e "Por música" são refeitas.

Uso: python3 atualizar_excel_setlist.py "<pasta Cifras Acordes>" ["<pasta onde fica o Excel>"]
Sem a 2.ª pasta, o Excel fica na pasta acima da das cifras (ex.: "Ativa - Coord").
"""
import datetime as dt
import os
import re
import sys
import unicodedata

from docx import Document
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

EXCEL = "Setlist e Cifras.xlsx"
MINISTERS = {"Ap Daniela": "Feminina", "Pra. Giovanna": "Feminina", "Pra. Erika": "Feminina",
             "Guilherme": "Masculina"}
NAME_RE = re.compile(r"^(?P<song>.+?) - (?P<who>[^-]+?) - Tom (?P<key>[A-G][#b]?m?)$")
ARTIST_RE = re.compile(r"Artista/Banda:\s*(?P<artist>.*?)\s*[–-]\s*Tom\s*:?\s*(?P<key>[A-G][#b]?m?)"
                       r"(?:\s*;\s*Bpm\s*(?P<bpm>[\d.,]+))?(?:\s*;\s*(?P<time>\d+/\d+))?", re.I)
HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="77206D")
LINK = Font(color="0563C1", underline="single")


def letters(text):
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", text).lower())


def minister(name):
    for known in MINISTERS:
        if letters(known) in letters(name) or letters(name) in letters(known):
            return known
    return name.strip()


def clean_link(url):
    """Só o vídeo: tira do link o que o YouTube junta da pesquisa e das listas."""
    match = re.search(r"[?&]v=([\w-]{6,})", url or "")
    return f"https://www.youtube.com/watch?v={match.group(1)}" if match else (url or "")


def read_sheet(folder, filename):
    base = filename[:-5]
    match = NAME_RE.match(base)
    row = {"song": base, "who": "", "key": "", "artist": "", "original": "", "bpm": "", "time": "",
           "link": "", "word": filename, "pdf": base + ".pdf" if os.path.exists(os.path.join(folder, base + ".pdf")) else ""}
    if match:
        row.update(song=match["song"].strip(), who=minister(match["who"]), key=match["key"])
    try:
        header = Document(os.path.join(folder, filename)).sections[0].header
    except Exception:  # Word estragado ou aberto noutro programa
        return row
    for paragraph in header.paragraphs:
        found = ARTIST_RE.search(paragraph.text)
        if found:
            row.update(artist=found["artist"], original=found["key"], bpm=found["bpm"] or "", time=found["time"] or "")
            break
    for rel in header.part.rels.values():
        if rel.reltype.endswith("/hyperlink"):
            row["link"] = clean_link(rel.target_ref)
            break
    return row


def collect(folder):
    rows = [read_sheet(folder, name) for name in sorted(os.listdir(folder))
            if name.lower().endswith(".docx") and not name.startswith(("~$", "_"))]
    words = {name[:-5] for name in os.listdir(folder) if name.lower().endswith(".docx")}
    for name in sorted(os.listdir(folder)):  # cifras que só existem em PDF
        if name.lower().endswith(".pdf") and name[:-4] not in words and not name.startswith(("_", EXCEL[:-5])):
            match = NAME_RE.match(name[:-4])
            rows.append({"song": match["song"] if match else name[:-4], "who": minister(match["who"]) if match else "",
                         "key": match["key"] if match else "", "artist": "", "original": "", "bpm": "", "time": "",
                         "link": "", "word": "", "pdf": name})
    return sorted(rows, key=lambda r: (letters(r["song"]), r["who"]))


def header_row(sheet, titles, widths):
    sheet.append(titles)
    for cell, width in zip(sheet[1], widths):
        cell.font, cell.fill = HEAD, HEAD_FILL
        cell.alignment = Alignment(vertical="center")
        sheet.column_dimensions[cell.column_letter].width = width
    sheet.freeze_panes = "A2"


def link_cell(cell, target, text):
    if target:
        cell.value = f'=HYPERLINK("{target}","{text}")'
        cell.font = LINK


def _number(text):
    try:
        value = float(text.replace(",", "."))
        return int(value) if value.is_integer() else value
    except (AttributeError, ValueError):
        return text


def write_cifras(book, rows, prefix=""):
    sheet = book.create_sheet("Cifras", 0)
    header_row(sheet, ["Música", "Ministro", "Voz", "Tom", "Tom original", "Artista/Banda", "Bpm", "Compasso",
                       "YouTube", "Word", "PDF", "Chave", "Link YouTube", "Ficheiro Word", "Ficheiro PDF"],
               [38, 16, 11, 7, 12, 30, 7, 10, 12, 10, 8, 4, 4, 4, 4])
    for index, row in enumerate(rows, start=2):
        sheet.append([row["song"], row["who"], MINISTERS.get(row["who"], ""), row["key"], row["original"],
                      row["artist"], _number(row["bpm"]), row["time"], None, None, None, f'{row["song"]}|{row["who"]}',
                      row["link"], prefix + row["word"] if row["word"] else "", prefix + row["pdf"] if row["pdf"] else ""])
        link_cell(sheet.cell(index, 9), row["link"], "Ouvir")
        link_cell(sheet.cell(index, 10), prefix + row["word"] if row["word"] else "", "Abrir")
        link_cell(sheet.cell(index, 11), prefix + row["pdf"] if row["pdf"] else "", "Abrir")
    for column in "LMNO":  # colunas de apoio para a Setlist
        sheet.column_dimensions[column].hidden = True
    table = Table(displayName="Cifras", ref=f"A1:O{max(2, len(rows) + 1)}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium7", showRowStripes=True)
    sheet.add_table(table)


def write_by_song(book, rows):
    sheet = book.create_sheet("Por música", 1)
    names = list(MINISTERS)
    header_row(sheet, ["Música", "Artista/Banda", "Tom original", *names, "Tons femininos", "Tons masculinos", "YouTube"],
               [38, 30, 12, 12, 14, 12, 12, 22, 18, 12])
    songs = {}
    for row in rows:
        songs.setdefault(row["song"], []).append(row)
    for index, (song, items) in enumerate(songs.items(), start=2):
        first = next((r for r in items if r["artist"]), items[0])
        keys = {r["who"]: r["key"] for r in items}
        female = sorted({r["key"] for r in items if MINISTERS.get(r["who"]) == "Feminina"})
        male = sorted({r["key"] for r in items if MINISTERS.get(r["who"]) == "Masculina"})
        sheet.append([song, first["artist"], first["original"], *[keys.get(n, "") for n in names],
                      ", ".join(female), ", ".join(male), None])
        link_cell(sheet.cell(index, len(names) + 6), next((r["link"] for r in items if r["link"]), ""), "Ouvir")
    table = Table(displayName="PorMusica", ref=f"A1:{sheet.cell(1, len(names) + 6).column_letter}{max(2, len(songs) + 1)}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium7", showRowStripes=True)
    sheet.add_table(table)


def setlist_lists(sheet):
    """Listas de escolha da Setlist. O Excel guarda-as num formato que o openpyxl não relê, por isso
    voltam a ser postas em cada atualização."""
    sheet.data_validations.dataValidation = []
    songs = DataValidation(type="list", formula1="='Por música'!$A$2:$A$1000", allow_blank=True)
    people = DataValidation(type="list", formula1=f'"{",".join(MINISTERS)}"', allow_blank=True)
    sheet.add_data_validation(songs)
    sheet.add_data_validation(people)
    last = max(24, sheet.max_row)
    songs.add(f"B5:B{last}")
    people.add(f"C5:C{last}")


def write_setlist(book):
    sheet = book.create_sheet("Setlist", 2)
    sheet["A1"], sheet["A2"] = "Setlist", "Data:"
    sheet["A1"].font = Font(bold=True, size=16, color="77206D")
    sheet["A2"].font = Font(bold=True)
    titles = ["#", "Música", "Ministro", "Tom", "YouTube", "Cifra (Word)", "Cifra (PDF)", "Notas"]
    for column, (title, width) in enumerate(zip(titles, [4, 38, 16, 7, 10, 12, 11, 30]), start=1):
        cell = sheet.cell(4, column, title)
        cell.font, cell.fill = HEAD, HEAD_FILL
        sheet.column_dimensions[cell.column_letter].width = width
    for row in range(5, 25):
        key = f'$B{row}&"|"&$C{row}'
        match = f"MATCH({key},Cifras!$L:$L,0)"
        sheet.cell(row, 1, row - 4)
        sheet.cell(row, 4, f'=IF(B{row}="","",IFERROR(INDEX(Cifras!$D:$D,{match}),"sem cifra"))')
        for column, source, text in ((5, "M", "Ouvir"), (6, "N", "Abrir"), (7, "O", "Abrir")):
            target = f"INDEX(Cifras!${source}:${source},{match})"
            formula = f'=IFERROR(IF({target}="","",HYPERLINK({target},"{text}")),"")'
            sheet.cell(row, column, formula).font = LINK
    sheet.freeze_panes = "A5"


def write_help(book, count, when):
    sheet = book.create_sheet("Como usar")
    lines = [
        "Como usar este Excel",
        "",
        "Cifras: uma linha por cifra (cada ministro tem a sua). Use as setas do cabeçalho para filtrar por música, ministro, voz ou tom.",
        "Por música: uma linha por música, com o tom de cada ministro e os tons femininos e masculinos.",
        "Setlist: escolha a música e o ministro nas listas; o tom e os links aparecem sozinhos.",
        "",
        "Os nomes dos ficheiros têm de seguir: Música - Ministro - Tom X (ex.: Boa Parte - Pra. Giovanna - Tom E).",
        "Os links abrem o Word e o PDF que estão na pasta Cifras Acordes.",
        "Quando juntar cifras novas à pasta, o Claude atualiza as folhas Cifras e Por música. A folha Setlist fica como está.",
        "",
        f"Última atualização: {when} · {count} cifras",
    ]
    for line in lines:
        sheet.append([line])
    sheet["A1"].font = Font(bold=True, size=14, color="77206D")
    sheet.column_dimensions["A"].width = 120


def main(folder, excel_folder=None):
    folder = os.path.abspath(folder)
    excel_folder = os.path.abspath(excel_folder or os.path.dirname(folder))
    rows = collect(folder)
    path = os.path.join(excel_folder, EXCEL)
    prefix = os.path.relpath(folder, excel_folder).replace(os.sep, "/") + "/"
    prefix = "" if prefix == "./" else prefix
    when = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    if os.path.exists(path):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            book = load_workbook(path)
        for name in ("Cifras", "Por música", "Como usar"):
            if name in book.sheetnames:
                del book[name]
    else:
        book = Workbook()
        del book[book.active.title]
    write_cifras(book, rows, prefix)
    write_by_song(book, rows)
    if "Setlist" not in book.sheetnames:
        write_setlist(book)
    setlist_lists(book["Setlist"])
    write_help(book, len(rows), when)
    book.active = 0
    try:
        book.save(path)
    except PermissionError:
        print("O Excel está aberto no computador: feche-o e volte a atualizar.")
        sys.exit(2)
    unnamed = [r["word"] or r["pdf"] for r in rows if not r["who"]]
    no_link = sorted({r["song"] for r in rows if not r["link"]})
    print(f"{len(rows)} cifras, {len({r['song'] for r in rows})} músicas")
    print("Nome fora do padrão:", unnamed or "nenhum")
    print("Sem link:", no_link or "nenhuma")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".", sys.argv[2] if len(sys.argv) > 2 else None)
