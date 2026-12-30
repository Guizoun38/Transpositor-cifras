import io
import os
from pathlib import Path

import streamlit as st

from application.catalog import WrongPassword, download_package, open_package
from application.live import SITE_URL, send_setlist, setlist
from application.event import build_event, next_sunday, numbers_filename, retune, to_numbers, transpose_sheet
from application.models import ConversionRequest
from application.zip_files import zip_for_windows
from application.sheet_creation import (create_sheets, detect_key, learn_column_break, read_docx_songs,
                                        standardize_docx)
from application.use_cases import process_document
from domain.models import ConversionMode
from domain.music import TONES
from domain.sheet import (SINGERS, SongMeta, version_title, artist_line, bars_with_notes, composer, chords_to_bars, guess_key, head_artist, organize_blocks, parse_sheet_text, song_head,
                          song_to_text)
from infrastructure.bpm_lookup import find_bpm, search_link
from infrastructure.docx_fonts import use_calibri
from infrastructure.word_to_pdf import docx_to_pdf
from presentation.edit_tab import edit_tab
from presentation.style import CSS, HERO

LABELS = {ConversionMode.CHORDS_TO_CHORDS: "Acordes para acordes",
          ConversionMode.CHORDS_TO_NASHVILLE: "Acordes para Nashville",
          ConversionMode.NASHVILLE_TO_CHORDS: "Nashville para acordes"}
OTHER_SINGER = "Outra pessoa…"
OTHER_EVENT = "Outro…"
FROM_GROUP, FROM_COMPUTER = "Cifras do grupo", "Ficheiros do meu computador"
# Acordes, números ou os dois: para cada opção, os ficheiros a fazer (True = em números do Nashville).
FORMATS = {"Acordes": [False], "Nashville (números)": [True], "Os dois": [False, True]}
EVENT_NAMES = ["Culto de Domingo", "Ensaio", "Reunião de Membros", "Conferência", "Vigília", OTHER_EVENT]
SHEET_HELP = (
    "Pode colar o texto copiado do Cifra Club: as linhas de tablatura e de créditos saem sozinhas. "
    "Se não houver nomes de blocos, a app separa pelas linhas em branco e adivinha os nomes "
    "(Intro, Verso, Pré-Refrão, Refrão, Ponte, Interlúdio...), e avisa para confirmar. "
    "Se só alguns blocos tiverem nome (ex.: só [Intro]), esses ficam e o resto separa-se da mesma maneira. "
    "Escreva cada bloco com o nome entre parênteses retos, por exemplo [Verso], [Refrão] 2x. "
    "Ponha os acordes na linha de cima da letra. Um bloco igual a um anterior fica só com o título; "
    "se a letra ou os acordes mudarem, a app numera sozinha (Verso 1, Verso 2...). "
    "Escreva ? a seguir a um acorde de que não tem a certeza (ex.: Am7?): a app avisa no ecrã. "
    "Em qualquer bloco sem letra (Intro, Interlúdio, Vamp...), acordes soltos (A B C#m) passam a compassos: | A /// | B /// | C#m /// |. Notas de passagem (A E/G# F#m, D D4 D) ficam no compasso do acorde anterior: | A / E/G# / |. "
    "Acordes no contratempo: escreva o compasso com 8 posições em 4/4 (| C // F // G / |) ou com 6 em 3/4 e 6/8 (| C // F // |); cada acorde e cada / vale 1 colcheia. A app põe sozinha a contagem por cima e a explicação no rodapé. "
    "Indicações para os músicos: entre chavetas, a seguir ao acorde ou ao nome do bloco, ex.: Eb {break} ou [Ponte] 2x {só voz}. No Word saem a roxo, sem chavetas. "
    "Medley: antes de cada música escreva uma linha com # e o nome, ex.: # Santidade. No Word, o nome "
    "fica a negrito e realçado a amarelo, e o título do ficheiro junta as músicas: Santidade + Primeira essência."
)


@st.cache_data(show_spinner=False, max_entries=200)
def _pdf_of(data: bytes) -> bytes | None:
    return docx_to_pdf(data)


def _download(label: str, data: bytes, filename: str, key: str):
    """Botões para descarregar em Word e em PDF (um Word passa a PDF com o LibreOffice)."""
    if not filename.lower().endswith(".docx"):
        st.download_button(f"{label} {filename}", data, filename, key=key)
        return
    data = use_calibri(data)
    columns = st.columns(2)
    columns[0].download_button(f"📄 {label} em Word", data, filename, key=f"{key}_word",
                               help=filename, use_container_width=True)
    with st.spinner("A preparar o PDF…"):
        pdf = _pdf_of(data)
    if pdf:
        columns[1].download_button(f"📕 {label} em PDF", pdf, filename[:-5] + ".pdf", key=f"{key}_pdf",
                                   mime="application/pdf", help=filename[:-5] + ".pdf", use_container_width=True)
    else:
        columns[1].caption("O PDF não ficou pronto. Abra o Word e grave como PDF.")


def _api_key() -> str:
    try:
        return st.secrets.get("GETSONGBPM_API_KEY", "") or os.environ.get("GETSONGBPM_API_KEY", "")
    except Exception:  # sem ficheiro de segredos
        return os.environ.get("GETSONGBPM_API_KEY", "")


@st.cache_data(show_spinner=False, ttl=7 * 24 * 3600)
def _bpm_of(title: str, artist: str, api_key: str) -> dict | None:
    return find_bpm(title, artist, api_key)


def _fill_bpm(title: str, artist: str):
    """Põe o Bpm sozinho quando há nome da música e o campo está vazio (uma vez por música)."""
    wanted = (title.strip().lower(), artist.strip().lower())
    if not title.strip() or st.session_state.get("bpm_for") == wanted:
        return
    st.session_state.bpm_for = wanted
    found = _bpm_of(title.strip(), artist.strip(), _api_key()) if _api_key() else None
    st.session_state.bpm_found = found
    if found and not st.session_state.get("create_bpm", "").strip():
        st.session_state.create_bpm = found["bpm"]


TAP_TEMPO = """
<div style="font-family:Inter,system-ui,sans-serif;display:flex;flex-wrap:wrap;gap:10px;align-items:center">
  <button id="tap" style="padding:10px 18px;border-radius:12px;border:none;background:linear-gradient(90deg,#0E9F6E,#22B8CF);
          color:white;font-weight:700;font-size:15px;cursor:pointer;box-shadow:0 6px 18px rgba(14,159,110,.25)">🥁 Toque aqui ao ritmo</button>
  <span id="bpm" style="font-size:14px;color:#7A7287">Toque pelo menos 8 vezes, a acompanhar a música.</span>
  <button id="reset" style="padding:6px 10px;border-radius:10px;border:1px solid #DDEBE6;background:white;
          cursor:pointer">Recomeçar</button>
</div>
<script>
  let times = [];
  const show = document.getElementById("bpm");
  document.getElementById("tap").onclick = () => {
    const now = performance.now();
    if (times.length && now - times[times.length - 1] > 2500) times = [];
    times.push(now);
    if (times.length > 16) times.shift();
    if (times.length < 4) { show.textContent = `${times.length} toques…`; return; }
    const bpm = Math.round(60000 * (times.length - 1) / (times[times.length - 1] - times[0]));
    show.innerHTML = `<b style="font-size:20px">${bpm} Bpm</b> (${times.length} toques). Escreva este número no campo Bpm.`;
  };
  document.getElementById("reset").onclick = () => { times = []; show.textContent = "Toque pelo menos 8 vezes, a acompanhar a música."; };
</script>
"""


def run_app():
    st.set_page_config(page_title="Cifra Pronta · Ativa", page_icon="🎸", layout="centered")
    st.html(CSS)
    st.html(HERO)
    event_tab, create_tab, editor_tab, standardize_tab, transpose_tab = st.tabs(
        ["Setlist do evento", "Criar cifra", "Editar cifra", "Padronizar Word", "Transpor"])
    with transpose_tab:
        _transpose_tab()
    with create_tab:
        _create_tab()
    with editor_tab:
        edit_tab(_download)
    with standardize_tab:
        _standardize_tab()
    with event_tab:
        _event_tab()


def _transpose_tab():
    st.caption(
        "Os ficheiros são processados em memória para gerar a cópia convertida. "
        "O documento original nunca é alterado."
    )
    source = st.radio("De onde vem a cifra", [FROM_COMPUTER, FROM_GROUP], horizontal=True, key="transpose_source")
    if source == FROM_GROUP:
        _transpose_from_catalog()
    else:
        _transpose_upload()


def _transpose_upload():
    uploaded = st.file_uploader("Carregar ficheiro", type=["docx", "pdf"])
    mode = st.selectbox("Modo de conversão", list(ConversionMode), format_func=LABELS.get)
    source = st.selectbox("Tom original", TONES, index=TONES.index("Ab")) if mode is not ConversionMode.NASHVILLE_TO_CHORDS else None
    target = st.selectbox("Tom de destino" if mode is ConversionMode.NASHVILLE_TO_CHORDS else "Novo tom", TONES, index=TONES.index("C")) if mode is not ConversionMode.CHORDS_TO_NASHVILLE else None
    if st.button("Processar ficheiro", type="primary", disabled=uploaded is None):
        try:
            request = ConversionRequest(mode, source, target)
            result = process_document(uploaded.getvalue(), Path(uploaded.name).suffix, request)
            suffix = "Nashville" if mode is ConversionMode.CHORDS_TO_NASHVILLE else f"Tom {target}"
            st.session_state.result = result
            st.session_state.name = f"{Path(uploaded.name).stem} - {suffix}{Path(uploaded.name).suffix}"
            st.success("Ficheiro processado com sucesso. Reveja o resultado, sobretudo se for PDF.")
        except (ValueError, ModuleNotFoundError) as exc:
            st.error(str(exc))
    if st.session_state.get("result"):
        _download("Descarregar", st.session_state.result, st.session_state.name, "transpose_result")


def _transpose_from_catalog():
    """Transpõe uma cifra da biblioteca do grupo, sem a ir buscar à pasta."""
    catalog = _group_catalog("transpose")
    if catalog is None:
        return
    entries, files = catalog
    labels = _song_labels(entries, files)
    chosen = st.selectbox("Música (escreva para procurar)", list(labels), index=None, key="transpose_song",
                          placeholder="Escolha a música")
    _refresh_line(len(labels), "transpose")
    if not chosen:
        return
    entry = labels[chosen]
    columns = st.columns(2)
    # A chave leva o nome do ficheiro: ao mudar de música, voltam a pessoa e o tom dessa cifra.
    people = _people(entries) + [OTHER_SINGER]
    who = columns[0].selectbox("Quem canta", people, index=people.index(entry["who"]) if entry["who"] in people else 0,
                               key=f"transpose_who_{entry['word']}")
    if who == OTHER_SINGER:
        who = columns[0].text_input("Nome (com título, ex.: Pra. Ana)", key="transpose_other").strip()
    tones = [t + "m" for t in TONES] if entry["key"].endswith("m") else TONES
    key = columns[1].selectbox("Novo tom", tones, index=tones.index(entry["key"]) if entry["key"] in tones else 0,
                               key=f"transpose_key_{entry['word']}", help=f"A cifra do grupo está em {entry['key']}.")
    kind = st.radio("Descarregar em", list(FORMATS), horizontal=True, key="transpose_format")
    wanted = (entry["word"], who, key, kind)
    if st.button("Transpor cifra", type="primary", key="transpose_make", disabled=not who):
        try:
            made = transpose_sheet(files[entry["word"]], entry["song"], who, key, FORMATS[kind])
            st.session_state.transposed = (wanted, made)
        except ValueError as exc:
            st.session_state.pop("transposed", None)
            st.error(str(exc))
    done, made = st.session_state.get("transposed", (None, []))
    if done != wanted:  # mudou a música, a pessoa ou o tom: os botões antigos já não servem
        return
    st.success(f"{entry['song']} – {who} – Tom {key}: pronta. A cifra do grupo não foi alterada.")
    for filename, data in made:
        _download("Nashville" if filename.endswith(" - Nashville.docx") else "Acordes", data, filename,
                  f"transposed_{filename}")


def _singer_picker(prefix: str, default_key: str = "C") -> list[tuple[str, str]]:
    chosen = st.multiselect("Quem canta", SINGERS + [OTHER_SINGER], key=f"{prefix}_singers")
    singers = []
    for name in chosen:
        columns = st.columns(2)
        if name == OTHER_SINGER:
            name = columns[0].text_input("Nome (com título, ex.: Pra. Ana)", key=f"{prefix}_other").strip()
        else:
            columns[0].markdown(f"**{name}**")
        key = columns[1].selectbox("Tom", TONES, index=TONES.index(default_key) if default_key in TONES else 0,
                                   key=f"{prefix}_key_{name or 'outra'}")
        if name:
            singers.append((name, key))
    return singers


def _versions(item, formats) -> list[tuple[str, bytes, str]]:
    """A mesma cifra em acordes e/ou em números: (texto do botão, Word, nome do ficheiro)."""
    label = f"{item.singer} – Tom {item.key}"
    return [(f"{label} – Nashville", to_numbers(item.data), numbers_filename(item.filename)) if numbers
            else (label, item.data, item.filename) for numbers in formats]


def _show_files(files, formats=(False,)):
    for item in files:
        message = f"{item.singer} – Tom {item.key}: letra {item.report.font_size:g} pt"
        if item.report.fits_one_page:
            st.success(message + ", cabe numa página.")
        else:
            st.warning(message + ". Não cabe numa página sem ficar pequena demais: "
                       "junte blocos repetidos (só o título, ex.: [Refrão] 2x) ou corte linhas.")
        if item.report.column_break_before:
            st.caption(f"A coluna 2 começa em {item.report.column_break_before}.")
        if item.doubts:
            st.info("Convém confirmar: " + "; ".join(item.doubts) + ".")
        for label, data, filename in _versions(item, formats):
            _download(label, data, filename, f"dl_{filename}")
    if len(files) > 1:
        pairs = []
        for _, data, filename in (version for item in files for version in _versions(item, formats)):
            word = use_calibri(data)
            pairs.append((filename, word))
            pdf = _pdf_of(word)
            if pdf:
                pairs.append((filename[:-5] + ".pdf", pdf))
        st.download_button("Descarregar todas, Word e PDF (zip)", zip_for_windows(pairs), "cifras.zip",
                           key=f"zip_{files[0].filename}")


def _use_standard_text(text: str, key: str, time_signature: str = "4/4", artist: str = "", author: str = ""):
    # O texto arrumado já não traz o artista nem o autor do Cifra Club: ficam guardados nos campos.
    st.session_state.create_artist, st.session_state.create_author = artist, author
    blocks, passing = bars_with_notes(organize_blocks(parse_sheet_text(text, key)), time_signature or "4/4")
    st.session_state.sheet_text = song_to_text(blocks)
    st.session_state.passing_notes = passing


def _create_tab():
    st.caption("Cole a letra com os acordes. A app divide em blocos, aplica o padrão do grupo e cria um Word de uma página para cada pessoa que canta.")
    columns = st.columns(3)
    title = columns[0].text_input("Nome da música")
    artist = columns[1].text_input("Artista/Banda (quem interpreta)", key="create_artist")
    author = columns[2].text_input("Autor (quem compôs)", key="create_author", help="Se só houver um nome, ponha-o num dos dois campos: sai como Artista/Banda. "
                                   "Se o texto colado do Cifra Club tiver \"Composição de…\", a app usa esse nome.")
    version = st.text_input("Versão (opcional)", placeholder="ex.: Templo Soul",
                            help="Só quando o grupo toca outra versão além da original. O nome fica "
                                 "\"O Teu Amor Não Falha (Versão Templo Soul)\". Vazio = versão original.")
    columns = st.columns(3)
    original_key = columns[0].selectbox("Tom original", [""] + TONES, placeholder="Escolha o tom") or ""
    _fill_bpm(title, artist.strip() or author)
    bpm = columns[1].text_input("Bpm", key="create_bpm")
    time_signature = columns[2].text_input("Compasso", "4/4")
    found = st.session_state.get("bpm_found")
    if found:
        st.caption(f"Bpm {found['bpm']} encontrado para \"{found['title']}\" ({found['artist']}) no "
                   "[GetSongBPM](https://getsongbpm.com). Confirme no YouTube ou na MultiTracks.")
    elif title.strip():
        st.caption("Não encontrei o Bpm sozinho. Ponha a música a tocar e use o botão abaixo, "
                   f"ou [procure o Bpm na MultiTracks]({search_link(title, artist.strip() or author)}).")
    if not st.session_state.get("create_bpm", "").strip():
        st.iframe(TAP_TEMPO, height=60)
    link = st.text_input("Link da música (YouTube, Spotify…) – obrigatório")
    text = st.text_area("Letra com acordes", height=380, key="sheet_text", help=SHEET_HELP)
    found_key = detect_key(text) or guess_key(text) or original_key
    found_key = found_key if found_key in TONES else (found_key or "").rstrip("m")
    default = TONES.index(found_key) if found_key in TONES else TONES.index("C")
    chords_key = st.selectbox("Em que tom estão os acordes que colou?", TONES, index=default,
                              help="A app adivinha pelos acordes. Confirme: se estiver errado, a cifra sai noutro tom.")
    if text.strip() and found_key in TONES:
        st.caption(f"Pelos acordes, a app acha que está em {found_key}.")
    if not artist.strip() and not author.strip():
        artist = head_artist(text, title)
    artist, author = artist.strip(), author.strip() or composer(text)
    if artist or author:
        st.caption(f"No cabeçalho vai ficar: Artista/Banda: {artist_line(artist, author)}")
    elif text.strip():
        st.warning("Falta o artista: escreva-o em Artista/Banda, senão essa linha do cabeçalho fica sem nome.")
    head = song_head(text)
    if head:
        st.caption("Tirei do topo o título e o autor (não são um bloco): " + " · ".join(head))
    if text.strip():
        st.button("Arrumar o texto no padrão (para rever antes de criar)", on_click=_use_standard_text, args=(text, chords_key, time_signature, artist, author))
        if st.session_state.get("passing_notes"):
            st.info("Notas de passagem: pus " + ", ".join(st.session_state.passing_notes) + " no mesmo compasso do "
                    "acorde anterior, na 2.ª metade (ex.: | A / E/G# / |). Se entrar noutro tempo, mude as / na caixa: "
                    "no 2.º tempo | A E/G# // |, no 4.º tempo | A // E/G# |.")
    singers = _singer_picker("create", chords_key)
    if st.button("Criar cifras", type="primary"):
        try:
            meta = SongMeta(version_title(title, version), artist, original_key, bpm.strip(), time_signature.strip(), link.strip(),
                            author=author)
            st.session_state.created = create_sheets(meta, text, chords_key, singers)
        except ValueError as exc:
            st.error(str(exc))
    if st.session_state.get("created"):
        kind = st.radio("Descarregar em", list(FORMATS), horizontal=True, key="create_format")
        _show_files(st.session_state.created, FORMATS[kind])


def _standardize_tab():
    st.caption("Carregue uma cifra antiga em Word. A app lê o cabeçalho e os blocos e refaz o Word no padrão, numa página.")
    uploaded = st.file_uploader("Cifra em Word", type=["docx"], key="standardize_upload")
    if uploaded is None:
        return
    link = st.text_input("Link da música (se o Word ainda não tiver)", key="standardize_link")
    try:
        songs = read_docx_songs(uploaded.getvalue())
    except Exception as exc:  # documento que o python-docx não consegue abrir
        st.error(f"Não consegui ler este Word: {exc}")
        return
    if not songs:
        st.error("Não encontrei nenhuma cifra neste Word.")
        return
    meta, _, chords_key = songs[0]
    for song_meta, _, song_key in songs:
        st.info(f"Encontrei: {song_meta.title or 'sem título'} · {song_meta.artist or 'sem artista'} · "
                f"{song_meta.singer or 'sem nome de quem canta'} – Tom {song_key or '?'}")
    if len(songs) > 1:
        st.caption(f"Este Word tem {len(songs)} músicas: a app faz um Word para cada uma.")
    example = learn_column_break(uploaded.getvalue())
    if example:
        st.caption(f"Neste Word mudaste de coluna antes de [{example.after}], com a coluna 1 a "
                   f"{example.fill:.0%}. Se quiseres que a app aprenda com esta cifra, manda-a ao Claude.")
    st.caption("Deixe 'Quem canta' vazio para manter a mesma pessoa e o mesmo tom.")
    singers = _singer_picker("standardize", chords_key or "C")
    if st.button("Padronizar", type="primary"):
        try:
            st.session_state.standardized = standardize_docx(uploaded.getvalue(), singers or None, link)
            if not (link.strip() or meta.link):
                st.warning("Este Word não tem link da música. Cole-o acima e volte a padronizar.")
        except ValueError as exc:
            st.error(str(exc))
    if st.session_state.get("standardized"):
        _show_files(st.session_state.standardized)


# 5 minutos: as cifras novas aparecem sozinhas pouco depois de o robô do GitHub as publicar.
@st.cache_data(show_spinner=False, ttl=300)
def _package() -> bytes:
    return download_package()


@st.cache_data(show_spinner=False, ttl=300, max_entries=3)
def _catalog(password: str):
    return open_package(_package(), password)


def _group_word() -> str:
    try:
        saved = st.secrets.get("CHAVE_CIFRAS", "")
    except Exception:  # sem ficheiro de segredos
        saved = ""
    return saved or st.session_state.get("group_word", "")


def _group_catalog(prefix: str):
    """(catálogo, ficheiros) das cifras do grupo, ou None enquanto não houver a palavra certa.

    A palavra escreve-se uma vez por visita: serve para todos os separadores."""
    saved = _group_word()
    word = saved or st.text_input("Palavra do grupo", type="password", help="Pergunte-a ao Gui.",
                                  key=f"{prefix}_group_word")
    if not word:
        st.info("Escreva a palavra do grupo para ver as cifras.")
        return None
    try:
        with st.spinner("A ir buscar as cifras do grupo…"):
            catalog = _catalog(word)
    except WrongPassword as exc:
        st.session_state.pop("group_word", None)
        st.error(str(exc))
        return None
    except OSError:
        st.warning("As cifras do grupo ainda não estão disponíveis. Use \"Ficheiros do meu computador\" "
                   "ou tente mais tarde.")
        return None
    if not saved:
        st.session_state.group_word = word
        st.rerun()  # os outros separadores também ficam abertos
    return catalog


def _song_labels(entries, files) -> dict[str, dict]:
    return {f"{e['song']} — {e['who']} (Tom {e['key']})": e for e in entries if e["word"] in files}


def _people(entries) -> list[str]:
    return sorted({e["who"] for e in entries if e["who"]} | set(SINGERS))


def _refresh_line(total: int, prefix: str):
    columns = st.columns([3, 1])
    columns[0].caption(f"{total} cifras no catálogo do grupo. A lista atualiza-se sozinha "
                       "(as cifras novas da pasta aparecem em menos de meia hora).")
    if columns[1].button("🔄 Atualizar lista", key=f"{prefix}_refresh_catalog"):
        _package.clear()
        _catalog.clear()
        st.rerun()


def _event_header():
    columns = st.columns(3)
    date = columns[0].date_input("Data do evento", next_sunday(), format="DD/MM/YYYY",
                                 help="Vem sempre o próximo domingo. Pode escolher outro dia.")
    choice = columns[1].selectbox("Evento", EVENT_NAMES, help="O nome vai para o ficheiro, com _ no lugar dos espaços.")
    name = columns[1].text_input("Nome do evento", key="event_other_name") if choice == OTHER_EVENT else choice
    kind = columns[2].radio("Formato", list(FORMATS), horizontal=False)
    return date, name, kind


def _make_event(files, date, name, kind):
    try:
        st.session_state.event_files = [build_event(files, date, name, numbers) for numbers in FORMATS[kind]]
    except ValueError as exc:
        st.error(str(exc))


def _event_tab():
    st.caption("Monte a setlist de um evento: escolha as músicas, a ordem, quem canta e o tom. "
               "Sai um só Word (e PDF) para enviar à equipa, com cada cifra numa página.")
    source = st.radio("De onde vêm as cifras", [FROM_GROUP, FROM_COMPUTER], horizontal=True,
                      key="event_source")
    if source == FROM_GROUP:
        _event_from_catalog()
    else:
        _event_from_uploads()
    for filename, data in st.session_state.get("event_files", []):
        _download(f"Descarregar {Path(filename).stem}", data, filename, f"event_{filename}")


def _event_from_catalog():
    catalog = _group_catalog("event")
    if catalog is None:
        return
    entries, files = catalog
    labels = _song_labels(entries, files)
    chosen = st.multiselect("Músicas (escreva para procurar; a ordem é a da escolha)", list(labels),
                            key="event_songs", placeholder="Escolha as músicas")
    _refresh_line(len(labels), "event")
    date, name, kind = _event_header()
    if not chosen:
        return
    people = _people(entries)
    rows = [{"Ordem": n, "Música": labels[c]["song"], "Cifra de": f"{labels[c]['who']} – Tom {labels[c]['key']}",
             "Quem canta": labels[c]["who"], "Tom": labels[c]["key"]} for n, c in enumerate(chosen, start=1)]
    st.caption("Mude a Ordem, quem canta ou o Tom. Se mudar o tom, o site transpõe a cifra sozinho.")
    edited = st.data_editor(rows, hide_index=True, disabled=["Música", "Cifra de"], key="event_catalog_order",
                            column_config={"Ordem": st.column_config.NumberColumn(min_value=1, step=1),
                                           "Quem canta": st.column_config.SelectboxColumn(options=people),
                                           "Tom": st.column_config.SelectboxColumn(options=TONES + [t + "m" for t in TONES])})
    order = sorted(range(len(chosen)), key=lambda i: (edited[i]["Ordem"] or 0, i))
    st.write("Ordem final: " + " · ".join(f"{n}. {edited[i]['Música']} ({edited[i]['Quem canta']} – Tom {edited[i]['Tom']})"
                                          for n, i in enumerate(order, start=1)))
    _live_buttons(date, name, [{"word": labels[chosen[i]]["word"], "song": edited[i]["Música"],
                                "who": edited[i]["Quem canta"] or labels[chosen[i]]["who"],
                                "key": edited[i]["Tom"] or labels[chosen[i]]["key"]} for i in order])
    if st.button("Criar o ficheiro do evento", type="primary", key="event_catalog_make"):
        sheets = []
        for i in order:
            entry, row = labels[chosen[i]], edited[i]
            data = files[entry["word"]]
            if row["Tom"] != entry["key"] or row["Quem canta"] != entry["who"]:
                data = retune(data, row["Quem canta"] or entry["who"], row["Tom"] or entry["key"])
            sheets.append(data)
        _make_event(sheets, date, name, kind)


def _live_token() -> str:
    try:
        return st.secrets.get("LIVE_TOKEN", "") or os.environ.get("LIVE_TOKEN", "")
    except Exception:  # sem ficheiro de segredos
        return os.environ.get("LIVE_TOKEN", "")


def _live_buttons(date, name, items):
    """Guardar a setlist na página Live. Só aparece quando a chave LIVE_TOKEN está nos segredos do site."""
    if not _live_token():
        return
    columns = st.columns(2)
    save = columns[0].button("Guardar no Live", key="event_live_save",
                             help="A equipa vê esta setlist no Live, nesta data. Guardar outra vez substitui a anterior.")
    remove = columns[1].button("Tirar do Live", key="event_live_remove",
                               help="Tira do Live a setlist deste evento, nesta data.")
    if not (save or remove):
        return
    try:
        with st.spinner("A enviar para o Live…"):
            send_setlist(setlist(date.isoformat(), name, items if save else []), _group_word(), _live_token())
    except ValueError as exc:
        st.error(str(exc))
    except OSError:
        st.error("Não consegui falar com o Live. Tente outra vez daqui a pouco; se continuar, avise o Gui.")
    else:
        done = "enviada. Aparece" if save else "retirada. Desaparece"
        st.success(f"Setlist {done} no [Live]({SITE_URL}) daqui a 1 ou 2 minutos.")


def _event_from_uploads():
    uploads = st.file_uploader("Cifras em Word (pode largar várias de uma vez)", type=["docx"],
                               accept_multiple_files=True, key="event_upload")
    date, name, kind = _event_header()
    if not uploads:
        return
    rows = []
    for index, upload in enumerate(uploads, start=1):
        try:
            songs = read_docx_songs(upload.getvalue())
            meta, _, key = songs[0]
            rows.append({"Ordem": index, "Música": meta.title or upload.name, "Ministro": meta.singer, "Tom": key})
        except Exception:
            rows.append({"Ordem": index, "Música": upload.name, "Ministro": "", "Tom": ""})
    st.caption("Mude os números da coluna Ordem para trocar a ordem das músicas.")
    edited = st.data_editor(rows, hide_index=True, disabled=["Música", "Ministro", "Tom"], key="event_order",
                            column_config={"Ordem": st.column_config.NumberColumn(min_value=1, step=1)})
    order = sorted(range(len(uploads)), key=lambda i: (edited[i]["Ordem"] or 0, i))
    st.write("Ordem final: " + " · ".join(f"{n}. {edited[i]['Música']}" for n, i in enumerate(order, start=1)))
    if st.button("Criar o ficheiro do evento", type="primary"):
        _make_event([uploads[i].getvalue() for i in order], date, name, kind)
