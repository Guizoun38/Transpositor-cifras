"""Lê `rclone lsjson` de um ficheiro e escreve o tamanho e a hora em que foi gravado (vazio se não existir)."""
import json
import sys

try:
    items = json.load(sys.stdin)
except ValueError:
    items = []
for item in items:
    print(item.get("Size"), item.get("ModTime"))
