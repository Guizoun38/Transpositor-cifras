import io
import json

import pytest

import application.live as live
from application.catalog import WrongPassword
from ferramentas import publicar_live
from tests.test_catalog import _sheet

ENTRY = {"song": "Canção", "who": "Ap Daniela", "key": "E", "word": "Canção - Ap Daniela - Tom E.docx"}


def test_data_only_opens_with_the_group_word():
    locked = live.lock({"a": "é"}, "ovelha azul")
    assert live.unlock(locked, " ovelha azul ") == {"a": "é"}
    with pytest.raises(WrongPassword):
        live.unlock(locked, "outra")


def test_chords_stay_on_their_syllable():
    assert live.chords_on_lyric("    G   D", "Luz que vem") == [["", "Luz "], ["G", "que "], ["D", "vem"]]
    # a meio da palavra vai para o início da sílaba; no fim da letra fica sozinho
    assert live.chords_on_lyric("      A       B", "Cantarei") == [["", "Canta"], ["A", "rei"], ["B", ""]]
    assert live.chords_on_lyric("G", "Luz", ((1, "break"),)) == [["G", "Luz", "break"]]


def test_word_tabs_are_measured():
    parts = live.chords_on_lyric("\tG", "Enquanto adoramos")
    assert parts[0][0] == "" and parts[1][0] == "G"
    assert "".join(part[1] for part in parts) == "Enquanto adoramos"


def test_song_data_has_blocks_and_key():
    song = live.song_data(ENTRY["word"], _sheet("Ap Daniela – Tom E"), ENTRY)
    assert (song["t"], song["w"], song["k"], song["b"]) == ("Canção", "Ap Daniela", "E", "70")
    assert song["s"][0]["t"] == "Verso"
    assert [part[0] for part in song["s"][0]["l"][0]["s"]] == ["E", "A"]


def test_a_broken_sheet_does_not_stop_the_others():
    songs, problems = live.library([ENTRY, {**ENTRY, "word": "má.docx"}],
                                   {ENTRY["word"]: _sheet("Ap Daniela – Tom E"), "má.docx": b"nada"})
    assert len(songs) == 1 and len(problems) == 1


def test_setlist_id_depends_on_date_and_event():
    item = {"word": ENTRY["word"], "song": "Canção", "who": "Guilherme", "key": "G"}
    first = live.setlist("2026-12-31", "Culto de Domingo", [item])
    assert first["id"] == live.setlist("2026-12-31", "culto de domingo ", [])["id"]
    assert first["id"] != live.setlist("2027-01-03", "Culto de Domingo", [item])["id"]
    assert live.check_setlist(first) == first
    with pytest.raises(ValueError):
        live.setlist("31/12/2026", "Culto", [])


def test_send_setlist_goes_locked(monkeypatch):
    sent = {}

    def fake(request, timeout):
        sent["body"], sent["auth"] = json.loads(request.data), request.headers["Authorization"]
        return io.BytesIO()
    monkeypatch.setattr(live.urllib.request, "urlopen", fake)
    content = live.setlist("2026-12-31", "Passagem de Ano", [])
    live.send_setlist(content, "ovelha", "chave")
    assert sent["auth"] == "Bearer chave" and "Passagem" not in json.dumps(sent["body"])
    monkeypatch.setenv("DADOS", sent["body"]["inputs"]["dados"])


def test_publish_site(tmp_path, monkeypatch):
    import base64
    from application.catalog import build_package, lock
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / ENTRY["word"]).write_bytes(_sheet("Ap Daniela – Tom E"))
    (tmp_path / "cifras.bin").write_bytes(lock(build_package(str(tmp_path / "in"), [ENTRY]), "ovelha"))
    item = {"word": ENTRY["word"], "song": "Canção", "who": "Guilherme", "key": "G"}
    for event, items in (("Ensaio", [item]), ("Vigília", [])):
        monkeypatch.setenv("DADOS", base64.b64encode(live.lock(live.setlist("2026-12-31", event, items), "ovelha")).decode())
        publicar_live.store(str(tmp_path / "sets"), "ovelha")
    (tmp_path / "sets" / "setlist-antiga.bin").write_bytes(live.lock({"i": [1]}, "palavra antiga"))
    publicar_live.site(str(tmp_path / "cifras.bin"), str(tmp_path / "sets"), str(tmp_path / "site"), "ovelha")
    data = live.unlock((tmp_path / "site" / "dados.bin").read_bytes(), "ovelha")
    assert [event["e"] for event in data["sets"]] == ["Ensaio"]  # a vazia foi tirada e a da palavra antiga ignorada
    assert len(data["songs"]) == 1
    assert "VERSAO" not in (tmp_path / "site" / "sw.js").read_text()
    monkeypatch.setenv("DADOS", base64.b64encode(live.lock({"d": "x"}, "outra")).decode())
    with pytest.raises(WrongPassword):
        publicar_live.store(str(tmp_path / "sets"), "ovelha")
