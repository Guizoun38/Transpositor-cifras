/* Editor da cifra como página do Word.

   O texto vive num modelo (parágrafos e pedaços, tal como vieram do Word); o ecrã é sempre desenhado a partir
   dele. O navegador só trata do cursor e dos acentos; cada alteração é feita no modelo e a página é refeita. */
"use strict";

const PX = 4 / 3, LINE = 1.2207, GAP = 22;  // pontos -> píxeis; altura de linha da Calibri; espaço entre folhas
const OBJECT = "\ufffc";
const $ = id => document.getElementById(id);
const paper = $("paper"), desk = $("desk");

let doc = null, parts = {}, hosts = {}, sections = [], undo = [], redo = [], lastEdit = { kind: "", at: 0 };
let pending = null, clip = null, composing = null, dirty = false, sent = 0, scale = 1, fit = true, liveMaps = [];
let divs = new WeakMap(), kept = null;

/* ---------- ligação ao Streamlit ---------- */
const post = (type, data) => window.parent.postMessage({ isStreamlitMessage: true, type, ...data }, "*");
const send = value => post("streamlit:setComponentValue", { value, dataType: "json" });

window.addEventListener("message", event => {
  if (event.source !== window.parent || !event.data || event.data.type !== "streamlit:render") return;
  const args = event.data.args;
  post("streamlit:setFrameHeight", { height: args.height });
  if (!doc || doc.id !== args.doc_id) start(args.doc, args.doc_id);
});

async function start(source, id) {
  doc = { ...source, id };
  await Promise.allSettled(["", "700 ", "italic ", "italic 700 "].map(kind => document.fonts.load(`${kind}16px LetraCifra`)));
  if (doc.id !== id) return;
  parts = source.parts; undo = []; redo = []; lastEdit = { kind: "", at: 0 }; pending = kept = null; dirty = false; hosts = {}; sections = []; divs = new WeakMap();
  for (const kind of ["block", "chords", "lyrics"]) document.querySelector(`[data-do=${kind}]`).disabled = !doc.examples[kind];
  build();
  liveMaps = findMaps();
  render();
}

/* ---------- modelo ---------- */
const textOf = p => p.runs.map(r => r.t).join("");
const look = r => (r.o ? { ...r.f, ...r.o } : r.f);
const sameRun = (a, b) => a.rid === b.rid && a.link === b.link && !a.obj && !b.obj && JSON.stringify(a.o || {}) === JSON.stringify(b.o || {});

function tidy(runs) {
  const out = [];
  for (const run of runs) {
    if (!run.t) continue;
    const last = out[out.length - 1];
    if (last && sameRun(last, run)) out[out.length - 1] = { ...last, t: last.t + run.t };
    else out.push(run);
  }
  return out;
}

function slice(p, from, to) {
  const out = [];
  let at = 0;
  for (const run of p.runs) {
    const a = Math.max(from - at, 0), b = Math.min(to - at, run.t.length);
    if (a < b) out.push(run.obj ? run : { ...run, t: run.t.slice(a, b) });
    at += run.t.length;
  }
  return out;
}

/* A formatação de quem escreve neste sítio: a da letra anterior, como no Word. */
function seedAt(p, offset) {
  let at = 0, found = null;
  for (const run of p.runs) {
    if (!run.obj && (at < offset || !found)) found = { ...run, link: at < offset && offset < at + run.t.length ? run.link : null };
    at += run.t.length;
    if (at >= offset && found) break;
  }
  return { ...(found || p.seed || { rid: null, f: p.mark, link: null }), t: "" };
}

function withRuns(p, runs) {
  runs = tidy(runs);
  return { ...p, runs, seed: runs.length ? p.seed : seedAt(p, Infinity) };
}

/* ---------- desenho ---------- */
const tallness = f => (/arial|times|helvetica|liberation/i.test(f.font || "") ? 1.15 : LINE);  // altura de linha de cada letra

function element(tag, className, parent) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (parent) parent.append(node);
  return node;
}

function build() {
  paper.textContent = "";
  for (const s of doc.sections) {
    const box = element("div", "sec", paper);
    const section = { ...s, box, pages: [], copies: element("div", "", box), cuts: element("div", "", box) };
    const host = (part, kind) => {
      if (!part || hosts[part]) return null;
      const node = element("div", `host ${kind}`, box);
      node.contentEditable = "true"; node.spellcheck = false; node.dataset.part = part;
      node.setAttribute("role", "textbox"); node.setAttribute("aria-multiline", "true");
      node.setAttribute("aria-label", { body: "Cifra", header: "Cabeçalho", footer: "Rodapé" }[kind]);
      return (hosts[part] = node);
    };
    section.own = { header: host(s.header, "header"), footer: host(s.footer, "footer"), body: host(s.body, "body") };
    sections.push(section);
  }
}

function css(node, f) {
  node.style.fontWeight = f.b ? "700" : "400";
  node.style.fontStyle = f.i ? "italic" : "normal";
  node.style.textDecoration = [f.u && "underline", f.s && "line-through"].filter(Boolean).join(" ") || "none";
  node.style.fontSize = `${f.sz * PX}px`;
  node.style.color = /^[0-9A-Fa-f]{6}$/.test(f.c || "") ? `#${f.c}` : "";
  node.style.backgroundColor = f.hl && f.hl !== "none" ? { darkYellow: "#808000", green: "#0f0" }[f.hl] || f.hl.toLowerCase() : "";
  node.style.fontFamily = !f.font || /calibri|carlito|aptos/i.test(f.font) ? "" : `"${f.font.replace(/"/g, "")}", LetraCifra`;
}

function draw(p, width) {
  const div = element("div", "p"), l = p.look;
  if (p.obj !== undefined) {
    div.contentEditable = "false"; div.classList.add("table"); div.textContent = `Tabela (não se edita aqui): ${p.obj}`;
    div.style.width = `${width * PX}px`; div.style.fontSize = "13px";
    return div;
  }
  const sizes = p.runs.filter(r => !r.obj).map(r => look(r).sz);
  // a menor: cada linha cresce com as letras que tem, como no Word (acordes a 9 pt e letra a 10 pt no mesmo parágrafo)
  const size = sizes.length ? Math.min(...sizes) : look(p.seed || { f: p.mark }).sz;
  div.style.fontSize = `${size * PX}px`;
  const tall = f => !l.line ? tallness(f) : l.rule === "auto" ? tallness(f) * l.line / 12 : `${(l.rule === "exact" ? l.line : Math.max(l.line, size * LINE)) * PX}px`;
  div.style.lineHeight = tall(p.runs.length ? look(p.runs[0]) : p.mark);
  div.style.width = `${width * PX}px`;
  div.style.paddingLeft = `${(l.left || 0) * PX}px`;
  div.style.paddingRight = `${(l.right || 0) * PX}px`;
  div.style.textIndent = `${(l.first || 0) * PX}px`;
  div.style.textAlign = l.jc || "left";
  for (const run of p.runs) {
    if (run.obj) {
      element("span", "object", div).textContent = OBJECT;
      continue;
    }
    for (const piece of run.t.split(/(\t)/)) {
      if (!piece) continue;
      const span = element("span", piece === "\t" ? "tab" : "", div);
      css(span, look(run));
      span.style.lineHeight = tall(look(run));
      if (run.link !== null && run.link !== undefined) { span.style.color ||= "#467886"; span.style.textDecoration = "underline"; }
      span.textContent = piece;
    }
  }
  if (!p.runs.length || textOf(p).endsWith("\n")) element("br", "", div);
  return div;
}

/* Cada tabulação vai até à marca do Word: tab-size conta desde o início da linha, por isso chega dizer a marca. */
function placeTabs(p, div) {
  const own = p.tabs || p.look.tabs || [], left = p.look.left || 0, edge = div.getBoundingClientRect().left;
  const last = own.length ? own[own.length - 1] : 0, minimum = parseFloat(div.style.fontSize) / PX * 0.26;
  for (const span of div.querySelectorAll(".tab")) {
    const at = (span.getClientRects()[0].left - edge) / scale / PX;
    let stop = own.find(x => x > at + 0.05);
    if (stop === undefined) stop = Math.max(Math.floor(Math.max(at + 0.05, last) / doc.defaultTab) + 1, 1) * doc.defaultTab;
    span.style.tabSize = `${Math.max(stop - left, at - left + minimum + 0.1) * PX}px`;
  }
}

const height = div => div.getBoundingClientRect().height / scale / PX;

function fill(part, width) {
  const host = hosts[part], fresh = [];
  parts[part].forEach((p, index) => {
    let div = divs.get(p);
    if (!div) { div = draw(p, width); divs.set(p, div); fresh.push([p, div]); }
    div.dataset.i = index;
    if (host.childNodes[index] !== div) host.insertBefore(div, host.childNodes[index] || null);
  });
  while (host.childNodes.length > parts[part].length) host.lastChild.remove();
  for (const [p, div] of fresh) if (p.obj === undefined) placeTabs(p, div);
}

const gapBetween = (a, b) => {
  if (!a) return 0;
  const same = a.look.style === b.look.style;
  return (same && a.look.ctx ? 0 : a.look.after || 0) + (same && b.look.ctx ? 0 : b.look.before || 0);
};

/* Cabeçalho e rodapé: linhas umas a seguir às outras. Devolve a altura total. */
function stack(part, width) {
  if (!part) return 0;
  fill(part, width);
  let total = 0, previous = null;
  for (const p of parts[part]) {
    const div = divs.get(p), before = previous ? gapBetween(previous, p) : p.look.before || 0;
    div.style.marginTop = `${before * PX}px`;
    total += before + height(div);
    previous = p;
  }
  return total + (previous ? previous.look.after || 0 : 0);
}

/* Distribui as linhas pelas colunas e páginas, com as regras do Word (mudança de coluna, "manter com o seguinte").
   A folga de 2 pt é a diferença de arredondamento medida contra o LibreOffice no fim de uma coluna cheia. */
function flow(section, list, top, bottom) {
  const columns = section.cols, heights = list.map(p => height(divs.get(p)));
  const places = [];
  let page = 0, column = 0, y = top, first = 0;
  const next = newPage => {
    column += 1;
    if (newPage || column >= columns.length) { column = 0; page += 1; }
    y = top;
  };
  for (let i = 0; i < list.length; i++) {
    const p = list[i];
    if (p.brk || (p.look.pb && i)) { next(p.brk === "page" || p.look.pb); first = i; }
    let before = i === first ? (i === 0 || p.brk ? p.look.before || 0 : 0) : gapBetween(list[i - 1], p);
    if (i > first && y + before + heights[i] > bottom + 2) {
      let from = i;
      while (from > first && list[from - 1].look.keep) from--;
      if (from === first) from = i;
      next(false); first = from;
      for (let k = from; k < i; k++) {
        if (k > from) y += gapBetween(list[k - 1], list[k]);
        places[k] = { page, column, y };
        y += heights[k];
      }
      before = i === from ? 0 : gapBetween(list[i - 1], p);
    }
    y += before;
    places[i] = { page, column, y };
    y += heights[i];
  }
  return places;
}

function render(caret) {
  for (const name of liveMaps) syncMap(name);
  for (const s of sections) {
    const width = s.w - s.left - s.right;
    const place = (host, y) => { if (host) { host.style.left = `${s.left * PX}px`; host.style.top = `${y * PX}px`; host.style.width = `${width * PX}px`; } };
    const head = stack(s.header, width), foot = stack(s.footer, width);
    const head2 = s.header2 === s.header ? head : hosts[s.header2] ? stack(s.header2, width) : 0;
    place(s.own.header, s.headerAt); place(s.own.footer, s.h - s.footerAt - foot);
    place(s.own.body, 0);
    fill(s.body, s.cols[0].w);
    const top = Math.max(s.top, s.header ? s.headerAt + Math.max(head, head2) : 0);
    const bottom = s.h - Math.max(s.bottom, s.footer ? s.footerAt + foot : 0);
    const list = parts[s.body], places = flow(s, list, top, bottom);
    s.cuts.textContent = "";
    list.forEach((p, i) => {
      const spot = places[i], style = divs.get(p).style;
      style.left = `${s.cols[spot.column].x * PX}px`;
      style.top = `${(spot.y + spot.page * (s.h + GAP)) * PX}px`;
      if (p.brk) {
        const cut = element("div", "cut", s.cuts);
        cut.style.cssText = `left:${(s.left + s.cols[spot.column].x) * PX}px;top:${(spot.y + spot.page * (s.h + GAP)) * PX - 2}px;width:${s.cols[spot.column].w * PX}px`;
      }
    });
    const count = Math.max(1, ...places.map(spot => spot.page + 1));
    while (s.pages.length > count) s.pages.pop().remove();
    while (s.pages.length < count) {
      const page = element("div", "page");
      s.box.insertBefore(page, s.copies);
      page.style.cssText = `width:${s.w * PX}px;height:${s.h * PX}px;top:${s.pages.length * (s.h + GAP) * PX}px`;
      s.pages.push(page);
    }
    s.box.style.width = `${s.w * PX}px`;
    s.box.style.height = `${(count * (s.h + GAP)) * PX}px`;
    drawCopies(s, count, foot);
  }
  if (caret) setCaret(caret);
  sizePaper();
  showState();
}

/* Cabeçalho e rodapé repetidos (página 2, ou secções que usam o mesmo): só para ver. */
function drawCopies(s, count, foot) {
  s.copies.textContent = "";
  for (let page = 0; page < count; page++) {
    for (const kind of ["header", "footer"]) {
      const name = page ? s[kind + "2"] : s[kind];
      if (!name || !hosts[name] || (!page && s.own[kind])) continue;
      const copy = hosts[name].cloneNode(true);
      copy.removeAttribute("contenteditable"); copy.removeAttribute("data-part"); copy.removeAttribute("role");
      copy.setAttribute("aria-hidden", "true"); copy.classList.add("copy");
      copy.style.left = `${s.left * PX}px`;
      copy.style.top = `${(page * (s.h + GAP) + (kind === "header" ? s.headerAt : s.h - s.footerAt - foot)) * PX}px`;
      s.copies.append(copy);
    }
  }
}

function sizePaper() {
  const width = Math.max(...sections.map(s => s.w)) * PX;
  if (fit) setScale(Math.min(1.25, Math.max(0.3, (desk.clientWidth - 20) / width)));
  $("holder").style.width = `${width * scale}px`;
  $("holder").style.height = `${paper.scrollHeight * scale}px`;
  $("zoom").textContent = `${Math.round(scale * 100)}%`;
}
function setScale(value) { scale = value; paper.style.transform = `scale(${scale})`; }

function showState() {
  const title = s => (s.header && parts[s.header].map(textOf).find(t => t.trim())) || "A cifra";
  const long = sections.filter(s => s.pages.length > 1);
  const status = $("status");
  status.className = long.length ? "warn" : "";
  status.textContent = long.length
    ? "⚠ " + long.map(s => `${title(s).trim()} ocupa ${s.pages.length} páginas`).join(" · ")
    : sections.length > 1 ? `✓ ${sections.length} cifras, cada uma numa página` : "✓ Cabe numa página";
  const spot = kept || selection();
  let format = {};
  if (spot) {
    const p = parts[spot.part][spot.a.i];
    if (p && p.obj === undefined) format = { ...look(seedAt(p, collapsed(spot) ? spot.a.o : spot.a.o + 1)), ...pending };
    if (p) document.querySelector("[data-do=column]").classList.toggle("on", !!p.brk);
  }
  for (const name of ["b", "i", "u", "hl"]) document.querySelector(`[data-do=${name}]`).classList.toggle("on", !!format[name] && format[name] !== "none");
  document.querySelector("[data-do=undo]").disabled = !undo.length;
  document.querySelector("[data-do=redo]").disabled = !redo.length;
}

/* ---------- cursor ---------- */
function point(node, offset) {
  const start = node.nodeType === 1 ? node : node.parentElement;
  const host = start && start.closest("[data-part]");
  if (!host) return null;
  const list = parts[host.dataset.part];
  if (node === host) {
    if (offset < host.childNodes.length) return { part: host.dataset.part, i: offset, o: 0 };
    return { part: host.dataset.part, i: list.length - 1, o: textOf(list[list.length - 1]).length };
  }
  const div = start.closest(".p"), range = document.createRange();
  range.setStart(div, 0); range.setEnd(node, offset);
  const i = +div.dataset.i;
  return { part: host.dataset.part, i, o: Math.min(range.toString().length, textOf(list[i]).length) };
}

function fromRange(range) {
  const a = point(range.startContainer, range.startOffset), b = point(range.endContainer, range.endOffset);
  return a && b && a.part === b.part ? { part: a.part, a: { i: a.i, o: a.o }, b: { i: b.i, o: b.o } } : null;
}
function selection() {
  const s = window.getSelection();
  return s.rangeCount ? fromRange(s.getRangeAt(0)) : null;
}
const collapsed = s => s.a.i === s.b.i && s.a.o === s.b.o;

function locate(part, { i, o }) {
  const div = divs.get(parts[part][i]);
  const walker = document.createTreeWalker(div, NodeFilter.SHOW_TEXT);
  let node, last = null;
  while ((node = walker.nextNode())) {
    last = node;
    if (o <= node.length) return [node, o];
    o -= node.length;
  }
  return last ? [last, last.length] : [div, 0];
}
function setCaret(s) {
  const [a, ao] = locate(s.part, s.a), [b, bo] = locate(s.part, s.b);
  if (document.activeElement !== hosts[s.part]) hosts[s.part].focus({ preventScroll: true });
  window.getSelection().setBaseAndExtent(a, ao, b, bo);
  const box = divs.get(parts[s.part][s.b.i]).getBoundingClientRect(), view = desk.getBoundingClientRect();
  if (box.top < view.top) desk.scrollTop -= view.top - box.top + 20;
  else if (box.bottom > view.bottom) desk.scrollTop += box.bottom - view.bottom + 20;
}

/* ---------- alterações ---------- */
function remember(kind, caret) {
  const now = Date.now();
  if (!kind || lastEdit.kind !== kind || now - lastEdit.at > 800 || JSON.stringify(caret) !== lastEdit.caret) {
    undo.push({ parts: { ...parts }, caret });
    if (undo.length > 300) undo.shift();
  }
  redo = [];
  lastEdit = { kind, at: now, caret: null };
  if (!dirty) { dirty = true; if (sent) send({ event: "dirty", n: (sent = Date.now()) }); }
}

function change(part, list, caret, kind = "") {
  remember(kind, kept || selection());
  lastEdit.caret = JSON.stringify(caret);
  parts = { ...parts, [part]: list };
  pending = null; kept = null;
  render(caret);
}

/* Troca o que está entre a e b pelos pedaços dados (cada um é uma linha). Tudo passa por aqui. */
function replace(s, frags, kind = "") {
  const list = parts[s.part];
  if (list.slice(s.a.i, s.b.i + 1).some(p => p.obj !== undefined)) return;
  const pa = list[s.a.i], pb = list[s.b.i];
  const head = slice(pa, 0, s.a.o), tail = slice(pb, s.b.o, Infinity);
  let out, caret, above = null;
  if (frags.length === 1) {
    const base = !head.length && !frags[0].runs.length && s.a.i !== s.b.i && tail.length ? { ...pb, brk: pa.brk, cont: pa.cont } : pa;
    out = [withRuns(base, [...head, ...frags[0].runs, ...tail])];
    caret = { i: s.a.i, o: textOf({ runs: [...head, ...frags[0].runs] }).length };
    if (s.a.i === s.b.i) above = follow(list, s, pa, out[0]);
  } else {
    const dress = (base, frag) => (frag.like ? { ...frag.like, brk: base.brk, cont: base.cont } : base);
    const first = frags[0], last = frags[frags.length - 1];
    const end = last.like || (s.a.i === s.b.i ? pa : tail.length ? pb : pa);
    out = [withRuns(head.length ? pa : dress(pa, first), [...head, ...first.runs]),
      ...frags.slice(1, -1).map(f => withRuns({ ...(f.like || pa), brk: null, cont: false }, f.runs)),
      withRuns({ ...end, brk: null, cont: false }, [...last.runs, ...tail])];
    caret = { i: s.a.i + frags.length - 1, o: textOf({ runs: last.runs }).length };
  }
  const result = [...list.slice(0, s.a.i), ...out, ...list.slice(s.b.i + 1)];
  if (above) result[s.a.i - 1] = above;  // a letra e os acordes mudam no mesmo passo (um só "anular")
  change(s.part, result, { part: s.part, a: caret, b: caret }, kind);
}

/* Ao corrigir a letra, os acordes por cima (os que estão em tabulações) acompanham a sílaba. */
const ruler = document.createElement("canvas").getContext("2d");
function measure(runs) {
  return runs.reduce((sum, run) => {
    const f = look(run);
    ruler.font = `${f.i ? "italic " : ""}${f.b ? "700 " : ""}100px LetraCifra`;
    return sum + ruler.measureText(run.t).width * f.sz / 100;
  }, 0);
}
function follow(list, s, before, after) {
  const chords = list[s.a.i - 1];
  if (!chords || before.brk || !movable(chords) || isChords(before)) return null;
  if (!textOf(before).trim() || /[\t\n]/.test(textOf(before) + textOf(after))) return null;
  const from = measure(slice(before, 0, s.b.o)), delta = measure(after.runs) - measure(before.runs);
  if (!delta) return null;
  return compose(chords, spots(chords).map(spot => (spot.x >= from - 0.5 ? { ...spot, x: spot.x + delta } : spot)));
}

/* Uma linha de acordes como lista de acordes e a posição de cada um (em pontos), e o contrário:
   cada acorde numa tabulação, como a app faz quando cria a cifra. */
const movable = p => isChords(p) && !/[|\n]/.test(textOf(p));
function spots(p) {
  const div = divs.get(p), edge = div.getBoundingClientRect().left, part = div.parentNode.dataset.part, i = +div.dataset.i;
  return [...textOf(p).matchAll(/\S+/g)].map(found => {
    const range = document.createRange();
    range.setStart(...locate(part, { i, o: found.index })); range.setEnd(...locate(part, { i, o: found.index + 1 }));
    const boxes = range.getClientRects();
    return { x: (boxes[boxes.length - 1].left - edge) / scale / PX, runs: slice(p, found.index, found.index + found[0].length), at: found.index };
  });
}
function compose(p, list) {
  const tabs = [], runs = [];
  let end = 0;
  list.forEach((spot, k) => {
    const x = Math.max(spot.x, k ? end + 2.3 : 0);  // nunca por cima do acorde anterior
    if (k || x > 0.5) { tabs.push(Math.round(x * 10) / 10); runs.push({ ...spot.runs[0], t: "\t" }); }
    runs.push(...spot.runs);
    end = x + measure(spot.runs);
  });
  return withRuns({ ...p, tabs }, runs);
}

const CHORD = /^\(?[A-G](?:#|b)?(?:maj|min|dim|aug|sus|add|alt|m|M|º|°|ø|o|[0-9]|[#b+\-()]|,)*(?:\/[A-G](?:#|b)?)?\)?$/;
const NUMBER = /^[b#]?[1-7](?:maj|min|dim|aug|sus|add|m|M|º|°|ø|[0-9]|[+()])*(?:\/[b#]?[1-7])?$/;
function chordText(text) {
  const words = text.split(/[\s|]+/).filter(w => w && !/^[/%]+$/.test(w));
  return words.length > 0 && words.filter(w => CHORD.test(w) || NUMBER.test(w)).length / words.length >= 0.6;
}
const isChords = p => p.obj === undefined && chordText(textOf(p));
const blockTitle = text => text.trim().match(/^\[([^\]]+)\]\s*(\d+\s*x)?\s*$/i);
const kindOf = text => (blockTitle(text) ? "block" : chordText(text) ? "chords" : text.trim() ? "lyrics" : null);

function typed(s, text) {
  const seed = seedAt(parts[s.part][s.a.i], collapsed(s) ? s.a.o : s.a.o + 1);
  const run = pending ? { ...seed, o: { ...seed.o, ...pending } } : seed;
  return { ...run, t: text };
}

function like(kind) {
  const e = doc.examples[kind];
  return { pid: e.pid, look: { ...e.look, tabs: [] }, mark: e.mark, runs: [], seed: e.seed, brk: null, cont: false, tabs: kind === "chords" ? [] : undefined };
}

function type(s, text) { replace(s, [{ runs: [typed(s, text)] }], text === " " ? "" : "typing"); }

function enter(s) {
  const p = parts[s.part][s.a.i], frags = [{ runs: [] }, { runs: [] }];
  // a seguir ao nome do bloco vêm acordes, não outro título a negrito
  if (collapsed(s) && s.a.o === textOf(p).length && blockTitle(textOf(p)) && doc.examples.chords) frags[1].like = like("chords");
  replace(s, frags);
}

function erase(s, type, event) {
  if (collapsed(s)) {
    const list = parts[s.part], p = list[s.a.i], length = textOf(p).length;
    const back = type.endsWith("Backward");
    if (back && s.a.o === 0 && p.brk) {
      return change(s.part, list.map(q => (q === p ? { ...p, brk: null, cont: false } : q)), s);
    }
    const ranges = /Content/.test(type) || !event.getTargetRanges ? [] : event.getTargetRanges();
    const wide = ranges.length ? fromRange(ranges[0]) : null;
    if (wide && !collapsed(wide)) s = wide;
    else if (back) {
      if (s.a.o > 0) s = { ...s, a: { i: s.a.i, o: s.a.o - 1 } };
      else if (s.a.i > 0) s = { ...s, a: { i: s.a.i - 1, o: textOf(list[s.a.i - 1]).length } };
      else return;
    } else if (s.a.o < length) s = { ...s, b: { i: s.a.i, o: s.a.o + 1 } };
    else if (s.a.i < list.length - 1) s = { ...s, b: { i: s.a.i + 1, o: 0 } };
    else return;
  }
  replace(s, [{ runs: [] }], "erasing");
}

function travel(from, to) {
  if (!from.length) return;
  const state = from.pop();
  to.push({ parts, caret: selection() });
  parts = state.parts; lastEdit = { kind: "", at: 0 }; pending = null; kept = null;
  if (!dirty) { dirty = true; if (sent) send({ event: "dirty", n: (sent = Date.now()) }); }
  render(state.caret);
}

/* ---------- formatação ---------- */
function restyle(s, changes) {
  if (collapsed(s)) {
    const now = look(typed(s, ""));
    pending = { ...pending, ...changes(now) };
    return setCaret(s), showState();
  }
  const from = s.a.o < textOf(parts[s.part][s.a.i]).length || s.a.i === s.b.i ? s.a : { i: s.a.i + 1, o: 0 };
  const reference = look(slice(parts[s.part][from.i], from.o, from.o + 1)[0] || { f: {} });
  const list = parts[s.part].map((p, i) => {
    if (i < s.a.i || i > s.b.i || p.obj !== undefined) return p;
    const a = i === s.a.i ? s.a.o : 0, b = i === s.b.i ? s.b.o : textOf(p).length;
    if (a >= b) return p;
    const middle = slice(p, a, b).map(r => (r.obj ? r : { ...r, o: { ...r.o, ...changes(look(r), reference) } }));
    return withRuns(p, [...slice(p, 0, a), ...middle, ...slice(p, b, Infinity)]);
  });
  change(s.part, list, s);
}

function setKind(s, kind) {
  const list = parts[s.part].map((p, i) => {
    if (i < s.a.i || i > s.b.i || p.obj !== undefined) return p;
    const base = like(kind);
    const text = kind === "block" && textOf(p).trim() && !textOf(p).trim().startsWith("[") ? `[${textOf(p).trim()}]` : textOf(p);
    return { ...base, brk: p.brk, cont: p.cont, tabs: kind === "chords" && p.runs.length ? p.tabs || p.look.tabs || [] : base.tabs,
      runs: text ? [{ ...base.seed, t: text }] : [] };
  });
  const clamp = spot => ({ i: spot.i, o: Math.min(spot.o + (textOf(list[spot.i]).length > textOf(parts[s.part][spot.i]).length ? 1 : 0), textOf(list[spot.i]).length) });
  change(s.part, list, { part: s.part, a: clamp(s.a), b: clamp(s.b) });
}

function toggleColumn(s) {
  const list = parts[s.part], p = list[s.a.i];
  if (!s.part.startsWith("b") || (s.a.i === 0 && !p.brk)) return;
  change(s.part, list.map(q => (q === p ? { ...p, brk: p.brk ? null : "column", cont: p.brk ? false : p.cont } : q)), s);
}

/* Move só o acorde onde está o cursor; os outros ficam no sítio. */
function nudge(s, way) {
  const list = parts[s.part], p = list[s.a.i], text = p.obj === undefined ? textOf(p) : "";
  const lineStart = text.lastIndexOf("\n", s.a.o - 1) + 1, lineEnd = (text + "\n").indexOf("\n", s.a.o);
  let start = s.a.o;
  while (start > lineStart && /\S/.test(text[start - 1])) start--;
  let end = start;
  while (end < lineEnd && /\S/.test(text[end])) end++;
  if (start === end || !chordText(text.slice(lineStart, lineEnd))) return hint("Ponha o cursor em cima de um acorde.");
  if (text.slice(lineStart, lineEnd).includes("|")) return hint("Esta linha é de compassos: os acordes não estão por cima de letra.");
  const caret = o => ({ part: s.part, a: { i: s.a.i, o }, b: { i: s.a.i, o } });
  const put = (line, o) => change(s.part, list.map(q => (q === p ? line : q)), caret(o), "moving");
  if (movable(p)) {
    const places = spots(p), k = places.findIndex(spot => spot.at === start), before = places[k - 1];
    const x = Math.max(places[k].x + 2.5 * way, before ? before.x + measure(before.runs) + 2.3 : 0);
    if (places[k + 1] && x + measure(places[k].runs) + 2 > places[k + 1].x) return hint("O acorde a seguir está mesmo ao lado: mova esse primeiro.");
    places[k] = { ...places[k], x };
    const line = compose(p, places), found = [...textOf(line).matchAll(/\S+/g)][k];
    return put(line, found.index + s.a.o - start);
  }
  // acordes e letra no mesmo parágrafo (cifras antigas): move-se com espaços
  let gap = start;
  while (gap > lineStart && text[gap - 1] === " ") gap--;
  if (way > 0) {
    const eat = text.slice(end, end + 2) === "  " ? 1 : 0;
    return put(withRuns(p, [...slice(p, 0, start), { ...seedAt(p, start), t: " " }, ...slice(p, start, end), ...slice(p, end + eat, Infinity)]), s.a.o + 1);
  }
  if (start - gap < (gap > lineStart && text[gap - 1] !== "\t" ? 2 : 1)) return;
  const more = end < lineEnd ? [{ ...seedAt(p, end), t: " " }] : [];
  put(withRuns(p, [...slice(p, 0, start - 1), ...slice(p, start, end), ...more, ...slice(p, end, Infinity)]), s.a.o - 1);
}

let hintTimer = 0;
function hint(text) {
  $("status").className = "warn"; $("status").textContent = text;
  clearTimeout(hintTimer); hintTimer = setTimeout(showState, 2600);
}

/* ---------- Mapa: se no Word estava certo com os blocos, continua certo ---------- */
function route(body) {
  const names = parts[body].map(p => blockTitle(textOf(p))).filter(Boolean);
  return names.map(m => [m[1].trim(), (m[2] || "").trim()].filter(Boolean).join(" ")).join(" · ");
}
const mapLine = header => parts[header].findIndex(p => /^\s*Mapa:/.test(textOf(p)));
function findMaps() {
  return sections.filter(s => s.header && mapLine(s.header) >= 0 && route(s.body)
    && textOf(parts[s.header][mapLine(s.header)]).replace(/^\s*Mapa:/, "").trim() === route(s.body));
}
function syncMap(s) {
  const index = mapLine(s.header);
  if (index < 0) return;
  const p = parts[s.header][index], text = textOf(p), label = text.match(/^\s*Mapa:\s*/)[0], wanted = route(s.body);
  if (!wanted || text.slice(label.length) === wanted) return;
  const line = withRuns(p, [...slice(p, 0, label.length), { ...seedAt(p, text.length), t: wanted }]);
  parts = { ...parts, [s.header]: parts[s.header].map(q => (q === p ? line : q)) };
}

/* ---------- eventos ---------- */
document.addEventListener("beforeinput", event => {
  if (event.inputType === "insertCompositionText" || event.isComposing) {
    if (composing && !composing.range) {
      const target = event.getTargetRanges ? event.getTargetRanges()[0] : null;
      composing.range = (target && fromRange(target)) || composing.start;
    }
    return;
  }
  event.preventDefault();
  const s = selection();
  if (!s) return;
  const kind = event.inputType;
  if (kind === "insertText" || kind === "insertReplacementText") {
    const target = kind === "insertReplacementText" && event.getTargetRanges()[0];
    const text = event.data ?? (event.dataTransfer ? event.dataTransfer.getData("text/plain") : "");
    if (text) type((target && fromRange(target)) || s, text);
  } else if (kind === "insertParagraph") enter(s);
  else if (kind === "insertLineBreak") type(s, "\n");
  else if (kind.startsWith("delete") && kind !== "deleteByCut" && kind !== "deleteByDrag") erase(s, kind, event);
  else if (kind === "historyUndo") travel(undo, redo);
  else if (kind === "historyRedo") travel(redo, undo);
});

/* Acentos (´ + a) e teclados de telemóvel: o navegador escreve e, no fim, passamos o resultado para o modelo. */
document.addEventListener("compositionstart", () => { composing = { start: selection(), range: null }; });
document.addEventListener("compositionend", event => {
  const range = composing && (composing.range || composing.start);
  composing = null;
  if (!range) return;
  for (let i = range.a.i; i <= range.b.i; i++) divs.delete(parts[range.part][i]);  // o navegador mexeu nestas linhas
  if (event.data) type(range, event.data);
  else render(range);
});

function copied(s) {
  const list = parts[s.part], frags = [];
  for (let i = s.a.i; i <= s.b.i; i++) {
    const p = list[i];
    if (p.obj !== undefined) continue;
    const runs = slice(p, i === s.a.i ? s.a.o : 0, i === s.b.i ? s.b.o : Infinity);
    frags.push({ runs, like: { ...p, tabs: p.tabs, brk: null, cont: false } });
  }
  return { text: frags.map(f => textOf(f)).join("\n"), frags, home: s.part.startsWith("b") };
}
for (const kind of ["copy", "cut"]) {
  document.addEventListener(kind, event => {
    const s = selection();
    if (!s || collapsed(s)) return;
    event.preventDefault();
    clip = copied(s);
    event.clipboardData.setData("text/plain", clip.text);
    if (kind === "cut") replace(s, [{ runs: [] }]);
  });
}
document.addEventListener("paste", event => {
  const s = selection();
  if (!s) return;
  event.preventDefault();
  const text = event.clipboardData.getData("text/plain").replace(/\r\n?/g, "\n").replace(/\u00a0/g, " ").replace(/[\x00-\x08\x0b-\x1f]/g, "");
  if (!text) return;
  if (clip && clip.text === text && clip.home === s.part.startsWith("b")) {
    const frags = clip.frags.length === 1 ? [{ runs: clip.frags[0].runs }] : clip.frags;
    return replace(s, frags);
  }
  const lines = text.split("\n");
  replace(s, lines.map(line => {
    const kind = lines.length > 1 && s.part.startsWith("b") ? kindOf(line) : null;
    if (!kind || !doc.examples[kind]) return { runs: [typed(s, line)] };
    const base = like(kind);
    return { runs: [{ ...base.seed, t: line }], like: base };
  }));
});
document.addEventListener("dragstart", event => event.preventDefault());
document.addEventListener("drop", event => event.preventDefault());

const COMMANDS = {
  undo: () => travel(undo, redo), redo: () => travel(redo, undo),
  b: s => restyle(s, (f, r) => ({ b: !(r || f).b })), i: s => restyle(s, (f, r) => ({ i: !(r || f).i })),
  u: s => restyle(s, (f, r) => ({ u: !(r || f).u })),
  hl: s => restyle(s, (f, r) => ({ hl: ((r || f).hl || "none") === "none" ? "yellow" : null })),
  smaller: s => restyle(s, f => ({ sz: Math.max(6, f.sz - 0.5) })), bigger: s => restyle(s, f => ({ sz: Math.min(48, f.sz + 0.5) })),
  block: s => s.part.startsWith("b") && setKind(s, "block"), chords: s => s.part.startsWith("b") && setKind(s, "chords"),
  lyrics: s => s.part.startsWith("b") && setKind(s, "lyrics"),
  left: s => nudge(s, -1), right: s => nudge(s, 1), column: toggleColumn,
};
const ZOOM = { in: 1.15, out: 1 / 1.15 };

function run(name) {
  if (name === "fit") { fit = true; return render(); }
  if (ZOOM[name]) { fit = false; setScale(Math.min(3, Math.max(0.3, scale * ZOOM[name]))); return sizePaper(); }
  const s = selection() || kept;
  if (name === "undo" || name === "redo") return COMMANDS[name]();
  if (!s) return hint("Clique primeiro na linha que quer mudar.");
  COMMANDS[name](s);
}
$("bar").addEventListener("mousedown", event => event.preventDefault());  // não perder o cursor da página
$("bar").addEventListener("click", event => {
  const button = event.target.closest("[data-do]");
  if (button && doc) run(button.dataset.do);
});

document.addEventListener("keydown", event => {
  if (event.isComposing || !event.target.closest || !event.target.closest("[data-part]")) return;
  const key = event.key.toLowerCase(), command = event.ctrlKey || event.metaKey;
  let name = null;
  if (command && !event.altKey) name = { z: event.shiftKey ? "redo" : "undo", y: "redo", b: "b", i: "i", u: "u" }[key];
  else if (event.altKey && !command) name = { arrowleft: "left", arrowright: "right" }[key];
  if (name) { event.preventDefault(); run(name); }
  else if (key === "tab" && !command && !event.altKey && !event.shiftKey) {
    const s = selection();
    if (s) { event.preventDefault(); type(s, "\t"); }
  }
});

/* Clicar no branco da folha põe o cursor na linha mais próxima. */
paper.addEventListener("mousedown", event => {
  if (!event.target.classList.contains("page")) return;
  event.preventDefault();
  const section = sections.find(s => s.pages.includes(event.target));
  let best = null;
  for (const [i, p] of parts[section.body].entries()) {
    if (p.obj !== undefined) continue;
    const box = divs.get(p).getBoundingClientRect();
    const dx = Math.max(box.left - event.clientX, 0, event.clientX - box.right), dy = Math.max(box.top - event.clientY, 0, event.clientY - box.bottom);
    const distance = dy + dx * 3;
    if (!best || distance < best.distance) best = { distance, i, o: textOf(p).length };
  }
  if (best) setCaret({ part: section.body, a: best, b: best });
});

document.addEventListener("selectionchange", () => {
  if (composing || !doc) return;
  const s = selection();
  if (s) { if (kept && JSON.stringify(kept) !== JSON.stringify(s)) pending = null; kept = s; showState(); }
});
new ResizeObserver(() => { if (doc && sections.length && fit) sizePaper(); }).observe(desk);

$("save").addEventListener("click", () => {
  if (!doc) return;
  const slim = p => ({
    pid: p.pid, brk: p.brk || null, cont: !!p.cont, ...(p.obj !== undefined ? { obj: true } : {}), ...(p.tabs ? { tabs: p.tabs } : {}),
    runs: p.runs.map(r => ({ rid: r.rid, t: r.t, link: r.link ?? null, ...(r.o ? { o: r.o } : {}) })),
  });
  dirty = false;
  send({ event: "save", n: (sent = Date.now()), parts: Object.fromEntries(Object.entries(parts).map(([name, list]) => [name, list.map(slim)])) });
  $("status").className = ""; $("status").textContent = "A preparar… os botões para descarregar aparecem por cima da página.";
});

post("streamlit:componentReady", { apiVersion: 1 });
