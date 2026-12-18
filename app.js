// Tender Kitchen – fully client-side (GitHub Pages) version
const DEFAULT_PRICES = {
  currency: "EGP",
  settings: { markup_pct: 20, vat_pct: 14, waste_pct: 10, labor_per_unit: 250, company: "Tender Kitchen", client: "", project: "" },
  materials: [
    { id: "carcass_18", name: "Carcass board MDF/Melamine 18mm", unit: "m2", price: 450 },
    { id: "back_8", name: "Back panel HDF 8mm", unit: "m2", price: 150 },
    { id: "door_hpl", name: "Door/front panel HPL 18mm", unit: "m2", price: 900 },
    { id: "door_acrylic", name: "Door/front panel Acrylic 18mm", unit: "m2", price: 1400 },
    { id: "edge_2", name: "Edge banding 2mm", unit: "m", price: 12 },
    { id: "top_granite", name: "Countertop granite", unit: "m", price: 2500 }],
  accessories: [
    { id: "hinge", name: "Soft-close hinge", unit: "pcs", price: 55 },
    { id: "slide", name: "Drawer slide soft-close (pair)", unit: "pair", price: 220 },
    { id: "handle", name: "Handle", unit: "pcs", price: 70 },
    { id: "leg", name: "Adjustable leg", unit: "pcs", price: 18 },
    { id: "shelfpin", name: "Shelf pin", unit: "pcs", price: 2 },
    { id: "hanger", name: "Wall hanger bracket", unit: "pcs", price: 45 },
    { id: "cam", name: "Cam & dowel connector set", unit: "pcs", price: 4 },
    { id: "bin", name: "Pull-out waste bin", unit: "pcs", price: 900 },
    { id: "cargo", name: "Pull-out cargo basket", unit: "pcs", price: 2500 }]
};

// ------------------------------------------------------------ parsing
const NAME = /\b([A-Z]{1,3}[-_ ]?\d{1,3}[A-Z]?)\b/;
const SIZE3 = /(\d{2,4})\s*[xX×*]\s*(\d{2,4})(?:\s*[xX×*]\s*(\d{2,4}))?/;
const LAB = { W: /W\s*[:=]?\s*(\d{2,4})/i, H: /H\s*[:=]?\s*(\d{2,4})/i, D: /D\s*[:=]?\s*(\d{2,4})/i };
const LABW = { W: /(?:width|wid)\s*[:=]?\s*(\d{2,4})/i, H: /(?:height|hgt)\s*[:=]?\s*(\d{2,4})/i, D: /(?:depth|dep)\s*[:=]?\s*(\d{2,4})/i };
const NUMTOK = /^(\d{2,4})(?:\s?mm)?$/i;
const guessType = t => /wall|upper|hanging|overhead/i.test(t) ? "wall" : /tall|column|pantry|larder|tower|oven housing/i.test(t) ? "tall" : "base";
function countOf(t, words) {
  const m = t.match(new RegExp("(\\d+)\\s*[-x ]?\\s*(?:" + words + ")", "i"));
  if (m) return +m[1];
  return new RegExp(words, "i").test(t) ? 1 : 0;
}
const DEF_D = { base: 560, wall: 320, tall: 560 }, DEF_H = { base: 720, wall: 720, tall: 2100 };

function bestTriple(vals) {
  const n = Math.min(3, vals.length);
  let best = null, bs = -1;
  const perms = (arr, k) => k === 0 ? [[]] : arr.flatMap((v, i) => perms(arr.filter((_, j) => j !== i), k - 1).map(p => [v, ...p]));
  for (const p of perms(vals, n)) {
    const [w, h] = p, d = n === 3 ? p[2] : null;
    let sc = 0;
    if (w >= 150 && w <= 1200) sc++;
    if ([150, 200, 300, 400, 450, 500, 600, 700, 800, 900, 1000, 1200].includes(w)) sc++;
    if (h >= 300 && h <= 2400) sc++;
    if ([350, 360, 700, 720, 780, 870, 900, 2000, 2100, 2200].includes(h)) sc++;
    if (h >= w) sc += .5;
    if (d !== null) {
      if (d >= 250 && d <= 650) sc += 2;
      if ([320, 350, 560, 580, 600].includes(d)) sc++;
      if (d > h || d > 650) sc -= 2;
    }
    if (sc > bs) { best = [w, h, d]; bs = sc; }
  }
  return best;
}

function parseUnlabeled(words, page, startCount, single) {
  const nums = [];
  for (const w of words) { const m = NUMTOK.exec(w.t.trim()); if (m) { const v = +m[1]; if (v >= 100 && v <= 3000) nums.push({ w, v }); } }
  let clusters = [];
  for (const { w, v } of nums) {
    const cx = (w.x0 + w.x1) / 2, cy = (w.y0 + w.y1) / 2;
    const merged = { pts: [[cx, cy, v]] };
    clusters = clusters.filter(c => {
      if (c.pts.some(([x, y]) => Math.abs(cx - x) < 90 && Math.abs(cy - y) < 45)) { merged.pts.push(...c.pts); return false; }
      return true;
    });
    clusters.push(merged);
  }
  if (single && nums.length) clusters = [{ pts: nums.map(({ w, v }) => [(w.x0 + w.x1) / 2, (w.y0 + w.y1) / 2, v]) }];
  const units = [];
  clusters.sort((a, b) => Math.min(...a.pts.map(p => p[1])) - Math.min(...b.pts.map(p => p[1])) || Math.min(...a.pts.map(p => p[0])) - Math.min(...b.pts.map(p => p[0])));
  for (const c of clusters) {
    const vals = [];
    [...c.pts].sort((a, b) => Math.round(a[1] / 10) - Math.round(b[1] / 10) || a[0] - b[0]).forEach(p => { if (!vals.includes(p[2])) vals.push(p[2]); });
    if (vals.length < 2 || vals.length > 8) continue;
    let [w, h, d] = bestTriple(vals);
    const xs = c.pts.map(p => p[0]), ys = c.pts.map(p => p[1]);
    const x0 = Math.min(...xs) - 80, x1 = Math.max(...xs) + 80, y0 = Math.min(...ys) - 40, y1 = Math.max(...ys) + 40;
    const ctx = words.filter(q => q.x0 >= x0 && q.x0 <= x1 && q.y0 >= y0 && q.y0 <= y1).map(q => q.t).join(" ");
    const nm = NAME.exec(ctx);
    let kind = guessType(ctx);
    if (h > 1200) kind = "tall";
    units.push({
      name: nm ? nm[1] : "Unit " + (startCount + units.length + 1), type: kind, w, h, d: d || DEF_D[kind],
      doors: countOf(ctx, "doors?"), drawers: countOf(ctx, "drawers?"), shelves: countOf(ctx, "shel(?:f|ves)"), page,
      source: "numbers found (no labels): " + vals.join(", ") + "  -> W/H/D guessed, please verify"
    });
  }
  return units;
}

function groupLines(words) {
  const rows = [];
  [...words].sort((a, b) => a.y0 - b.y0 || a.x0 - b.x0).forEach(w => {
    const r = rows.find(r => Math.abs(r.y - w.y0) < 5);
    if (r) r.ws.push(w); else rows.push({ y: w.y0, ws: [w] });
  });
  return rows.sort((a, b) => a.y - b.y).map(r => r.ws.sort((a, b) => a.x0 - b.x0).map(w => w.t).join(" "));
}

function parseLabeled(lines, page, startCount) {
  const units = [];
  lines.forEach((line, i) => {
    let w, h, d;
    const m = SIZE3.exec(line);
    const lab = {};
    for (const k of "WHD") lab[k] = LAB[k].exec(line) || LABW[k].exec(line);
    if (m && m[3]) { w = +m[1]; h = +m[2]; d = +m[3]; }
    else if (Object.values(lab).filter(Boolean).length >= 2) { w = lab.W ? +lab.W[1] : null; h = lab.H ? +lab.H[1] : null; d = lab.D ? +lab.D[1] : null; }
    else return;
    let ctx = line;
    if (!NAME.test(ctx) || !/door|drawer|shel|wall|tall|base/i.test(ctx))
      for (const j of [i - 1, i + 1]) if (j >= 0 && j < lines.length && !SIZE3.test(lines[j]) && lines[j].length < 80) ctx += " " + lines[j];
    const nm = NAME.exec(ctx), kind = guessType(ctx);
    units.push({
      name: nm ? nm[1] : "Unit " + (startCount + units.length + 1), type: kind, w: w || 600, h: h || DEF_H[kind], d: d || DEF_D[kind],
      doors: countOf(ctx, "doors?"), drawers: countOf(ctx, "drawers?"), shelves: countOf(ctx, "shel(?:f|ves)"), page, source: line
    });
  });
  return units;
}

async function readPdf(file) {
  pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/build/pdf.worker.min.js";
  const pdf = await pdfjsLib.getDocument({ data: await file.arrayBuffer() }).promise;
  const pages = [], units = [], text = [];
  for (let n = 1; n <= pdf.numPages; n++) {
    const page = await pdf.getPage(n);
    const vp = page.getViewport({ scale: 1.5 });
    const cv = document.createElement("canvas"); cv.width = vp.width; cv.height = vp.height;
    await page.render({ canvasContext: cv.getContext("2d"), viewport: vp }).promise;
    pages.push(cv.toDataURL("image/jpeg", .8));
    const tc = await page.getTextContent();
    const words = [];
    for (const it of tc.items) {
      const toks = it.str.split(/\s+/).filter(Boolean);
      const x = it.transform[4], y = -it.transform[5], wd = it.width || 0, step = wd / Math.max(toks.length, 1);
      toks.forEach((t, i) => words.push({ x0: x + i * step, x1: x + (i + 1) * step, y0: y - 8, y1: y, t }));
    }
    const lines = groupLines(words);
    text.push(lines);
    let found = parseLabeled(lines, n, units.length);
    if (!found.length) found = parseUnlabeled(words, n, units.length, false);
    units.push(...found);
  }
  return { pages, units, text, ocrNeeded: units.length === 0 && text.every(t => t.length === 0) };
}

async function readImage(file) {
  const url = URL.createObjectURL(file);
  const res = await Tesseract.recognize(url, "eng");
  const k = 600 / (res.data.imageWidth || res.data.words.length && 600 || 600);
  const words = res.data.words.map(w => ({ x0: w.bbox.x0, x1: w.bbox.x1, y0: w.bbox.y0, y1: w.bbox.y1, t: w.text }));
  const units = parseUnlabeled(words, 1, 0, true);
  return { pages: [url], units, text: [groupLines(words)] };
}

// ------------------------------------------------------------ calculation
function calcUnit(u, p) {
  const M = Object.fromEntries(p.materials.map(m => [m.id, m])), A = Object.fromEntries(p.accessories.map(m => [m.id, m]));
  const waste = 1 + (p.settings.waste_pct || 0) / 100;
  const t = +u.thickness || 18, w = +u.w, h = +u.h, d = +u.d, typ = u.type || "base";
  const plinth = +(u.plinth ?? (typ === "wall" ? 0 : 100));
  const doors = +u.doors || 0, drawers = +u.drawers || 0, shelves = +u.shelves || 0;
  const bh = h - plinth, panels = [];
  const add = (name, L, W, qty, mat, edge) => { if (qty > 0) panels.push({ name, l: Math.round(L), w: Math.round(W), qty, mat, edge }); };
  add("Side panel", bh, d, 2, "carcass", bh);
  add("Bottom", w - 2 * t, d, 1, "carcass", w - 2 * t);
  if (typ === "base") add("Top stretcher", w - 2 * t, 100, 2, "carcass", w - 2 * t); else add("Top", w - 2 * t, d, 1, "carcass", w - 2 * t);
  add("Shelf", w - 2 * t, d - 20, shelves, "carcass", w - 2 * t);
  if (u.back !== false) add("Back panel", w - 4, bh - 4, 1, "back", 0);
  if (drawers) {
    add("Drawer box side", d - 50, 150, drawers * 2, "carcass", 0);
    add("Drawer box front/back", w - 2 * t - 50, 150, drawers * 2, "carcass", 0);
    add("Drawer box bottom", w - 2 * t - 50, d - 60, drawers, "back", 0);
  }
  const dh = doors ? +(u.drawer_front_h || 200) : (h - plinth - 4) / Math.max(drawers, 1);
  if (drawers) add("Drawer front", w - 4, dh, drawers, "door", 2 * (w - 4 + dh));
  if (doors) {
    const dhh = bh - (drawers ? drawers * dh : 0) - 4, dw = (w - 4) / doors;
    add("Door", dhh, dw, doors, "door", 2 * (dhh + dw));
  }
  const sel = { carcass: u.carcass_mat || "carcass_18", back: u.back_mat || "back_8", door: u.door_mat || "door_hpl" };
  const lines = [], area = { carcass: 0, back: 0, door: 0 };
  let edgeLen = 0;
  for (const pn of panels) {
    pn.area = pn.l * pn.w * pn.qty / 1e6; area[pn.mat] += pn.area; edgeLen += pn.edge * pn.qty / 1000;
    pn.material = M[sel[pn.mat]]?.name || "?";
  }
  const ml = (m, q) => ({ kind: "Material", id: m.id, name: m.name, unit: m.unit, qty: q, price: m.price, total: +(q * m.price).toFixed(2) });
  for (const k in area) { const m = M[sel[k]]; if (m && area[k]) lines.push(ml(m, +(area[k] * waste).toFixed(3))); }
  const em = M[u.edge_mat || "edge_2"];
  if (em && edgeLen) lines.push(ml(em, +(edgeLen * waste).toFixed(2)));
  if (u.countertop && M[u.countertop] && typ === "base") lines.push(ml(M[u.countertop], +(w / 1000).toFixed(3)));
  const bhh = h - plinth;
  const auto = {
    hinge: doors * (bhh <= 900 ? 2 : bhh <= 1600 ? 3 : 4), slide: drawers, handle: doors + drawers,
    leg: (typ === "base" || typ === "tall") && plinth ? 4 : 0, shelfpin: 4 * shelves, hanger: typ === "wall" ? 2 : 0, cam: 12 + 4 * shelves
  };
  const ov = u.acc || {};
  for (const id of new Set([...Object.keys(auto), ...Object.keys(ov)])) {
    const a = A[id]; if (!a) continue;
    const q = (ov[id] === undefined || ov[id] === "") ? (auto[id] || 0) : +ov[id];
    if (q) lines.push({ kind: "Accessory", id, name: a.name, unit: a.unit, qty: q, price: a.price, total: +(q * a.price).toFixed(2) });
  }
  return { panels, lines, auto_acc: auto, unit_cost: +lines.reduce((s, l) => s + l.total, 0).toFixed(2) };
}

function calcProject(S) {
  const p = S.prices, s = p.settings, res = [], totals = {};
  let mat = 0;
  for (const u of S.units) {
    const r = calcUnit(u, p), q = +u.qty || 1;
    r.qty = q; r.line_total = +(r.unit_cost * q).toFixed(2); mat += r.line_total;
    for (const l of r.lines) { const t = totals[l.kind + l.id] ||= { ...l, qty: 0, total: 0 }; t.qty += l.qty * q; t.total += l.total * q; }
    res.push(r);
  }
  const labor = (s.labor_per_unit || 0) * S.units.reduce((a, u) => a + (+u.qty || 1), 0);
  const cost = mat + labor, markup = cost * (s.markup_pct || 0) / 100, sub = cost + markup, vat = sub * (s.vat_pct || 0) / 100;
  return { units: res, bom: Object.values(totals), summary: { materials: mat, labor, cost, markup, subtotal: sub, vat, grand: sub + vat } };
}

// ------------------------------------------------------------ Excel export
async function buildExcel(S, r) {
  const s = S.prices.settings, cur = S.prices.currency || "EGP";
  const wb = new ExcelJS.Workbook();
  const head = (ws, row) => { ws.getRow(row).eachCell(c => { c.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF1F3864" } }; c.font = { bold: true, color: { argb: "FFFFFFFF" } }; c.alignment = { horizontal: "center", wrapText: true }; }); };
  const ws = wb.addWorksheet("Quotation");
  ws.getCell("A1").value = s.company || "Quotation"; ws.getCell("A1").font = { bold: true, size: 16 };
  ws.getCell("A2").value = `Project: ${s.project || ""}    Client: ${s.client || ""}`;
  ws.getCell("A3").value = `Currency: ${cur}`;
  ws.getRow(5).values = ["#", "Unit", "Type", "W (mm)", "H (mm)", "D (mm)", "Doors", "Drawers", "Shelves", "Qty", `Unit price (${cur})`, `Total (${cur})`]; head(ws, 5);
  let row = 6; const first = row, mk = 1 + (s.markup_pct || 0) / 100, lb = s.labor_per_unit || 0;
  S.units.forEach((u, i) => {
    const c = r.units[i];
    ws.getRow(row).values = [i + 1, u.name, u.type, u.w, u.h, u.d, u.doors || 0, u.drawers || 0, u.shelves || 0, c.qty, +((c.unit_cost + lb) * mk).toFixed(2), { formula: `J${row}*K${row}` }];
    ws.getCell(`K${row}`).numFmt = ws.getCell(`L${row}`).numFmt = "#,##0.00"; row++;
  });
  const last = row - 1; row++;
  const sub = row;
  ws.getCell(`K${row}`).value = "Subtotal"; ws.getCell(`L${row}`).value = { formula: `SUM(L${first}:L${last})` }; row++;
  ws.getCell(`K${row}`).value = `VAT ${s.vat_pct || 0}%`; ws.getCell(`L${row}`).value = { formula: `L${sub}*${s.vat_pct || 0}/100` }; row++;
  ws.getCell(`K${row}`).value = "GRAND TOTAL"; ws.getCell(`L${row}`).value = { formula: `L${sub}+L${sub + 1}` };
  ws.getCell(`K${row}`).font = ws.getCell(`L${row}`).font = { bold: true, size: 12 };
  for (let i = sub; i <= row; i++) ws.getCell(`L${i}`).numFmt = "#,##0.00";
  [5, 24, 8, 9, 9, 9, 8, 9, 9, 6, 16, 16].forEach((w, i) => ws.getColumn(i + 1).width = w);

  const w2 = wb.addWorksheet("Cut list");
  w2.getRow(1).values = ["Unit", "Part", "Length", "Width", "Qty per unit", "Unit qty", "Total pcs", "Material"]; head(w2, 1);
  S.units.forEach((u, i) => r.units[i].panels.forEach(p => w2.addRow([u.name, p.name, p.l, p.w, p.qty, r.units[i].qty, p.qty * r.units[i].qty, p.material])));
  [22, 24, 9, 9, 12, 9, 10, 40].forEach((w, i) => w2.getColumn(i + 1).width = w);

  const w3 = wb.addWorksheet("Materials & Accessories");
  w3.getRow(1).values = ["Type", "Item", "Unit", "Qty", `Price (${cur})`, `Total (${cur})`]; head(w3, 1);
  const bom = [...r.bom].sort((a, b) => a.kind.localeCompare(b.kind) || a.name.localeCompare(b.name));
  bom.forEach((l, i) => { const n = i + 2; w3.getRow(n).values = [l.kind, l.name, l.unit, +l.qty.toFixed(3), l.price, { formula: `D${n}*E${n}` }]; w3.getCell(`F${n}`).numFmt = "#,##0.00"; });
  const e = bom.length + 3; w3.getCell(`E${e}`).value = "Cost total"; w3.getCell(`F${e}`).value = { formula: `SUM(F2:F${bom.length + 1})` }; w3.getCell(`F${e}`).numFmt = "#,##0.00";
  [12, 42, 8, 10, 12, 14].forEach((w, i) => w3.getColumn(i + 1).width = w);

  const w4 = wb.addWorksheet("Cost summary"), m = r.summary;
  [["Materials & accessories", m.materials], ["Labor", m.labor], ["Total cost", m.cost], [`Markup ${s.markup_pct}%`, m.markup], ["Subtotal", m.subtotal], [`VAT ${s.vat_pct}%`, m.vat], ["Grand total", m.grand]]
    .forEach(([k, v], i) => { w4.getCell(i + 1, 1).value = k; w4.getCell(i + 1, 2).value = +v.toFixed(2); w4.getCell(i + 1, 2).numFmt = "#,##0.00"; });
  w4.getColumn(1).width = 30; w4.getColumn(2).width = 16;
  return wb.xlsx.writeBuffer();
}
