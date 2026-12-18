"""Lê `rclone config dump` (JSON) e escreve o nome da ligação ao OneDrive, por exemplo "onedrive:".

Se não houver nenhuma pronta, explica o que falta (só nomes e campos, nunca o token).
"""
import json
import sys


def escolher(config: dict) -> tuple[str, list[str]]:
    avisos = []
    for nome, campos in config.items():
        tipo = campos.get("type", "")
        if tipo != "onedrive":
            avisos.append(f"Ligação '{nome}' é do tipo '{tipo or 'sem tipo'}', não 'onedrive'.")
            continue
        falta = [c for c in ("token", "drive_id", "drive_type") if not campos.get(c)]
        if falta:
            avisos.append(f"Ligação '{nome}' não tem: {', '.join(falta)}. O 'rclone config' não chegou ao fim.")
            continue
        return f"{nome}:", avisos
    if not config:
        avisos.append("Não há nenhuma ligação. O segredo tem de começar por uma linha como [onedrive].")
    return "", avisos


def main() -> None:
    try:
        config = json.load(sys.stdin)
    except ValueError:
        config = {}
    nome, avisos = escolher(config)
    for aviso in avisos:
        print(aviso, file=sys.stderr)
    print(nome)


if __name__ == "__main__":
    main()
