"""Dados da página Live: as cifras em blocos (com cada acorde preso à sílaba) e as setlists por data.

Vão num só ficheiro trancado com a palavra do grupo, num formato que o navegador sabe abrir sozinho
(PBKDF2 + AES-GCM): b"CLv1" + sal (16) + número único (12) + dados.
"""
import base64
import hashlib
import io
import json
import os
import re
import urllib.error
import urllib.request

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from docx import Document
from docx.oxml.ns import qn

from application.catalog import WrongPassword
from application.sheet_creation import read_docx_songs
from domain.sheet import parse_sheet_text
from infrastructure.chord_align import available, text_width

MAGIC = b"CLv1"
ITERATIONS = 300_000  # igual em live/index.html
SITE_URL = "https://guizoun38.github.io/Transpositor-cifras/"
DISPATCH_URL = "https://api.github.com/repos/Guizoun38/Transpositor-cifras/actions/workflows/setlist-live.yml/dispatches"
SIZE = 10  # tamanho da letra nas cifras do grupo; só conta a proporção
VOWELS = "aeiouáéíóúâêôãõàü"
CLUSTERS = ("ch", "lh", "nh", "qu", "gu", "pr", "br", "tr", "dr", "cr", "gr", "fr", "vr", "pl", "bl", "cl", "gl", "fl")


# --- trancar ---------------------------------------------------------------------------------------------------

def _key(password: str, salt: bytes) -> bytes:
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS).derive(
        password.strip().encode())


def lock(content, password: str) -> bytes:
    salt, nonce = os.urandom(16), os.urandom(12)
    data = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()
    return MAGIC + salt + nonce + AESGCM(_key(password, salt)).encrypt(nonce, data, None)


def unlock(data: bytes, password: str):
    if not data.startswith(MAGIC):
        raise WrongPassword("O ficheiro do Live está estragado.")
    try:
        return json.loads(AESGCM(_key(password, data[4:20])).decrypt(data[20:32], data[32:], None))
    except InvalidTag as exc:
        raise WrongPassword("A palavra do grupo não está certa.") from exc


# --- cifras ----------------------------------------------------------------------------------------------------

def _columns(text: str, stop: float) -> tuple[list[float], float]:
    """Onde começa cada letra (em pontos), com as tabulações normais do Word."""
    x, xs = 0.0, []
    for char in text:
        xs.append(x)
        x = (int((x + .01) // stop) + 1) * stop if char == "\t" else x + text_width(char, SIZE)
    return xs, x


def syllable_starts(lyric: str) -> list[int]:
    """Onde começa cada sílaba (aproximado)."""
    starts = []
    for found in re.finditer(r"\S+", lyric):
        word = found.group().lower()
        starts.append(found.start())
        for j in range(1, len(word)):
            if word[j] in VOWELS and word[j - 1] not in VOWELS and any(c in VOWELS for c in word[:j - 1]):
                i = j - 1
                if word[i - 1:i + 1] in CLUSTERS:
                    i -= 1
                if i > 0:
                    starts.append(found.start() + i)
    return starts


def _snap(lyric: str, position: int) -> int:
    if position >= len(lyric.rstrip()):
        return position
    near = [start for start in syllable_starts(lyric) if abs(start - position) <= 2]
    if near:
        return min(near, key=lambda start: (abs(start - position), start))
    while lyric[position].isspace():
        position += 1
    return position


def chords_on_lyric(chords: str, lyric: str, notes=(), stop: float = 36) -> list[list[str]]:
    """"    G      D" sobre "Luz que vem" -> [["", "Luz "], ["G", "que "], ["D", "vem"]]. O 3.º valor é a indicação."""
    found = [(match.start(), match.group()) for match in re.finditer(r"\S+", chords)]
    if "\t" in chords or "\t" in lyric:
        chord_x, _ = _columns(chords, stop)
        lyric_x, end = _columns(lyric, stop)
        space = text_width(" ", SIZE)
        found = [(min(range(len(lyric_x)), key=lambda j: abs(lyric_x[j] - chord_x[i])) if chord_x[i] < end
                  else len(lyric) + round((chord_x[i] - end) / space), chord) for i, chord in found]
    positions, previous = [], 0
    for position, chord in found:
        previous = max(_snap(lyric, position), previous)
        positions.append((previous, chord))
    marks: dict[int, list[str]] = {}
    for index, note in notes:
        marks.setdefault(index, []).append(note)
    parts = [["", lyric[:positions[0][0]] if positions else lyric]]
    for number, (position, chord) in enumerate(positions, start=1):
        end = positions[number][0] if number < len(positions) else max(len(lyric), position)
        parts.append([chord, lyric[position:end]] + ([" ".join(marks[number])] if number in marks else []))
    for part in parts:
        part[1] = re.sub(r"\s+", " ", part[1])
    parts[0][1] = parts[0][1].lstrip()
    if 0 in marks:
        parts[0].append(" ".join(marks[0]))
    elif not parts[0][1]:
        parts.pop(0)
    return parts


def _lines(block, stop: float) -> list[dict]:
    lines, result, index = [line for line in block.lines if line.kind != "note"], [], 0
    while index < len(lines):
        line = lines[index]
        following = lines[index + 1] if index + 1 < len(lines) else None
        index += 1
        text = re.sub(r"\s+", " ", line.text).strip()
        if line.kind == "mark":
            result.append({"n": text})
        elif line.kind != "chords":
            result.append({"s": [["", text]]})
        elif "|" not in line.text and following is not None and following.kind == "lyrics":
            result.append({"s": chords_on_lyric(line.text, following.text, line.notes, stop)})
            index += 1
        else:
            result.append({"c": text, **({"n": ", ".join(note for _, note in line.notes)} if line.notes else {})})
    return result


def _base(name: str) -> str:
    return re.sub(r" \d+$", "", name)


def song_data(word: str, data: bytes, entry: dict) -> dict:
    """Uma cifra em Word -> os dados que a página desenha. Os blocos repetidos vão por extenso."""
    settings = Document(io.BytesIO(data)).settings.element.find(qn("w:defaultTabStop"))
    stop = int(settings.get(qn("w:val"))) / 20 if settings is not None else 36
    meta, text, key = read_docx_songs(data)[0]
    key = key or entry.get("key", "")
    written, blocks, song = {}, [], ""
    for block in parse_sheet_text(text, key):
        lines = _lines(block, stop)
        if lines:
            written.setdefault((block.song, block.name), lines)
        else:
            source = next((name for name in written if name == (block.song, block.name)), None) or next(
                (name for name in written if name[0] == block.song and _base(name[1]) == _base(block.name)), None)
            lines = written.get(source, [])
        blocks.append({"t": block.name, "r": "" if block.repeat == "1x" else block.repeat, "m": block.mark,
                       "l": lines, **({"g": block.song} if block.song and block.song != song else {})})
        song = block.song
    if not blocks or not key:
        raise ValueError("sem blocos ou sem tom")
    return {"id": hashlib.sha256(word.encode()).hexdigest()[:8], "f": word, "t": entry.get("song") or meta.title,
            "w": entry.get("who") or meta.singer, "k": key, "b": str(meta.bpm or ""), "c": meta.time_signature, "s": blocks}


def library(entries: list[dict], files: dict[str, bytes]) -> tuple[list[dict], list[str]]:
    """(cifras, avisos). Uma cifra que não se consegue ler fica de fora e não estraga as outras."""
    if not available():
        raise RuntimeError("Falta a letra Carlito: os acordes não ficavam na sílaba certa.")
    songs, problems = [], []
    for entry in entries:
        word = entry["word"]
        try:
            songs.append(song_data(word, files[word], entry))
        except Exception as exc:  # noqa: BLE001 - qualquer Word estranho só dá um aviso
            problems.append(f"{word}: {exc}")
    return songs, problems


# --- setlists --------------------------------------------------------------------------------------------------

def setlist(date: str, event: str, items: list[dict]) -> dict:
    """Uma setlist: data (AAAA-MM-DD), nome do evento e as músicas [{word, song, who, key}]. Vazia = tirar do Live."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or not event.strip():
        raise ValueError("Falta a data ou o nome do evento.")
    return {"id": hashlib.sha256(f"{date}|{event.strip().lower()}".encode()).hexdigest()[:8], "d": date, "e": event.strip(),
            "i": [{"f": item["word"], "t": item["song"], "w": item["who"], "k": item["key"]} for item in items]}


def check_setlist(content) -> dict:
    """Confirma que o que chegou é mesmo uma setlist, antes de a guardar."""
    return setlist(content["d"], content["e"],
                   [{"word": item["f"], "song": item["t"], "who": item["w"], "key": item["k"]} for item in content["i"]])


def send_setlist(content: dict, password: str, token: str, url: str = DISPATCH_URL) -> None:
    """Pede ao robô do GitHub que guarde a setlist. Vai trancada: ninguém a lê pelo caminho."""
    body = {"ref": "main", "inputs": {"dados": base64.b64encode(lock(content, password)).decode()}}
    request = urllib.request.Request(url, json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "Content-Type": "application/json",
        "User-Agent": "CifraPronta/1.0"})
    with urllib.request.urlopen(request, timeout=20):
        pass
