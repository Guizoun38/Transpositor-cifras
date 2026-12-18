"""Diz se o Excel precisa de ser refeito: há cifras novas, mudadas ou apagadas desde a última vez.

Lê duas listagens do `rclone lsjson` (a pasta das cifras e o Excel) e escreve "sim" ou "nao".
"""
import json
import sys

cifras = [item for item in json.load(open(sys.argv[1], encoding="utf-8"))
          if item["Name"].lower().endswith((".docx", ".pdf")) and not item["Name"].startswith(("~$", "_"))]
try:
    excel = json.load(open(sys.argv[2], encoding="utf-8"))
except (OSError, ValueError):
    excel = []
if not excel:
    print("sim")
    sys.exit()
excel_time = excel[0]["ModTime"]
changed = any(item["ModTime"] > excel_time for item in cifras)
print("sim" if changed else "nao")
