"""Converte um Word (.docx) em PDF com o LibreOffice, se estiver instalado (no site vem do packages.txt)."""
import shutil
import subprocess
import tempfile
from pathlib import Path


def soffice_path() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def docx_to_pdf(data: bytes, timeout: int = 120) -> bytes | None:
    """O PDF do Word, ou None se não houver LibreOffice ou a conversão falhar."""
    soffice = soffice_path()
    if not soffice:
        return None
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        source = folder / "cifra.docx"
        source.write_bytes(data)
        command = [soffice, f"-env:UserInstallation=file://{folder / 'perfil'}", "--headless",
                   "--convert-to", "pdf", "--outdir", str(folder), str(source)]
        try:
            subprocess.run(command, capture_output=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return None
        result = folder / "cifra.pdf"
        return result.read_bytes() if result.exists() else None
