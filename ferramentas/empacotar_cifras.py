"""Junta as cifras da pasta num pacote trancado com a palavra do grupo (variável CHAVE_CIFRAS).

Uso: CHAVE_CIFRAS=... python3 ferramentas/empacotar_cifras.py "<pasta Cifras Acordes>" <ficheiro de saída>
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from application.catalog import build_package, lock  # noqa: E402
from atualizar_excel_setlist import collect  # noqa: E402


def main(folder: str, output: str) -> None:
    password = os.environ.get("CHAVE_CIFRAS", "")
    if not password.strip():
        print("Sem CHAVE_CIFRAS: não faço o pacote.")
        return
    rows = [row for row in collect(folder) if row["word"]]
    Path(output).write_bytes(lock(build_package(folder, rows), password))
    print(f"Pacote com {len(rows)} cifras.")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
