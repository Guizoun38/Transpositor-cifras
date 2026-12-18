"""Zip com nomes acentuados que o Windows mostra bem.

O Explorador do Windows ignora a marca UTF-8 dos zips e lê os nomes na página de código do
sistema (cp850 em português). Por isso "Estações" aparecia como "Estaá§áµes". Os nomes vão
em cp850 quando é possível; um nome com letras que o cp850 não tem fica em UTF-8.
"""
import io
import zipfile


class _WindowsName(zipfile.ZipInfo):
    def _encodeFilenameFlags(self):
        try:
            return self.filename.encode("cp850"), self.flag_bits & ~0x800
        except UnicodeEncodeError:
            return super()._encodeFilenameFlags()


def zip_for_windows(files: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files:
            info = _WindowsName(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return buffer.getvalue()
