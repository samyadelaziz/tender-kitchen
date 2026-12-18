import io, json, os, re, shutil, uuid
from math import ceil
import fitz  # PyMuPDF
from flask import Flask, jsonify, request, send_file, send_from_directory
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BASE = os.path.dirname(os.path.abspath(__file__))
UPLOADS = os.path.join(BASE, "uploads")
PRICES = os.path.join(BASE, "prices.json")
DEFAULT = os.path.join(BASE, "prices.default.json")
app = Flask(__name__, static_folder="static", static_url_path="/static")
os.makedirs(UPLOADS, exist_ok=True)


def load_prices():
    if not os.path.exists(PRICES):
        shutil.copy(DEFAULT, PRICES)
    with open(PRICES, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- PDF parsing
SIZE3 = re.compile(r"(\d{2,4})\s*[xX×*]\s*(\d{2,4})(?:\s*[xX×*]\s*(\d{2,4}))?")
LABEL = {k: re.compile(k + r"\s*[:=]?\s*(\d{2,4})", re.I) for k in "WHD"}
LABEL_WORD = {
    "w": re.compile(r"(?:width|wid)\s*[:=]?\s*(\d{2,4})", re.I),
    "h": re.compile(r"(?:height|hgt)\s*[:=]?\s*(\d{2,4})", re.I),
    "d": re.compile(r"(?:depth|dep)\s*[:=]?\s*(\d{2,4})", re.I),
}
NAME = re.compile(r"\b([A-Z]{1,3}[-_ ]?\d{1,3}[A-Z]?)\b")


def guess_type(text):
    t = text.lower()
    if re.search(r"wall|upper|hanging|overhead", t):
        return "wall"
    if re.search(r"tall|column|pantry|larder|tower|oven housing", t):
        return "tall"
    return "base"


def count_of(text, words):
    m = re.search(r"(\d+)\s*[-x ]?\s*(?:" + words + r")", text, re.I)
    if m:
        return int(m.group(1))
    return 1 if re.search(words, text, re.I) else 0


NUMTOK = re.compile(r"^(\d{2,4})(?:\s?mm)?$", re.I)


def best_triple(vals):
    """Pick the most plausible (w, h, d) for unlabeled numbers using typical cabinet ranges."""
    from itertools import permutations
    best, bs = None, -1
    n = min(3, len(vals))
    for perm in permutations(vals, n):
        w, h = perm[0], perm[1]
        d = perm[2] if n == 3 else None
        sc = 0
        if 150 <= w <= 1200: sc += 1
        if w in (150, 200, 300, 400, 450, 500, 600, 700, 800, 900, 1000, 1200): sc += 1
        if 300 <= h <= 2400: sc += 1
        if h in (350, 360, 700, 720, 780, 870, 900, 2000, 2100, 2200): sc += 1
        if h >= w: sc += 0.5
        if d is not None:
            if 250 <= d <= 650: sc += 2
            if d in (320, 350, 560, 580, 600): sc += 1
            if d > h or d > 650: sc -= 2
        if sc > bs:
            best, bs = (w, h, d), sc
    return best


def parse_unlabeled(page, pno, start_count, words=None, single=False):
    """Find dimension numbers without W/H/D labels: cluster nearby numeric tokens spatially."""
    if words is None:
        words = page.get_text("words")  # x0,y0,x1,y1,text,...
    nums = [(w, int(NUMTOK.match(w[4].strip()).group(1))) for w in words if NUMTOK.match(w[4].strip())]
    nums = [(w, v) for w, v in nums if 100 <= v <= 3000]
    clusters = []
    for w, v in nums:
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        hit = [c for c in clusters if any(abs(cx - x) < 90 and abs(cy - y) < 45 for x, y, _ in c["pts"])]
        merged = {"pts": [(cx, cy, v)]}
        for c in hit:
            merged["pts"] += c["pts"]
            clusters.remove(c)
        clusters.append(merged)
    if single and nums:
        clusters = [{"pts": [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2, v) for w, v in nums]}]
    units = []
    for c in sorted(clusters, key=lambda c: (min(p[1] for p in c["pts"]), min(p[0] for p in c["pts"]))):
        vals = []
        for _, _, v in sorted(c["pts"], key=lambda p: (round(p[1] / 10), p[0])):
            if v not in vals:
                vals.append(v)
        if len(vals) < 2 or len(vals) > 8:
            continue
        w, h, d = best_triple(vals)
        x0, x1 = min(p[0] for p in c["pts"]) - 80, max(p[0] for p in c["pts"]) + 80
        y0, y1 = min(p[1] for p in c["pts"]) - 40, max(p[1] for p in c["pts"]) + 40
        ctx = " ".join(wd[4] for wd in words if x0 <= wd[0] <= x1 and y0 <= wd[1] <= y1)
        nm = NAME.search(ctx)
        kind = guess_type(ctx)
        if h > 1200: kind = "tall"
        units.append({
            "name": nm.group(1) if nm else f"Unit {start_count + len(units) + 1}",
            "type": kind, "w": w, "h": h,
            "d": d or {"base": 560, "wall": 320, "tall": 560}[kind],
            "doors": count_of(ctx, r"doors?"), "drawers": count_of(ctx, r"drawers?"),
            "shelves": count_of(ctx, r"shel(?:f|ves)"), "page": pno + 1,
            "source": "numbers found (no labels): " + ", ".join(map(str, vals)) + "  -> W/H/D guessed, please verify",
        })
    return units


def parse_pdf(path):
    doc = fitz.open(path)
    out, units, raw = [], [], []
    for pno, page in enumerate(doc):
        img = f"{os.path.splitext(os.path.basename(path))[0]}_p{pno + 1}.png"
        page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5)).save(os.path.join(UPLOADS, img))
        out.append(img)
        text = page.get_text("text")
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        raw.append(lines)
        # (labeled parsing below; unlabeled fallback after)
        found_before = len(units)
        for i, line in enumerate(lines):
            w = h = d = None
            m = SIZE3.search(line)
            lab = {k: LABEL[k].search(line) for k in "WHD"}
            for k, rx in LABEL_WORD.items():
                if not lab[k.upper()]:
                    lab[k.upper()] = rx.search(line)
            if m and m.group(3):
                a, b, c = int(m.group(1)), int(m.group(2)), int(m.group(3))
                w, h, d = a, b, c  # convention W x H x D
            elif sum(1 for v in lab.values() if v) >= 2:
                w, h, d = [int(lab[k].group(1)) if lab[k] else None for k in "WHD"]
            else:
                continue
            ctx = line
            if not NAME.search(ctx) or not re.search(r"door|drawer|shel|wall|tall|base", ctx, re.I):
                # description may be on the neighbouring line (only if that line has no size of its own)
                for j in (i - 1, i + 1):
                    if 0 <= j < len(lines) and not SIZE3.search(lines[j]) and len(lines[j]) < 80:
                        ctx += " " + lines[j]
            nm = NAME.search(ctx)
            kind = guess_type(ctx)
            units.append({
                "name": (nm.group(1) if nm else f"Unit {len(units) + 1}"),
                "type": kind,
                "w": w or 600,
                "h": h or {"base": 720, "wall": 720, "tall": 2100}[kind],
                "d": d or {"base": 560, "wall": 320, "tall": 560}[kind],
                "doors": count_of(ctx, r"doors?"),
                "drawers": count_of(ctx, r"drawers?"),
                "shelves": count_of(ctx, r"shel(?:f|ves)"),
                "page": pno + 1,
                "source": line,
            })
        if len(units) == found_before:
            units.extend(parse_unlabeled(page, pno, len(units)))
    return out, units, raw


# ---------------------------------------------------------------- calculation
def mats_map(p, key):
    return {m["id"]: m for m in p[key]}


def calc_unit(u, p):
    M, A = mats_map(p, "materials"), mats_map(p, "accessories")
    waste = 1 + p["settings"].get("waste_pct", 0) / 100.0
    t = float(u.get("thickness", 18))
    w, h, d = float(u["w"]), float(u["h"]), float(u["d"])
    typ = u.get("type", "base")
    plinth = float(u.get("plinth", 100 if typ in ("base", "tall") else 0))
    doors, drawers, shelves = int(u.get("doors", 0)), int(u.get("drawers", 0)), int(u.get("shelves", 0))
    bh = h - plinth
    panels = []  # name, L, W, qty, material key, edge length per piece (mm)

    def add(name, L, W, qty, mat, edge):
        if qty > 0:
            panels.append({"name": name, "l": round(L), "w": round(W), "qty": qty, "mat": mat, "edge": edge})

    add("Side panel", bh, d, 2, "carcass", bh)
    add("Bottom", w - 2 * t, d, 1, "carcass", w - 2 * t)
    if typ == "base":
        add("Top stretcher", w - 2 * t, 100, 2, "carcass", w - 2 * t)
    else:
        add("Top", w - 2 * t, d, 1, "carcass", w - 2 * t)
    add("Shelf", w - 2 * t, d - 20, shelves, "carcass", w - 2 * t)
    if u.get("back", True):
        add("Back panel", w - 4, bh - 4, 1, "back", 0)
    if drawers:
        add("Drawer box side", d - 50, 150, drawers * 2, "carcass", 0)
        add("Drawer box front/back", w - 2 * t - 50, 150, drawers * 2, "carcass", 0)
        add("Drawer box bottom", w - 2 * t - 50, d - 60, drawers, "back", 0)
    dh = float(u.get("drawer_front_h", 200)) if doors else (h - plinth - 4) / max(drawers, 1)
    if drawers:
        add("Drawer front", w - 4, dh, drawers, "door", 2 * (w - 4 + dh))
    if doors:
        door_h = (h - plinth) - (drawers * dh if drawers else 0) - 4
        door_w = (w - 4) / doors
        add("Door", door_h, door_w, doors, "door", 2 * (door_h + door_w))
    sel = {"carcass": u.get("carcass_mat", "carcass_18"), "back": u.get("back_mat", "back_8"),
           "door": u.get("door_mat", "door_hpl")}
    edge_id = u.get("edge_mat", "edge_2")
    lines, area = [], {"carcass": 0, "back": 0, "door": 0}
    edge_len = 0.0
    for pn in panels:
        pn["area"] = pn["l"] * pn["w"] * pn["qty"] / 1e6
        area[pn["mat"]] += pn["area"]
        edge_len += pn["edge"] * pn["qty"] / 1000
        pn["material"] = M.get(sel[pn["mat"]], {}).get("name", "?")
    for k, a in area.items():
        m = M.get(sel[k])
        if m and a:
            q = round(a * waste, 3)
            lines.append({"kind": "Material", "id": m["id"], "name": m["name"], "unit": m["unit"], "qty": q,
                          "price": m["price"], "total": round(q * m["price"], 2)})
    m = M.get(edge_id)
    if m and edge_len:
        q = round(edge_len * waste, 2)
        lines.append({"kind": "Material", "id": m["id"], "name": m["name"], "unit": m["unit"], "qty": q,
                      "price": m["price"], "total": round(q * m["price"], 2)})
    top = u.get("countertop")
    if top and top in M and typ == "base":
        m = M[top]
        q = round(w / 1000, 3)
        lines.append({"kind": "Material", "id": m["id"], "name": m["name"], "unit": m["unit"], "qty": q,
                      "price": m["price"], "total": round(q * m["price"], 2)})
    # accessories
    n = doors + drawers
    auto = {
        "hinge": doors * (2 if (h - plinth) <= 900 else 3 if (h - plinth) <= 1600 else 4),
        "slide": drawers,
        "handle": n,
        "leg": 4 if typ in ("base", "tall") and plinth else 0,
        "shelfpin": 4 * shelves,
        "hanger": 2 if typ == "wall" else 0,
        "cam": 12 + 4 * shelves,
    }
    override = u.get("acc", {}) or {}
    for aid in sorted(set(auto) | set(override)):
        a = A.get(aid)
        if not a:
            continue
        q = override.get(aid)
        q = auto.get(aid, 0) if q in (None, "") else float(q)
        if q:
            lines.append({"kind": "Accessory", "id": aid, "name": a["name"], "unit": a["unit"], "qty": q,
                          "price": a["price"], "total": round(q * a["price"], 2)})
    unit_cost = round(sum(l["total"] for l in lines), 2)
    return {"panels": panels, "lines": lines, "auto_acc": auto, "unit_cost": unit_cost}


def calc_project(data):
    p = data["prices"]
    s = p["settings"]
    res, mat_cost = [], 0.0
    totals = {}
    for u in data["units"]:
        r = calc_unit(u, p)
        qty = int(u.get("qty", 1))
        r["qty"] = qty
        r["line_total"] = round(r["unit_cost"] * qty, 2)
        mat_cost += r["line_total"]
        for l in r["lines"]:
            k = (l["kind"], l["id"])
            t = totals.setdefault(k, {**l, "qty": 0, "total": 0})
            t["qty"] += l["qty"] * qty
            t["total"] += l["total"] * qty
        res.append(r)
    labor = s.get("labor_per_unit", 0) * sum(int(u.get("qty", 1)) for u in data["units"])
    cost = mat_cost + labor
    markup = cost * s.get("markup_pct", 0) / 100
    sub = cost + markup
    vat = sub * s.get("vat_pct", 0) / 100
    return {"units": res, "bom": list(totals.values()),
            "summary": {"materials": round(mat_cost, 2), "labor": round(labor, 2), "cost": round(cost, 2),
                        "markup": round(markup, 2), "subtotal": round(sub, 2), "vat": round(vat, 2),
                        "grand": round(sub + vat, 2)}}


# ---------------------------------------------------------------- routes
@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/uploads/<path:f>")
def up(f):
    return send_from_directory(UPLOADS, f)


@app.route("/api/prices", methods=["GET", "POST"])
def prices():
    if request.method == "POST":
        with open(PRICES, "w", encoding="utf-8") as f:
            json.dump(request.json, f, indent=2, ensure_ascii=False)
    return jsonify(load_prices())


_ocr = None


def parse_image(path):
    """OCR an image (PNG/JPG) and treat recognised numbers like PDF words."""
    global _ocr
    from rapidocr import RapidOCR
    _ocr = _ocr or RapidOCR()
    res = _ocr(path)
    words, lines = [], []
    for box, txt in zip(res.boxes if res.boxes is not None else [], res.txts or []):
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        lines.append(txt)
        toks = txt.split()
        # split box evenly between tokens so '300 mm' -> '300' + 'mm'
        x0, x1 = min(xs), max(xs)
        step = (x1 - x0) / max(len(toks), 1)
        for i, t in enumerate(toks):
            words.append((x0 + i * step, min(ys), x0 + (i + 1) * step, max(ys), t))
    # distances in image pixels: scale clustering by image size relative to a ~600pt page
    from PIL import Image
    W = Image.open(path).size[0]
    k = 600.0 / W
    words = [(a * k, b * k, c * k, d * k, t) for a, b, c, d, t in words]
    return words, lines


@app.route("/api/upload", methods=["POST"])
def upload():
    f = request.files["file"]
    ext = os.path.splitext(f.filename)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
        name = uuid.uuid4().hex[:8] + ext
        path = os.path.join(UPLOADS, name)
        f.save(path)
        try:
            words, lines = parse_image(path)
        except ImportError:
            return jsonify({"error": "Image OCR is not installed on this server. Upload a PDF or add units manually."}), 400
        units = parse_unlabeled(None, 0, 0, words, single=True)
        return jsonify({"pages": [name], "units": units, "text": [lines]})
    path = os.path.join(UPLOADS, uuid.uuid4().hex[:8] + ".pdf")
    f.save(path)
    pages, units, raw = parse_pdf(path)
    return jsonify({"pages": pages, "units": units, "text": raw})


@app.route("/api/calc", methods=["POST"])
def calc():
    return jsonify(calc_project(request.json))


@app.route("/api/export", methods=["POST"])
def export():
    data = request.json
    r = calc_project(data)
    s = data["prices"]["settings"]
    cur = data["prices"].get("currency", "EGP")
    wb = Workbook()
    hdr_fill = PatternFill("solid", fgColor="1F3864")
    hdr_font = Font(bold=True, color="FFFFFF")
    thin = Side(style="thin", color="999999")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    money = '#,##0.00'

    def header(ws, row, cols):
        for i, c in enumerate(cols, 1):
            x = ws.cell(row=row, column=i, value=c)
            x.fill, x.font, x.border = hdr_fill, hdr_font, box
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws = wb.active
    ws.title = "Quotation"
    ws["A1"] = s.get("company", "Quotation")
    ws["A1"].font = Font(bold=True, size=16)
    ws["A2"] = f"Project: {s.get('project', '')}    Client: {s.get('client', '')}"
    ws["A3"] = f"Currency: {cur}"
    header(ws, 5, ["#", "Unit", "Type", "W (mm)", "H (mm)", "D (mm)", "Doors", "Drawers", "Shelves", "Qty",
                   f"Unit price ({cur})", f"Total ({cur})"])
    row = 6
    first = row
    labor = s.get("labor_per_unit", 0)
    markup = 1 + s.get("markup_pct", 0) / 100
    for i, (u, c) in enumerate(zip(data["units"], r["units"]), 1):
        unit_price = round((c["unit_cost"] + labor) * markup, 2)
        vals = [i, u["name"], u["type"], u["w"], u["h"], u["d"], u.get("doors", 0), u.get("drawers", 0),
                u.get("shelves", 0), c["qty"], unit_price, None]
        for j, v in enumerate(vals, 1):
            x = ws.cell(row=row, column=j, value=v)
            x.border = box
        ws.cell(row=row, column=12, value=f"=J{row}*K{row}").border = box
        ws.cell(row=row, column=11).number_format = money
        ws.cell(row=row, column=12).number_format = money
        row += 1
    last = row - 1
    row += 1
    ws.cell(row=row, column=11, value="Subtotal").font = Font(bold=True)
    ws.cell(row=row, column=12, value=f"=SUM(L{first}:L{last})")
    sub = row
    row += 1
    ws.cell(row=row, column=11, value=f"VAT {s.get('vat_pct', 0)}%")
    ws.cell(row=row, column=12, value=f"=L{sub}*{s.get('vat_pct', 0)}/100")
    row += 1
    ws.cell(row=row, column=11, value="GRAND TOTAL").font = Font(bold=True, size=12)
    g = ws.cell(row=row, column=12, value=f"=L{sub}+L{sub + 1}")
    g.font = Font(bold=True, size=12)
    for rr in range(sub, row + 1):
        ws.cell(row=rr, column=12).number_format = money
    for i, wdt in enumerate([5, 24, 8, 9, 9, 9, 8, 9, 9, 6, 16, 16], 1):
        ws.column_dimensions[get_column_letter(i)].width = wdt

    ws2 = wb.create_sheet("Cut list")
    header(ws2, 1, ["Unit", "Part", "Length", "Width", "Qty per unit", "Unit qty", "Total pcs", "Material"])
    rr = 2
    for u, c in zip(data["units"], r["units"]):
        for pn in c["panels"]:
            for j, v in enumerate([u["name"], pn["name"], pn["l"], pn["w"], pn["qty"], c["qty"],
                                   pn["qty"] * c["qty"], pn["material"]], 1):
                ws2.cell(row=rr, column=j, value=v)
            rr += 1
    for i, wdt in enumerate([22, 24, 9, 9, 12, 9, 10, 40], 1):
        ws2.column_dimensions[get_column_letter(i)].width = wdt

    ws3 = wb.create_sheet("Materials & Accessories")
    header(ws3, 1, ["Type", "Item", "Unit", "Qty", f"Price ({cur})", f"Total ({cur})"])
    rr = 2
    for l in sorted(r["bom"], key=lambda x: (x["kind"], x["name"])):
        for j, v in enumerate([l["kind"], l["name"], l["unit"], round(l["qty"], 3), l["price"]], 1):
            ws3.cell(row=rr, column=j, value=v)
        ws3.cell(row=rr, column=6, value=f"=D{rr}*E{rr}").number_format = money
        rr += 1
    ws3.cell(row=rr + 1, column=5, value="Cost total").font = Font(bold=True)
    ws3.cell(row=rr + 1, column=6, value=f"=SUM(F2:F{rr - 1})").number_format = money
    for i, wdt in enumerate([12, 42, 8, 10, 12, 14], 1):
        ws3.column_dimensions[get_column_letter(i)].width = wdt

    ws4 = wb.create_sheet("Cost summary")
    sm = r["summary"]
    for i, (k, v) in enumerate([("Materials & accessories", sm["materials"]), ("Labor", sm["labor"]),
                                ("Total cost", sm["cost"]), (f"Markup {s.get('markup_pct', 0)}%", sm["markup"]),
                                ("Subtotal", sm["subtotal"]), (f"VAT {s.get('vat_pct', 0)}%", sm["vat"]),
                                ("Grand total", sm["grand"])], 1):
        ws4.cell(row=i, column=1, value=k)
        ws4.cell(row=i, column=2, value=v).number_format = money
    ws4.column_dimensions["A"].width = 30
    ws4.column_dimensions["B"].width = 16

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return send_file(bio, as_attachment=True, download_name="Kitchen_Quotation.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


if __name__ == "__main__":
    os.makedirs(UPLOADS, exist_ok=True)
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5050)), debug=False)
