"""As indicações a roxo dentro do Word: reconhecê-las, lê-las e escrevê-las."""
import re

from docx.shared import Pt, RGBColor

from domain.bars import is_eighth_count
from domain.music import CHORD_SUFFIX, is_chord_line

PURPLE = RGBColor(0x77, 0x20, 0x6D)
NOTE_SIZE = 9
_DEGREE_RE = re.compile(rf"[b#]?[1-7]{CHORD_SUFFIX}(?:/[b#]?[1-7])?")


def _is_purple(run, paragraph) -> bool:
    return (run.font.color is not None and run.font.color.rgb == PURPLE) or run.style.name == "Indicacoes Char" \
        or paragraph.style.name == "Indicacoes"


def is_note(text: str) -> bool:
    """Roxo com palavras. Um acorde, um nome de bloco ou a contagem a roxo não são indicações."""
    text = text.strip()
    words = re.findall(r"[^\s|/()]+", text)
    return bool(re.search(r"[^\W\d_]", text)) and not text.startswith("[") and "\n" not in text and not re.search(r"[{}]", text) \
        and not is_eighth_count(text) and not is_chord_line(text) and not all(_DEGREE_RE.fullmatch(word) for word in words)


def run_groups(paragraph) -> list[tuple[bool, list]]:
    """Os pedaços do parágrafo em grupos seguidos: (é uma indicação?, pedaços)."""
    groups: list[list] = []
    for run in paragraph.runs:
        purple = _is_purple(run, paragraph)
        text = "".join(r.text for r in groups[-1][1]) if groups else ""
        # "(aguenta a nota F# antes de entrar)" com o F# noutra cor é uma indicação só
        inside = bool(groups) and groups[-1][0] and text.lstrip().startswith("(") and text.count("(") > text.count(")") \
            and "\n" not in run.text and "\t" not in run.text
        if groups and (groups[-1][0] == purple or inside):
            groups[-1][1].append(run)
        else:
            groups.append([purple, [run]])
    result: list[tuple[bool, list]] = []
    for purple, runs in groups:
        note = purple and is_note("".join(run.text for run in runs))
        if result and not note and not result[-1][0]:
            result[-1][1].extend(runs)
        else:
            result.append((note, list(runs)))
    return result


def annotated_text(paragraph) -> str:
    """O texto do parágrafo com as indicações entre chavetas: "Eb {break}"."""
    groups = run_groups(paragraph)
    if not any(note for note, _ in groups) or "".join(run.text for run in paragraph.runs) != paragraph.text:
        return paragraph.text
    out = ""
    spaced = not re.search(r"[\t|]", paragraph.text)
    for index, (note, runs) in enumerate(groups):
        text = "".join(run.text for run in runs)
        if not note:
            out += text
            continue
        words = text.strip()
        if words.startswith("(") and words.endswith(")"):
            words = words[1:-1]
        if out and not out[-1].isspace():
            out += " "
        out += "{" + words.strip() + "}"
        following = "".join(run.text for _, rest in groups[index + 1:] for run in rest).split("\n")[0]
        if spaced and following.strip(" )\u00a0"):  # os acordes a seguir não andam para trás
            out += " " * len(text)
    return re.sub(r"\(\s*(\{[^{}]*\})\s*\)", r"\1", out)


def add_note(paragraph, text: str, size: float = 10):
    run = paragraph.add_run(text)
    run.font.size, run.font.color.rgb = Pt(min(NOTE_SIZE, size)), PURPLE
    run.font.bold = run.font.italic = True
    return run

