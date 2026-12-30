import json
import subprocess
import sys
from pathlib import Path

from docx import Document
from openpyxl import load_workbook

TOOLS = Path(__file__).parents[1] / "ferramentas"


def item(name, when="2026-12-30T15:59:44Z", size=10):
    return {"Name": name, "Size": size, "ModTime": when}


def run(script, *args):
    done = subprocess.run([sys.executable, str(TOOLS / script), *map(str, args)], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def needs(tmp_path, items):
    listing = tmp_path / "agora.json"
    listing.write_text(json.dumps(items), encoding="utf-8")
    return run("precisa_atualizar.py", listing, tmp_path / "Setlist e Cifras.xlsx")


def test_any_change_in_the_folder_refreshes_the_excel_whatever_the_dates(tmp_path):
    folder = tmp_path / "Cifras Acordes"
    folder.mkdir()
    Document().save(folder / "Boa Parte - Guilherme - Tom E.docx")
    old = [item("Boa Parte - Guilherme - Tom E.docx")]
    assert needs(tmp_path, old) == "sim"  # ainda não há Excel
    listing = tmp_path / "cifras.json"
    listing.write_text(json.dumps(old), encoding="utf-8")
    run("atualizar_excel_setlist.py", folder, tmp_path, listing)
    assert needs(tmp_path, old) == "nao"

    # Quem edita a Setlist muda a data do Excel, mas não a marca.
    path = tmp_path / "Setlist e Cifras.xlsx"
    book = load_workbook(path)
    book["Setlist"]["B5"] = "Boa Parte"
    book.save(path)
    assert needs(tmp_path, old) == "nao"

    # Cifra feita há meses e movida só agora para a pasta (caso de 30/12/2026).
    assert needs(tmp_path, old + [item("Vitória No Deserto - Ap Daniela - Tom G.docx", "2026-01-01T00:00:00Z")]) == "sim"
    assert needs(tmp_path, []) == "sim"  # apagada
    assert needs(tmp_path, [item("Boa Parte - Guilherme - Tom F.docx")]) == "sim"  # outro nome
    assert needs(tmp_path, [item(old[0]["Name"], "2026-12-30T18:00:00Z")]) == "sim"  # gravada de novo
    assert needs(tmp_path, old + [item("~$a Parte.docx"), item("_renomeacoes.txt")]) == "nao"  # não são cifras

    run("atualizar_excel_setlist.py", folder, tmp_path, listing)
    assert load_workbook(path)["Setlist"]["B5"].value == "Boa Parte"
