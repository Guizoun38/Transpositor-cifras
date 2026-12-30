"""Diz se o Excel precisa de ser refeito: entraram, mudaram, mudaram de nome ou saíram cifras da pasta.

Compara a lista de cifras de agora (`rclone lsjson`) com a lista que ficou marcada dentro do Excel na última
atualização. Não olha para a data do Excel: uma cifra movida para a pasta traz a data em que foi feita, que
pode ser mais antiga do que o Excel, e quem edita a Setlist também muda a data do Excel.

Uso: python3 precisa_atualizar.py <cifras.json> <Excel>   (escreve "sim" ou "nao")
"""
import json
import sys
import warnings

from openpyxl import load_workbook

from atualizar_excel_setlist import folder_mark, saved_mark


def needs_update(items, excel_path):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            book = load_workbook(excel_path)
    except FileNotFoundError:
        return True
    return saved_mark(book) != folder_mark(items)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as listing:
        print("sim" if needs_update(json.load(listing), sys.argv[2]) else "nao")
