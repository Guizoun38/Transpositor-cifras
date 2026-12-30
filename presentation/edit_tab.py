"""Separador "Editar cifra": abre um Word já feito como página, edita-se ali mesmo e descarrega-se."""
import hashlib
import re
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from infrastructure.docx_editor import DocxEditError, open_for_editing, save_edited
from infrastructure.eighth_count import refresh_counts
from infrastructure.docx_fonts import use_calibri

EDITOR_HEIGHT = 900
_editor = components.declare_component("editor_cifra", path=str(Path(__file__).parent / "editor_cifra"))


@st.cache_data(show_spinner=False, max_entries=20)
def _open(data: bytes) -> tuple[bytes, dict]:
    data = use_calibri(data)
    return data, open_for_editing(data)


def _filename(name: str) -> str:
    name = re.sub(r"\.docx$", "", name.strip(), flags=re.I)
    return (re.sub(r'[\\/:*?"<>|]+', "", name).strip() or "cifra") + ".docx"


def edit_tab(download):
    """download(label, data, filename, key): os botões de Word e PDF usados no resto do site."""
    st.caption("Carregue uma cifra em Word. Ela aparece como a página que é: clique no texto e mude o que quiser "
               "(letra, acordes, cabeçalho). No fim, descarregue em Word e PDF. O ficheiro original não é alterado.")
    uploaded = st.file_uploader("Cifra em Word", type=["docx"], key="edit_upload",
                                help="Tem de ser o Word (.docx): o PDF não guarda os estilos nem o sítio certo dos acordes.")
    if uploaded is None:
        return
    original = uploaded.getvalue()
    try:
        data, document = _open(original)
    except DocxEditError as exc:
        st.error(str(exc))
        return
    document_id = hashlib.sha256(original).hexdigest()[:16]
    name = _filename(st.text_input("Nome do ficheiro", Path(uploaded.name).stem, key=f"edit_name_{document_id}",
                                   help="Se mudou o tom, a música ou quem canta, mude também aqui."))
    ready = st.container()
    with st.expander("Como se usa"):
        st.markdown(
            "- **Escrever:** clique e escreva, como no Word. Enter faz uma linha nova.\n"
            "- **Bloco novo:** escreva o nome numa linha e carregue em **[Bloco]**. Nas linhas a seguir use **Acordes** ou **Letra**.\n"
            "- **Mover um acorde:** clique no acorde e use **◀ ▶** (ou Alt + seta). Os outros não saem do sítio.\n"
            "- **Contagem em colcheias:** escreva o compasso com 8 posições em 4/4, ex.: | C // F // G / |, ou com 6 em 3/4 e 6/8. Os números por cima "
            "são postos e alinhados sozinhos quando prepara o Word.\n"
            "- **Coluna nova aqui:** a linha onde está o cursor passa para a coluna seguinte. Carregue outra vez para desfazer.\n"
            "- **Copiar um bloco:** selecione-o, Ctrl+C e Ctrl+V. Fica com a mesma formatação.\n"
            "- Em baixo, a página diz se a cifra ainda **cabe numa página**.")
    value = _editor(doc=document, doc_id=document_id, height=EDITOR_HEIGHT, key=f"edit_{document_id}", default=None)
    if not value or value.get("event") != "save":
        if value:
            ready.info("Fez mais alterações. Carregue outra vez em \"Preparar Word e PDF\", no fundo da página.")
        return
    saved = st.session_state.get("edit_saved")
    if not saved or saved[0] != (document_id, value["n"]):
        try:
            saved = ((document_id, value["n"]), refresh_counts(save_edited(data, value["parts"])))
        except DocxEditError as exc:
            ready.error(str(exc))
            return
        st.session_state.edit_saved = saved
    with ready:
        st.success("Pronto. Já pode descarregar.")
        download("Descarregar", saved[1], name, "edit_result")
