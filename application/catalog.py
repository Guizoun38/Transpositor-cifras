"""Catálogo das cifras do grupo para a "Setlist do evento".

De hora a hora, o robô do GitHub junta as cifras da pasta Cifras Acordes num pacote trancado com a
palavra do grupo (ferramentas/empacotar_cifras.py). O site descarrega esse pacote e abre-o com a
palavra que o ministro escreve. Sem a palavra, o pacote não se lê.
"""
import base64
import io
import json
import os
import re
import urllib.request
import zipfile

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

PACKAGE_URL = os.environ.get("CIFRAS_PACOTE_URL") or "https://github.com/Guizoun38/Transpositor-cifras/releases/download/cifras-dados/cifras.bin"
MAGIC = b"CPv1"
NAME_RE = re.compile(r"^(?P<song>.+?) - (?P<who>[^-]+?) - Tom (?P<key>[A-G][#b]?m?)$")


class WrongPassword(ValueError):
    pass


def _fernet(password: str, salt: bytes) -> Fernet:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=300_000)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(password.strip().encode())))


def lock(data: bytes, password: str) -> bytes:
    salt = os.urandom(16)
    return MAGIC + salt + _fernet(password, salt).encrypt(data)


def unlock(data: bytes, password: str) -> bytes:
    if not data.startswith(MAGIC):
        raise WrongPassword("O pacote das cifras está estragado.")
    try:
        return _fernet(password, data[4:20]).decrypt(data[20:])
    except InvalidToken as exc:
        raise WrongPassword("A palavra do grupo não está certa.") from exc


def build_package(folder: str, rows: list[dict]) -> bytes:
    """Zip com catalogo.json (uma linha por cifra) e os Word."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        entries = []
        for row in rows:
            if not row.get("word"):
                continue
            package.write(os.path.join(folder, row["word"]), "cifras/" + row["word"])
            entries.append({k: row.get(k, "") for k in ("song", "who", "key", "artist", "original", "bpm", "link", "word")})
        package.writestr("catalogo.json", json.dumps(entries, ensure_ascii=False))
    return buffer.getvalue()


def download_package(url: str = "", timeout: int = 30) -> bytes:
    url = url or PACKAGE_URL
    request = urllib.request.Request(url, headers={"User-Agent": "CifraPronta/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def open_package(data: bytes, password: str) -> tuple[list[dict], dict[str, bytes]]:
    """(catálogo, {nome do Word: bytes})."""
    with zipfile.ZipFile(io.BytesIO(unlock(data, password))) as package:
        entries = json.loads(package.read("catalogo.json"))
        files = {name[len("cifras/"):]: package.read(name) for name in package.namelist() if name.startswith("cifras/")}
    return entries, files
