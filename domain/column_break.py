"""Escolhe a melhor altura para passar para a 2.ª coluna.

Não é só "quando já não cabe". Nas cifras do Gui a coluna 1 costuma acabar entre
60% e 75% da altura, quando a música entra numa segunda parte: depois do refrão,
antes de um interlúdio, instrumental, solo ou ponte. Não é regra fixa, por isso a
app dá pontos a cada sítio possível e escolhe o melhor. Os pontos vêm dos exemplos
guardados em assets/mudancas_de_coluna.json, que vão crescendo com as cifras novas
do Gui (é aqui que a app "aprende").
"""
import json
from dataclasses import dataclass
from pathlib import Path

EXAMPLES_FILE = Path(__file__).resolve().parent.parent / "assets" / "mudancas_de_coluna.json"
# Blocos que costumam abrir a segunda parte da música.
SECOND_PART = {"Interlúdio", "Instrumental", "Solo", "Ponte", "Vamp", "Turnaround", "Pós-Refrão"}
MIN_FILL = 0.45  # abaixo disto a coluna 1 fica vazia demais


@dataclass(frozen=True)
class BreakExample:
    song: str
    before: str  # bloco que acaba a coluna 1
    after: str   # bloco que abre a coluna 2
    fill: float  # quanto da coluna 1 estava ocupado (0 a 1)


@dataclass(frozen=True)
class BreakModel:
    mean_fill: float
    spread: float
    after_counts: dict
    before_counts: dict
    total: int

    @classmethod
    def from_examples(cls, examples: list[BreakExample]) -> "BreakModel":
        if not examples:
            return cls(0.68, 0.1, {}, {}, 0)
        fills = [example.fill for example in examples]
        mean = sum(fills) / len(fills)
        spread = max(0.08, (sum((fill - mean) ** 2 for fill in fills) / len(fills)) ** 0.5)
        after, before = {}, {}
        for example in examples:
            after[example.after] = after.get(example.after, 0) + 1
            before[example.before] = before.get(example.before, 0) + 1
        return cls(mean, spread, after, before, len(examples))

    def share(self, counts: dict, name: str) -> float:
        return (counts.get(name, 0) + 0.5) / (self.total + 1)


def load_examples(path: Path = EXAMPLES_FILE) -> list[BreakExample]:
    if not path.exists():
        return []
    return [BreakExample(**item) for item in json.loads(path.read_text(encoding="utf-8"))]


def _base(name: str) -> str:
    return name.rstrip("0123456789 ").strip()


def score_break(names: list[str], index: int, fill: float, model: BreakModel) -> float:
    """Pontos de mudar de coluna antes do bloco `index`, com a coluna 1 `fill` cheia."""
    after, before = _base(names[index]), _base(names[index - 1])
    score = -((fill - model.mean_fill) / model.spread) ** 2 / 2
    score += 2 * model.share(model.after_counts, after) + model.share(model.before_counts, before)
    if after in SECOND_PART:
        score += 1.0
    if before == "Refrão":
        score += 0.5
    return score


def choose_column_break(names: list[str], heights: list[float], capacity: float,
                        model: BreakModel | None = None) -> int | None:
    """Índice do bloco que deve abrir a coluna 2, ou None se tudo cabe na coluna 1."""
    if sum(heights) <= capacity or len(heights) < 2:
        return None
    model = model or BreakModel.from_examples(load_examples())
    best, best_score = None, None
    used = 0.0
    for index in range(1, len(heights)):
        used += heights[index - 1]
        fill = used / capacity
        if fill > 1:
            break
        if fill < MIN_FILL or sum(heights[index:]) > capacity:
            continue
        score = score_break(names, index, fill, model)
        if best_score is None or score > best_score:
            best, best_score = index, score
    return best


def example_from_blocks(song: str, names: list[str], heights: list[float], capacity: float,
                        break_index: int) -> BreakExample:
    fill = sum(heights[:break_index]) / capacity
    return BreakExample(song, _base(names[break_index - 1]), _base(names[break_index]), round(fill, 2))
