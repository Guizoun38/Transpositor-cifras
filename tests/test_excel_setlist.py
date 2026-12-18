import importlib.util
from pathlib import Path

from openpyxl import Workbook

_spec = importlib.util.spec_from_file_location(
    "atualizar_excel_setlist", Path(__file__).parents[1] / "ferramentas" / "atualizar_excel_setlist.py")
excel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(excel)


def test_minister_matches_only_the_same_person():
    assert excel.minister("Daniela") == "Ap Daniela"
    assert excel.minister("Pra Erika") == "Pra. Erika"
    assert excel.minister("Ana") == "Ana"  # não é a "Ap Daniela"


def test_new_minister_is_added_and_kept_with_its_voice():
    book = Workbook()
    people = excel.read_ministers(book)
    rows = [{"who": "Ana Sousa"}, {"who": "Guilherme"}]
    assert excel.add_new_ministers(people, rows) == ["Ana Sousa"]
    excel.write_ministers(book, people)
    book["Ministros"]["B6"] = "feminina"
    again = excel.read_ministers(book)
    assert again["Ana Sousa"] == "Feminina"
    assert excel.add_new_ministers(again, [{"who": "Ana Sousa"}]) == []
