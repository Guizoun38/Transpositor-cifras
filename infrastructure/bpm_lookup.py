"""Procura o Bpm de uma música na API gratuita do GetSongBPM (https://getsongbpm.com/api).

Precisa de uma chave (GETSONGBPM_API_KEY). Sem chave, ou sem resultado, devolve None.
"""
import json
import re
import unicodedata
import urllib.parse
import urllib.request

API = "https://api.getsong.co/search/"


def _letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text or "").lower())


def best_match(songs: list[dict], title: str, artist: str = "") -> dict | None:
    """O resultado com o mesmo título (e o mesmo artista, se o soubermos) que tenha Bpm."""
    wanted_title, wanted_artist = _letters(title), _letters(artist)
    for song in songs:
        if not str(song.get("tempo") or "").strip():
            continue
        same_title = _letters(song.get("title", "")) == wanted_title
        found_artist = _letters((song.get("artist") or {}).get("name", ""))
        same_artist = not wanted_artist or wanted_artist in found_artist or found_artist in wanted_artist
        if same_title and same_artist and (found_artist or not wanted_artist):
            return song
    return None


def find_bpm(title: str, artist: str, api_key: str, timeout: int = 8) -> dict | None:
    """{"bpm": "72", "key": "E", "time": "4/4", "title": ..., "artist": ...} ou None."""
    if not (api_key and title.strip()):
        return None
    if artist.strip():
        query = {"type": "both", "lookup": f"song:{title.strip()} artist:{artist.strip()}"}
    else:
        query = {"type": "song", "lookup": title.strip()}
    url = API + "?" + urllib.parse.urlencode({"api_key": api_key, **query, "limit": 20})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "CifraPronta/1.0"}),
                                    timeout=timeout) as response:
            payload = json.load(response)
    except (OSError, ValueError):
        return None
    songs = payload.get("search") if isinstance(payload, dict) else None
    if not isinstance(songs, list):
        return None
    song = best_match(songs, title, artist)
    if not song:
        return None
    return {"bpm": str(song.get("tempo")).strip(), "key": song.get("key_of") or "", "time": song.get("time_sig") or "",
            "title": song.get("title", ""), "artist": (song.get("artist") or {}).get("name", "")}


def search_link(title: str, artist: str) -> str:
    """Pesquisa na internet pelo Bpm da música na MultiTracks, para confirmar à mão."""
    query = " ".join(part.strip() for part in (title, artist, "bpm site:multitracks.com") if part.strip())
    return "https://www.google.com/search?" + urllib.parse.urlencode({"q": query})
