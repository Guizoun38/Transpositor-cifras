"""Abre um Word para o editor de página do site e grava-o outra vez.

O Word vai para o navegador como uma lista simples de parágrafos e pedaços de texto (com o aspeto já
resolvido a partir dos estilos). Cada parágrafo e cada pedaço leva o número do original (pid, rid). Ao
gravar, parte-se sempre do Word original: o que não foi mexido fica tal e qual, e o que mudou é refeito com
a formatação do original a que pertence. Assim não se perdem estilos, ligações, cabeçalhos nem margens.
"""
import copy
import io
import re

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from domain.music import is_chord_line, is_nashville_line

COLUMN, PAGE, OBJECT = "\x0e", "\x0c", "\ufffc"
BREAKS = {COLUMN: "column", PAGE: "page"}
_XML_FORBIDDEN = re.compile("[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")
_OFF = ("0", "false", "off", "none")


class DocxEditError(ValueError):
    """O Word não se consegue abrir ou o que veio do editor não corresponde a este Word."""


# ---------- aspeto (estilos do Word -> valores simples) ----------

def _value(parent, tag, attribute="w:val"):
    element = parent.find(qn(tag)) if parent is not None else None
    return element.get(qn(attribute)) if element is not None else None


def _toggle(properties, tag):
    element = properties.find(qn(tag))
    return None if element is None else (element.get(qn("w:val")) or "1") not in _OFF


def _run_look(properties) -> dict:
    if properties is None:
        return {}
    look = {"b": _toggle(properties, "w:b"), "i": _toggle(properties, "w:i"), "s": _toggle(properties, "w:strike"),
            "u": _toggle(properties, "w:u"), "font": _value(properties, "w:rFonts", "w:ascii"),
            "c": _value(properties, "w:color"), "hl": _value(properties, "w:highlight")}
    size = _value(properties, "w:sz")
    if size:
        look["sz"] = float(size) / 2
    return {name: value for name, value in look.items() if value is not None}


def _paragraph_look(properties) -> dict:
    if properties is None:
        return {}
    look = {}
    for name, tag, attribute in (("before", "w:spacing", "w:before"), ("after", "w:spacing", "w:after"),
                                 ("line", "w:spacing", "w:line"), ("left", "w:ind", "w:left"),
                                 ("right", "w:ind", "w:right"), ("first", "w:ind", "w:firstLine")):
        value = _value(properties, tag, attribute)
        if value is not None:
            look[name] = float(value) / 20
    hanging = _value(properties, "w:ind", "w:hanging")
    if hanging is not None:
        look["first"] = -float(hanging) / 20
    if "line" in look:
        look["rule"] = _value(properties, "w:spacing", "w:lineRule") or "auto"
    for name, tag in (("keep", "w:keepNext"), ("ctx", "w:contextualSpacing"), ("pb", "w:pageBreakBefore")):
        value = _toggle(properties, tag)
        if value is not None:
            look[name] = value
    align = _value(properties, "w:jc")
    if align:
        look["jc"] = {"both": "justify", "end": "right", "start": "left"}.get(align, align)
    tabs = properties.find(qn("w:tabs"))
    if tabs is not None:
        look["tabs"] = sorted(float(tab.get(qn("w:pos"))) / 20 for tab in tabs
                              if tab.get(qn("w:val")) not in ("clear", "bar"))
    return look


class _Styles:
    def __init__(self, document):
        root = document.styles.element
        self.by_id = {style.get(qn("w:styleId")): style for style in root.findall(qn("w:style"))}
        self.default = next((key for key, style in self.by_id.items() if style.get(qn("w:type")) == "paragraph"
                             and style.get(qn("w:default")) in ("1", "true")), None)
        defaults = root.find(qn("w:docDefaults"))
        run = defaults.find(f"{qn('w:rPrDefault')}/{qn('w:rPr')}") if defaults is not None else None
        paragraph = defaults.find(f"{qn('w:pPrDefault')}/{qn('w:pPr')}") if defaults is not None else None
        self.run = {"sz": 10.0, **_run_look(run)}
        self.paragraph = _paragraph_look(paragraph)

    def chain(self, style_id):
        found = []
        while style_id in self.by_id and self.by_id[style_id] not in found:
            found.append(self.by_id[style_id])
            style_id = _value(found[-1], "w:basedOn")
        return reversed(found)

    def paragraph_look(self, properties):
        style_id = _value(properties, "w:pStyle") or self.default
        look, run = dict(self.paragraph), dict(self.run)
        for style in self.chain(style_id):
            look.update(_paragraph_look(style.find(qn("w:pPr"))))
            run.update(_run_look(style.find(qn("w:rPr"))))
        look.update(_paragraph_look(properties))
        look["style"] = style_id
        return look, run

    def run_look(self, base, properties):
        look = dict(base)
        for style in self.chain(_value(properties, "w:rStyle")):
            look.update(_run_look(style.find(qn("w:rPr"))))
        look.update(_run_look(properties))
        return look


# ---------- leitura ----------

def _runs(element, link=None):
    """Os pedaços de texto (w:r) de um parágrafo, com a ligação (w:hyperlink) a que pertencem."""
    for child in element:
        if child.tag == qn("w:r"):
            yield child, link
        elif child.tag == qn("w:hyperlink"):
            yield from _runs(child, child)
        elif child.tag in (qn("w:ins"), qn("w:smartTag"), qn("w:sdt"), qn("w:sdtContent"), qn("w:fldSimple")):
            yield from _runs(child, link)


def _run_text(run) -> tuple[str, bool]:
    """O texto de um pedaço, e se é um objeto (imagem, campo...) que o editor não pode alterar."""
    text = ""
    for child in run:
        if child.tag == qn("w:t"):
            text += child.text or ""
        elif child.tag == qn("w:tab"):
            text += "\t"
        elif child.tag == qn("w:cr"):
            text += "\n"
        elif child.tag == qn("w:br"):
            text += {"column": COLUMN, "page": PAGE}.get(child.get(qn("w:type")), "\n")
        elif child.tag == qn("w:noBreakHyphen"):
            text += "\u2011"
        elif child.tag not in (qn("w:rPr"), qn("w:lastRenderedPageBreak"), qn("w:softHyphen")):
            return OBJECT, True
    return text, False


class _Opened:
    """O Word aberto, com todos os parágrafos, pedaços e ligações numerados sempre pela mesma ordem."""

    def __init__(self, data: bytes):
        try:
            self.document = Document(io.BytesIO(data))
        except Exception as exc:
            raise DocxEditError("Não consegui abrir este ficheiro. Confirme que é um Word (.docx).") from exc
        self.paragraphs, self.runs, self.links, self.parts = [], [], [], {}
        body = self.document.element.body
        groups = [[]]
        for element in body.iterchildren():
            if element.tag == qn("w:sectPr"):
                continue
            groups[-1].append(element)
            if element.tag == qn("w:p") and element.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None:
                groups.append([])
        self.section_properties = [section._sectPr for section in self.document.sections]
        for index, elements in enumerate(groups[:len(self.section_properties)]):
            self._add_part(f"b{index}", elements)
        self.sections = []
        seen = {}
        for section in self.document.sections:
            first = section.different_first_page_header_footer
            names = {}
            for name, item in (("header", section.first_page_header if first else section.header),
                               ("footer", section.first_page_footer if first else section.footer),
                               ("header2", section.header), ("footer2", section.footer)):
                names[name] = self._header_part(item, seen)
            self.sections.append((section, names))

    def _header_part(self, item, seen):
        while item.is_linked_to_previous:
            previous = item._prior_headerfooter
            if previous is None:
                return None  # nenhuma secção tem este cabeçalho/rodapé
            item = previous
        root = item._element
        if root not in seen:
            seen[root] = f"h{len(seen)}"
            self._add_part(seen[root], list(root))
        return seen[root]

    def _add_part(self, name, elements):
        ids = []
        for element in elements:
            runs = []
            if element.tag == qn("w:p"):
                for run, link in _runs(element):
                    if link is not None and not any(link is known for known in self.links):
                        self.links.append(link)
                    text, locked = _run_text(run)
                    number = next((i for i, known in enumerate(self.links) if known is link), None)
                    runs.append((len(self.runs), text, locked, number))
                    self.runs.append(run)
            ids.append(len(self.paragraphs))
            self.paragraphs.append((element, runs))
        self.parts[name] = ids


def _fragments(runs):
    """Parte um parágrafo nas mudanças de coluna/página que tem lá dentro: [(mudança, continua, pedaços)]."""
    fragments = [[None, False, []]]
    for rid, text, locked, link in runs:
        for piece in re.split(f"([{COLUMN}{PAGE}])", text):
            if piece in BREAKS:
                empty_start = len(fragments) == 1 and not fragments[0][0] and not fragments[0][2]
                if empty_start:
                    fragments[0][0] = BREAKS[piece]
                else:
                    fragments.append([BREAKS[piece], True, []])
            elif piece:
                fragments[-1][2].append((rid, piece, locked, link))
    return fragments


def _part_model(opened, styles, name):
    paragraphs = []
    for pid in opened.parts[name]:
        element, runs = opened.paragraphs[pid]
        if element.tag != qn("w:p"):
            if element.tag in (qn("w:tbl"), qn("w:sdt")):
                text = " ".join(t.text or "" for t in element.iter(qn("w:t")))
                paragraphs.append({"pid": pid, "obj": text[:200], "look": {}, "mark": styles.run, "runs": []})
            continue
        properties = element.find(qn("w:pPr"))
        look, base = styles.paragraph_look(properties)
        mark = styles.run_look(base, properties.find(qn("w:rPr")) if properties is not None else None)
        for change, joined, pieces in _fragments(runs):
            paragraphs.append({
                "pid": pid, "brk": change, "cont": joined, "look": look, "mark": mark,
                "runs": [{"rid": rid, "t": text, "obj": locked, "link": link,
                          "f": styles.run_look(base, opened.runs[rid].find(qn("w:rPr")))}
                         for rid, text, locked, link in pieces]})
    return paragraphs


def _kind(paragraph) -> str | None:
    text = "".join(run["t"] for run in paragraph["runs"]).strip()
    if not text or paragraph.get("obj") is not None:
        return None
    if re.match(r"\[[^\]]+\]\s*(\d+\s*x)?\s*$", text, re.I):
        return "block"
    if is_chord_line(text) or is_nashville_line(text):
        return "chords"
    return "lyrics" if re.search(r"[^\W\d_]{2}", text) else None


def _examples(parts) -> dict:
    """Um parágrafo de exemplo de cada tipo, para as linhas novas ficarem com o aspeto das que já existem."""
    found = {}
    for name, paragraphs in parts.items():
        if not name.startswith("b"):
            continue
        for paragraph in paragraphs:
            kind = _kind(paragraph)
            if not kind or paragraph["cont"]:
                continue
            key = (paragraph["look"].get("style"), tuple(sorted(
                (k, str(v)) for k, v in paragraph["runs"][0]["f"].items())))
            found.setdefault(kind, {}).setdefault(key, []).append(paragraph)
    examples = {}
    for kind, looks in found.items():
        same = max(looks.values(), key=len)
        # de preferência uma linha do meio: a primeira do Word costuma não ter espaço antes
        chosen = next((p for p in same[1:] if not p["brk"]), same[0])
        run = next((r for r in chosen["runs"] if not r["obj"]), None)
        if run:
            examples[kind] = {"pid": chosen["pid"], "look": chosen["look"], "mark": chosen["mark"],
                              "seed": {**run, "t": "", "link": None}}
    return examples


def _points(value) -> float:
    return round(value.pt, 3) if value is not None else 0.0


def _columns(section) -> list[dict]:
    width = _points(section.page_width) - _points(section.left_margin) - _points(section.right_margin)
    properties = section._sectPr.find(qn("w:cols"))
    if properties is None:
        return [{"x": 0, "w": width}]
    own = properties.findall(qn("w:col"))
    if own and properties.get(qn("w:equalWidth")) in ("0", "false"):
        columns, x = [], 0.0
        for column in own:
            size = float(column.get(qn("w:w")) or 0) / 20
            columns.append({"x": x, "w": size})
            x += size + float(column.get(qn("w:space")) or 0) / 20
        return columns
    count = max(1, int(properties.get(qn("w:num")) or 1))
    space = float(properties.get(qn("w:space")) or 720) / 20
    size = (width - space * (count - 1)) / count
    return [{"x": index * (size + space), "w": size} for index in range(count)]


def open_for_editing(data: bytes) -> dict:
    """O Word em formato simples (JSON) para o editor do site."""
    opened = _Opened(data)
    styles = _Styles(opened.document)
    parts = {name: _part_model(opened, styles, name) for name in opened.parts}
    sections = []
    for index, (section, names) in enumerate(opened.sections):
        sections.append({
            "body": f"b{index}", **names, "cols": _columns(section),
            "w": _points(section.page_width), "h": _points(section.page_height),
            "top": abs(_points(section.top_margin)), "bottom": abs(_points(section.bottom_margin)),
            "left": _points(section.left_margin), "right": _points(section.right_margin),
            "headerAt": _points(section.header_distance), "footerAt": _points(section.footer_distance)})
    default_tab = _value(opened.document.settings.element, "w:defaultTabStop")
    return {"parts": parts, "sections": sections, "examples": _examples(parts),
            "defaultTab": float(default_tab or 720) / 20 or 36}


# ---------- gravação ----------

def _original(items, number):
    if not isinstance(number, int) or isinstance(number, bool) or not 0 <= number < len(items):
        raise DocxEditError("As alterações não correspondem a este Word. Carregue-o outra vez.")
    return items[number]


def _write_text(run, text):
    for piece in re.split("([\t\n])", _XML_FORBIDDEN.sub("", text.replace("\r", ""))):
        if piece == "\t":
            run.append(OxmlElement("w:tab"))
        elif piece == "\n":
            run.append(OxmlElement("w:br"))
        elif piece:
            element = OxmlElement("w:t")
            element.text = piece
            element.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            run.append(element)


def _restyle(element, changes: dict):
    font = Run(element, None).font
    for name, attribute in (("b", "bold"), ("i", "italic"), ("u", "underline")):
        if name in changes:
            setattr(font, attribute, bool(changes[name]))
    if "sz" in changes:
        font.size = Pt(min(96.0, max(4.0, float(changes["sz"]))))
    if "hl" in changes:
        font.highlight_color = WD_COLOR_INDEX.YELLOW if changes["hl"] else None
    if "c" in changes:
        if re.fullmatch(r"[0-9A-Fa-f]{6}", str(changes["c"])):
            font.color.rgb = RGBColor.from_string(changes["c"].upper())
        else:
            raise DocxEditError("Cor desconhecida.")


def _new_run(opened, item, paragraph_properties):
    rid = item.get("rid")
    if rid is not None:
        source = _original(opened.runs, rid)
        if _run_text(source)[1]:
            return copy.deepcopy(source)  # imagem ou campo: fica como estava
        look = source.find(qn("w:rPr"))
    else:  # texto escrito numa linha vazia: usa a formatação da própria linha
        look = paragraph_properties.find(qn("w:rPr")) if paragraph_properties is not None else None
    run = OxmlElement("w:r")
    if look is not None:
        properties = OxmlElement("w:rPr")
        for child in look:
            if child.tag not in (qn("w:ins"), qn("w:del"), qn("w:rPrChange")):
                properties.append(copy.deepcopy(child))
        run.append(properties)
    _write_text(run, str(item.get("t", "")))
    _restyle(run, item.get("o") or {})
    return run


def _signature(fragments):
    """O que interessa comparar para saber se um parágrafo foi mexido."""
    result = []
    for change, _, pieces in fragments:
        if change:
            result.append(change)
        for rid, text in pieces:
            if result and isinstance(result[-1], list) and result[-1][0] == rid:
                result[-1][1] += text
            else:
                result.append([rid, text])
    return result


def _rebuild(opened, group, used):
    first = group[0]
    pid = first.get("pid")
    source, runs = _original(opened.paragraphs, pid)
    if first.get("obj") is not None or source.tag != qn("w:p"):
        if pid in used:
            raise DocxEditError("Uma tabela não pode ser repetida no editor.")
        used.add(pid)
        return source
    before = _signature([(c, j, [(rid, text) for rid, text, _, _ in pieces]) for c, j, pieces in _fragments(runs)])
    after = _signature([(item.get("brk"), False, [(run.get("rid"), run.get("t", "")) for run in item["runs"] if run.get("t")])
                        for item in group])
    touched = before != after or first.get("tabs") is not None or any(run.get("o") for item in group for run in item["runs"])
    if not touched and pid not in used:
        used.add(pid)
        return source
    used.add(pid)
    paragraph = OxmlElement("w:p")
    properties = source.find(qn("w:pPr"))
    if properties is not None:
        properties = copy.deepcopy(properties)
        for tag in ("w:sectPr", "w:pPrChange"):
            for child in properties.findall(qn(tag)):
                properties.remove(child)
        paragraph.append(properties)
    if first.get("tabs") is not None:
        stops = Paragraph(paragraph, None).paragraph_format.tab_stops
        stops.clear_all()
        for position in sorted({round(float(tab), 2) for tab in first["tabs"]}):
            stops.add_tab_stop(Pt(position))
    for item in group:
        if item.get("brk"):
            run, change = OxmlElement("w:r"), OxmlElement("w:br")
            change.set(qn("w:type"), "page" if item["brk"] == "page" else "column")
            run.append(change)
            paragraph.append(run)
        link, holder = None, paragraph
        for piece in item["runs"]:
            if not piece.get("t"):
                continue
            if piece.get("link") != link:
                link, holder = piece.get("link"), paragraph
                if link is not None:
                    source_link = _original(opened.links, link)
                    holder = OxmlElement("w:hyperlink")
                    for name, value in source_link.attrib.items():
                        holder.set(name, value)
                    paragraph.append(holder)
            holder.append(_new_run(opened, piece, properties))
    return paragraph


def _sections_at_the_end(opened, groups):
    """No Word, o fim de cada secção (menos a última) está guardado no último parágrafo dela."""
    for properties, elements in zip(opened.section_properties[:-1], groups[:-1]):
        parent = properties.getparent()
        if parent is not None:
            parent.remove(properties)
        if not elements or elements[-1].tag != qn("w:p"):
            elements.append(OxmlElement("w:p"))
        paragraph = elements[-1].get_or_add_pPr()
        change = paragraph.find(qn("w:pPrChange"))
        if change is not None:
            change.addprevious(properties)
        else:
            paragraph.append(properties)


def save_edited(data: bytes, parts: dict) -> bytes:
    """O Word original com as alterações feitas no editor."""
    opened = _Opened(data)
    if not isinstance(parts, dict) or set(parts) != set(opened.parts):
        raise DocxEditError("As alterações não correspondem a este Word. Carregue-o outra vez.")
    used, rebuilt = set(), {}
    for name, items in parts.items():
        groups = []
        for item in items:
            if item.get("cont") and item.get("brk") and groups and groups[-1][0].get("obj") is None:
                groups[-1].append(item)
            else:
                groups.append([item])
        rebuilt[name] = [_rebuild(opened, group, used) for group in groups]
    body_parts = [name for name in opened.parts if name.startswith("b")]
    _sections_at_the_end(opened, [rebuilt[name] for name in body_parts])
    body = opened.document.element.body
    last = body.find(qn("w:sectPr"))
    for child in list(body):
        if child is not last:
            body.remove(child)
    for name in body_parts:
        for element in rebuilt[name]:
            last.addprevious(element) if last is not None else body.append(element)
    for name, ids in opened.parts.items():
        if name in body_parts:
            continue
        root = opened.paragraphs[ids[0]][0].getparent() if ids else None
        if root is None:
            continue
        for child in list(root):
            root.remove(child)
        for element in rebuilt[name] or [OxmlElement("w:p")]:
            root.append(element)
    output = io.BytesIO()
    opened.document.save(output)
    return output.getvalue()
