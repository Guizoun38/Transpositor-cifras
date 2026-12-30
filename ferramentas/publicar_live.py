"""Prepara os dados da página Live, trancados com a palavra do grupo (variável CHAVE_CIFRAS).

    python3 ferramentas/publicar_live.py site <cifras.bin> <pasta das setlists> <pasta do site>
    python3 ferramentas/publicar_live.py setlist <pasta de saída>      (a setlist vem na variável DADOS)
"""
import base64
import datetime
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.catalog import WrongPassword, open_package  # noqa: E402
from application.live import check_setlist, library, lock, unlock  # noqa: E402


def site(package: str, setlists: str, output: str, password: str) -> None:
    songs, problems = library(*open_package(Path(package).read_bytes(), password))
    if not songs:
        raise SystemExit("Nenhuma cifra se conseguiu ler: não publico o Live vazio.")
    events = []
    for path in sorted(Path(setlists).glob("setlist-*.bin")):
        try:
            event = unlock(path.read_bytes(), password)
        except WrongPassword:  # guardada com uma palavra do grupo antiga
            continue
        if event["i"]:
            events.append(event)
    now = datetime.datetime.now(datetime.timezone.utc)
    source, folder = Path(__file__).resolve().parents[1] / "live", Path(output)
    shutil.copytree(source, folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.md"))
    worker = folder / "sw.js"
    worker.write_text(worker.read_text(encoding="utf-8").replace("VERSAO", now.strftime("%Y%m%d%H%M%S")), encoding="utf-8")
    (folder / "dados.bin").write_bytes(lock({"feito": now.isoformat(), "songs": songs, "sets": events}, password))
    # Os registos do GitHub são públicos: só números, sem nomes de músicas.
    print(f"Live com {len(songs)} cifras e {len(events)} setlists. Cifras que não se conseguiram ler: {len(problems)}.")


def store(output: str, password: str) -> None:
    event = check_setlist(unlock(base64.b64decode(os.environ["DADOS"], validate=True), password))
    Path(output).mkdir(parents=True, exist_ok=True)
    (Path(output) / f"setlist-{event['id']}.bin").write_bytes(lock(event, password))
    print("Setlist guardada.")


if __name__ == "__main__":
    word = os.environ.get("CHAVE_CIFRAS", "")
    if not word.strip():
        raise SystemExit("Falta a CHAVE_CIFRAS.")
    if sys.argv[1] == "site":
        site(*sys.argv[2:5], word)
    else:
        store(sys.argv[2], word)
