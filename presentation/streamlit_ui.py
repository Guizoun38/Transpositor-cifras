import io
import zipfile
from pathlib import Path

import streamlit as st

from application.models import ConversionRequest
from application.sheet_creation import (create_sheets, detect_key, learn_column_break, read_docx_songs,
                                        standardize_docx)
from application.use_cases import process_document
from domain.models import ConversionMode
from domain.music import TONES
from domain.sheet import SINGERS, SongMeta, guess_key, organize_blocks, parse_sheet_text, song_head, song_to_text

LABELS = {ConversionMode.CHORDS_TO_CHORDS: "Acordes para acordes",
          ConversionMode.CHORDS_TO_NASHVILLE: "Acordes para Nashville",
          ConversionMode.NASHVILLE_TO_CHORDS: "Nashville para acordes"}
OTHER_SINGER = "Outra pessoa…"
SHEET_HELP = (
    "Pode colar o texto copiado do Cifra Club: as linhas de tablatura e de créditos saem sozinhas. "
    "Se não houver nomes de blocos, a app separa pelas linhas em branco e adivinha os nomes "
    "(Intro, Verso, Pré-Refrão, Refrão, Ponte, Interlúdio...), e avisa para confirmar. "
    "Escreva cada bloco com o nome entre parênteses retos, por exemplo [Verso], [Refrão] 2x. "
    "Ponha os acordes na linha de cima da letra. Um bloco igual a um anterior fica só com o título; "
    "se a letra ou os acordes mudarem, a app numera sozinha (Verso 1, Verso 2...). "
    "Escreva ? a seguir a um acorde de que não tem a certeza (ex.: Am7?): a app avisa no ecrã."
)


def run_app():
    st.set_page_config(page_title="Cifra Pronta", page_icon="🎸")
    st.title("🎸 Cifra Pronta")
    st.caption("Cria, arruma em blocos e transpõe as cifras do grupo, no padrão e numa só página.")
    transpose_tab, create_tab, standardize_tab = st.tabs(["Transpor", "Criar cifra", "Padronizar Word"])
    with transpose_tab:
        _transpose_tab()
    with create_tab:
        _create_tab()
    with standardize_tab:
        _standardize_tab()


def _transpose_tab():
    st.caption(
        "Os ficheiros são processados em memória para gerar a cópia convertida. "
        "O documento original nunca é alterado."
    )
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
        st.download_button("Descarregar ficheiro", st.session_state.result, st.session_state.name)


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


def _show_files(files):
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
        st.download_button(f"Descarregar {item.filename}", item.data, item.filename, key=f"dl_{item.filename}")
    if len(files) > 1:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for item in files:
                archive.writestr(item.filename, item.data)
        st.download_button("Descarregar todas (zip)", buffer.getvalue(), "cifras.zip", key=f"zip_{files[0].filename}")


def _use_standard_text(text: str, key: str):
    st.session_state.sheet_text = song_to_text(organize_blocks(parse_sheet_text(text, key)))


def _create_tab():
    st.caption("Cole a letra com os acordes. A app divide em blocos, aplica o padrão do grupo e cria um Word de uma página para cada pessoa que canta.")
    columns = st.columns(2)
    title = columns[0].text_input("Nome da música")
    artist = columns[1].text_input("Artista/Banda")
    columns = st.columns(3)
    original_key = columns[0].selectbox("Tom original", [""] + TONES)
    bpm = columns[1].text_input("Bpm")
    time_signature = columns[2].text_input("Compasso", "4/4")
    link = st.text_input("Link da música (YouTube, Spotify…) – obrigatório")
    text = st.text_area("Letra com acordes", height=380, key="sheet_text", help=SHEET_HELP)
    found_key = detect_key(text) or guess_key(text) or original_key
    found_key = found_key if found_key in TONES else (found_key or "").rstrip("m")
    default = TONES.index(found_key) if found_key in TONES else TONES.index("C")
    chords_key = st.selectbox("Em que tom estão os acordes que colou?", TONES, index=default,
                              help="A app adivinha pelos acordes. Confirme: se estiver errado, a cifra sai noutro tom.")
    if text.strip() and found_key in TONES:
        st.caption(f"Pelos acordes, a app acha que está em {found_key}.")
    head = song_head(text)
    if head:
        st.caption("Tirei do topo o título e o autor (não são um bloco): " + " · ".join(head))
    if text.strip():
        st.button("Arrumar o texto no padrão (para rever antes de criar)", on_click=_use_standard_text, args=(text, chords_key))
    singers = _singer_picker("create", chords_key)
    if st.button("Criar cifras", type="primary"):
        try:
            meta = SongMeta(title.strip(), artist.strip(), original_key, bpm.strip(), time_signature.strip(), link.strip())
            st.session_state.created = create_sheets(meta, text, chords_key, singers)
        except ValueError as exc:
            st.error(str(exc))
    if st.session_state.get("created"):
        _show_files(st.session_state.created)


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
