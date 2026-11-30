"""IEEE Manuscript Compliance Checker - core.
Runs entirely on the author's computer. Checks FORMAT, FIGURES/TABLES, CITATIONS and REFERENCES only.
It never evaluates methodology, novelty or technical scope.
"""
import re, io, json, socket, ipaddress, urllib.request, urllib.error
from collections import Counter

# ------------------------------------------------------------------ privacy guard
_orig_connect = socket.socket.connect
def _is_local(addr):
    try:
        host = addr[0] if isinstance(addr, tuple) else addr
        if isinstance(host, bytes): host = host.decode()
        if host in ("localhost",): return True
        return ipaddress.ip_address(host).is_loopback
    except Exception:
        return False
def lock_network():
    """After this call, any attempt to open a non-local connection raises an error."""
    def guarded(self, addr):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_local(addr):
            raise ConnectionError("Blocked: this tool never connects to the internet (%s)" % (addr,))
        return _orig_connect(self, addr)
    socket.socket.connect = guarded

# ------------------------------------------------------------------ helpers
ROMAN = {"I":1,"V":5,"X":10,"L":50,"C":100}
def roman_to_int(s):
    s = s.upper(); t = 0
    for i, c in enumerate(s):
        v = ROMAN.get(c)
        if v is None: return None
        t += -v if i+1 < len(s) and ROMAN.get(s[i+1], 0) > v else v
    return t
def int_to_roman(n):
    out = ""
    for v, r in [(50,"L"),(40,"XL"),(10,"X"),(9,"IX"),(5,"V"),(4,"IV"),(1,"I")]:
        while n >= v: out += r; n -= v
    return out
def num(s):
    s = s.strip()
    return int(s) if s.isdigit() else roman_to_int(s)

class Doc:
    def __init__(self):
        self.kind = ""; self.lines = []      # list of (text, size, page)
        self.page_w = self.page_h = None
        self.margins = None                   # (left,right,top,bottom) in points
        self.two_col = None; self.body_pt = None
        self.images = []                      # dicts: page,w_pt,h_pt,src_w,src_h
        self.pages = 0; self.styles = Counter(); self.title_pt = None
        self.ref_numbered_by_list = False
    @property
    def text(self): return "\n".join(l[0] for l in self.lines)

# ------------------------------------------------------------------ PDF reader
def read_pdf(path):
    import pdfplumber
    d = Doc(); d.kind = "pdf"
    sizes = Counter(); xs0 = []; xs1 = []; tops = []; bots = []; both = []; nbands = 0
    with pdfplumber.open(path) as pdf:
        d.pages = len(pdf.pages)
        d.page_w, d.page_h = float(pdf.pages[0].width), float(pdf.pages[0].height)
        for pi, page in enumerate(pdf.pages, 1):
            mid = float(page.width) / 2
            words = page.extract_words(extra_attrs=["size"], use_text_flow=False, keep_blank_chars=False, x_tolerance=1.3)
            for w in words:
                sizes[round(w["size"]*2)/2] += len(w["text"])
                xs0.append(w["x0"]); xs1.append(float(page.width)-w["x1"])
                tops.append(w["top"]); bots.append(float(page.height)-w["bottom"])
            def mk(ws):
                ws = sorted(ws, key=lambda w: w["x0"])
                return (" ".join(w["text"] for w in ws), max(w["size"] for w in ws))
            def to_lines(ws):
                bands = []
                for w in sorted(ws, key=lambda w: (w["top"], w["x0"])):
                    if bands and abs(bands[-1][0] - w["top"]) <= 3: bands[-1][1].append(w)
                    else: bands.append([w["top"], [w]])
                return [mk(b[1]) + (pi,) for b in bands]
            # gutter = x near the page middle crossed by the fewest words
            gx, best = mid, 10**9
            for x in range(int(mid-40), int(mid+41)):
                c = sum(1 for w in words if w["x0"] < x < w["x1"])
                if c < best or (c == best and abs(x-mid) < abs(gx-mid)): best, gx = c, x
            spanw = [w for w in words if w["x0"] < gx + 1.5 and w["x1"] > gx - 1.5]
            zones = []
            for w in sorted(spanw, key=lambda w: w["top"]):
                if zones and w["top"] <= zones[-1][1] + 6: zones[-1][1] = max(zones[-1][1], w["bottom"])
                else: zones.append([w["top"], w["bottom"]])
            cy = lambda w: (w["top"] + w["bottom"]) / 2
            colw = [w for w in words if not any(z[0] - 0.5 <= cy(w) < z[1] + 0.5 for z in zones)]
            nl = sum(1 for w in colw if (w["x0"] + w["x1"]) / 2 < gx); nr = len(colw) - nl
            colpage = len(words) > 40 and len(colw) >= 0.4*len(words) and nl >= 0.08*len(words) and nr >= 0.08*len(words)
            if not colpage:
                d.lines += to_lines(words)
            else:
                seq = []; prev = -1e9
                for z in zones:
                    seq.append(("col", prev, z[0] - 0.5)); seq.append(("full", z[0] - 0.5, z[1] + 0.5)); prev = z[1] + 0.5
                seq.append(("col", prev, 1e9))
                for kind, y0, y1 in seq:
                    ws = [w for w in words if y0 <= cy(w) < y1]
                    if not ws: continue
                    if kind == "full": d.lines += to_lines(ws)
                    else:
                        d.lines += to_lines([w for w in ws if cy(w) and (w["x0"] + w["x1"]) / 2 < gx])
                        d.lines += to_lines([w for w in ws if (w["x0"] + w["x1"]) / 2 >= gx])
            if len(words) > 40:
                nbands += 1; both.append(1 if colpage else 0)
            for im in page.images:
                try:
                    sw, sh = im.get("srcsize", (None, None))
                    d.images.append(dict(page=pi, w_pt=im["x1"]-im["x0"], h_pt=im["bottom"]-im["top"], src_w=sw, src_h=sh))
                except Exception: pass
    if sizes: d.body_pt = sizes.most_common(1)[0][0]
    pct = lambda a, p: sorted(a)[int(len(a)*p)] if a else None
    if xs0:
        d.margins = (pct(xs0, .02), pct(xs1, .02), pct(tops, .005), pct(bots, .005))
    d.two_col = (sum(both)/nbands) if nbands else None
    # title size = largest font on page 1 among first lines
    p1 = [l for l in d.lines if l[2] == 1][:12]
    if p1: d.title_pt = max(l[1] for l in p1)
    return d

# ------------------------------------------------------------------ DOCX reader
def read_docx(path):
    import docx
    from PIL import Image
    d = Doc(); d.kind = "docx"
    doc = docx.Document(path)
    sec = doc.sections[0]
    d.page_w, d.page_h = sec.page_width.pt, sec.page_height.pt
    last = doc.sections[-1]
    d.margins = (sec.left_margin.pt, sec.right_margin.pt, sec.top_margin.pt, sec.bottom_margin.pt)
    cols = [int(c.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}num", 1))
            for s in doc.sections for c in s._sectPr.findall("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}cols")]
    d.two_col = 1.0 if any(c >= 2 for c in cols) else 0.0
    sz = Counter()
    ns = {"wp":"http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
          "a":"http://schemas.openxmlformats.org/drawingml/2006/main",
          "r":"http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    for p in doc.paragraphs:
        t = p.text.strip(); st = p.style.name if p.style is not None else ""
        pf = p.paragraph_format
        has_num = p._p.pPr is not None and p._p.pPr.numPr is not None
        size = None
        for r in p.runs:
            if r.font.size: size = r.font.size.pt; sz[size] += len(r.text)
        if size is None and p.style is not None and p.style.font.size: size = p.style.font.size.pt
        if t:
            d.lines.append((("⁣NUM " if has_num and st.lower().startswith("ref") else "") + t, size or 0, 1))
            d.styles[st] += 1
        for blip in p._p.findall(".//a:blip", ns):
            try:
                rid = blip.get("{%s}embed" % ns["r"]); part = doc.part.related_parts[rid]
                im = Image.open(io.BytesIO(part.blob)); sw, sh = im.size
                par = blip.getparent()
                while par is not None and not par.tag.endswith(("}inline", "}anchor")): par = par.getparent()
                ext = par.find("wp:extent", ns) if par is not None else None
                w = int(ext.get("cx"))/12700 if ext is not None else None; h = int(ext.get("cy"))/12700 if ext is not None else None
                d.images.append(dict(page=1, w_pt=w, h_pt=h, src_w=sw, src_h=sh))
                d.lines.append(("[[IMAGE]]", 0, 1))
            except Exception: pass
    # tables in docx: captions are normal paragraphs; nothing more needed
    d.body_pt = sz.most_common(1)[0][0] if sz else None
    if d.body_pt is None:
        try: d.body_pt = doc.styles["Normal"].font.size.pt
        except Exception: pass
    d.title_pt = max([l[1] for l in d.lines[:6]] or [0]) or None
    return d

def read_any(path):
    p = path.lower()
    if p.endswith(".pdf"): return read_pdf(path)
    if p.endswith(".docx"): return read_docx(path)
    raise ValueError("Please upload a .pdf or .docx file.")

# ------------------------------------------------------------------ structure parsing
CIT = re.compile(r"\[\s*(\d+(?:\s*[-–—]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-–—]\s*\d+)?)*)\s*\]")
def expand_cite(s):
    out = []
    for part in re.split(r"\s*,\s*", s):
        m = re.match(r"(\d+)\s*[-–—]\s*(\d+)$", part)
        if m and 0 < int(m.group(2)) - int(m.group(1)) < 60: out += list(range(int(m.group(1)), int(m.group(2))+1))
        elif part.isdigit(): out.append(int(part))
    return out

def parse(d):
    P = dict(heads=[], refs={}, body=[], cap_figs={}, cap_tabs={}, abstract="", keywords="", title="")
    MARK = "\u2063NUM "
    def smallcaps(t):
        if len(t) <= 80 and t.upper() == t and re.search(r"\b[A-Z] [A-Z]{2,}", t): return re.sub(r"\b([A-Z]) (?=[A-Z]{2,})", r"\1", t)
        return t
    lines = [(smallcaps(t.replace(MARK, "")), s, p, t.startswith(MARK)) for t, s, p in d.lines]
    # references start
    ref_i = None
    for i, (t, s, p, n) in enumerate(lines):
        if re.fullmatch(r"(?:[IVX]+\.\s*)?(?:\d+\.?\s*)?(REFERENCES|References|Bibliography|BIBLIOGRAPHY)", t.strip()):
            ref_i = i
    body = lines[:ref_i] if ref_i is not None else lines
    reflines = lines[ref_i+1:] if ref_i is not None else []
    P["has_refs_heading"] = ref_i is not None
    # reference entries
    cur = None; seq = 0
    for t, s, p, n in reflines:
        m = re.match(r"\[(\d+)\]\s*(.*)", t)
        if m: cur = int(m.group(1)); P["refs"][cur] = m.group(2)
        elif n or (d.kind == "docx" and cur is None) or (d.kind == "docx" and not re.match(r"\[\d+\]", t)):
            seq += 1; cur = seq; P["refs"][cur] = t
            P["numbered_by_list"] = True
        elif cur: P["refs"][cur] += " " + t
    # body analysis
    for t, s, p, n in body:
        m = re.match(r"^(Fig(?:ure)?\.?)\s*(\d+)\s*[.:–—-]?\s*(.*)", t)
        if m and (m.group(3) or True) and not re.match(r"^Fig(?:ure)?\.?\s*\d+\s+(shows|illustrates|presents|depicts|is|are)", t):
            P["cap_figs"].setdefault(int(m.group(2)), (m.group(1), t)); continue
        m = re.match(r"^(TABLE|Table)\s*([IVXLC]+|\d+)\b\s*[.:–—-]?\s*(.*)", t)
        if m and (m.group(1) == "TABLE" or (len(t) < 110 and re.match(r"^Table\s*\w+\s*[:.\u2013\u2014-]\s*[A-Z]", t))):
            P["cap_tabs"].setdefault(num(m.group(2)), (m.group(1), m.group(2), t)); continue
        P["body"].append((t, p))
    # headings
    for t, s, p, n in body:
        m = re.match(r"^([IVX]+)\.\s+([A-Z][A-Z0-9 ,\-–&/():']{2,})$", t.strip())
        if m: P["heads"].append(("roman", m.group(1), m.group(2).strip())); continue
        m = re.match(r"^(\d+)\.?\s+([A-Z][A-Za-z0-9 ,\-–&/():']{3,60})$", t.strip())
        if m and t.strip().split()[1][:1].isupper() and len(t.split()) <= 8 and not CIT.search(t) and not re.search(r"[.!?]$", t):
            P["heads"].append(("arabic", m.group(1), m.group(2).strip()))
    # abstract / keywords
    txt = "\n".join(t for t, _, _ in [(a, b, c) for a, b, c, _ in body])
    m = re.search(r"Abstract\s*[—–\-:.]?\s*(.*?)(?=\n\s*(?:Index Terms|Keywords|Key words)\b|\n\s*(?:I\.|1\.?)\s+INTRODUCTION|\n\s*(?:I\.|1\.?)\s+Introduction)", txt, re.S | re.I)
    if m: P["abstract"] = re.sub(r"\s+", " ", m.group(1)).strip()
    P["abs_style"] = bool(re.search(r"^Abstract\s*[—–]", txt, re.M))
    m = re.search(r"(?:Index Terms|Keywords|Key words)\s*[—–\-:]?\s*(.*?)(?:\n\s*\n|\n\s*(?:I\.|1\.?)\s+\w|$)", txt, re.S | re.I)
    if m: P["keywords"] = re.sub(r"\s+", " ", m.group(1)).strip()[:300]
    P["has_kw"] = bool(re.search(r"^(Index Terms|Keywords)", txt, re.M | re.I))
    first = [l for l in d.lines if l[2] == 1][:8]
    P["title"] = " ".join(l[0] for l in first if l[1] and l[1] >= (d.title_pt or 0) - 1)[:250] if d.title_pt else (first[0][0] if first else "")
    return P

# ------------------------------------------------------------------ checks
def F(cat, level, msg, hint=""): return dict(cat=cat, level=level, msg=msg, hint=hint)

def run_checks(d, P, opt):
    out = []; add = out.append
    inch = lambda pt: pt/72
    # --- page & layout
    if d.page_w:
        sizes = {"Letter": (612, 792), "A4": (595.3, 841.9)}
        found = next((n for n, (w, h) in sizes.items() if abs(d.page_w-w) < 6 and abs(d.page_h-h) < 6), None)
        if found: add(F("Layout", "ok", "Page size is %s." % found))
        else: add(F("Layout", "fail", "Page size is %.1f x %.1f in; IEEE conferences use US Letter (8.5 x 11) or A4." % (inch(d.page_w), inch(d.page_h)), "Use the IEEE conference template page setup."))
    if d.margins:
        l, r, t, b = d.margins
        if d.kind == "pdf":
            ok = l > 36 and r > 36 and t > 28 and b > 28 and l < 90 and r < 90
            add(F("Layout", "ok" if ok else "warn", "Text margins measured about L %.2f / R %.2f / T %.2f / B %.2f in%s." % (inch(l), inch(r), inch(t), inch(b), "" if ok else " - these look different from the IEEE template (about 0.6-0.75 in sides)."), "" if ok else "Do not change margins or squeeze text; start from the IEEE template."))
        else:
            ok = 36 <= l <= 60 and 36 <= r <= 60
            add(F("Layout", "ok" if ok else "warn", "Page margins: L %.2f / R %.2f / T %.2f / B %.2f in%s." % (inch(l), inch(r), inch(t), inch(b), "" if ok else " - IEEE template sides are about 0.63-0.75 in."), "" if ok else "Start from the IEEE Word template rather than changing margins."))
    if d.two_col is not None:
        if d.two_col > (0.3 if d.kind == "pdf" else 0.5): add(F("Layout", "ok", "Two-column body layout detected."))
        else: add(F("Layout", "fail", "Body text is not in two columns.", "IEEE conference papers use two columns."))
    if d.body_pt:
        ok = 9 <= d.body_pt <= 10.5
        add(F("Layout", "ok" if ok else "warn", "Main text size is about %g pt%s." % (d.body_pt, "" if ok else " (IEEE body text is 10 pt)."), "" if ok else "Use the template's default body style."))
    if opt.get("max_pages") and d.kind == "pdf":
        if d.pages > opt["max_pages"]: add(F("Length", "fail", "The paper has %d pages; the limit you entered is %d." % (d.pages, opt["max_pages"])))
        else: add(F("Length", "ok", "%d pages (limit %d)." % (d.pages, opt["max_pages"])))
    elif d.kind == "pdf": add(F("Length", "info", "%d pages." % d.pages))
    # --- front matter
    if P["title"]: add(F("Front matter", "ok", "Title found: “%s”" % P["title"][:120]))
    else: add(F("Front matter", "fail", "Could not find the paper title."))
    if d.title_pt and d.kind == "pdf" and d.title_pt < 17: add(F("Front matter", "warn", "Title font looks small (%g pt); IEEE uses 24 pt." % d.title_pt))
    if P["abstract"]:
        n = len(P["abstract"].split())
        add(F("Front matter", "ok" if 150 <= n <= 250 else "warn", "Abstract is %d words%s." % (n, "" if 150 <= n <= 250 else " (IEEE recommends about 150-250 words)")))
        if d.kind == "pdf" and not P["abs_style"]: add(F("Front matter", "warn", "Abstract should begin with “Abstract—” (bold-italic run-in heading) in the first column."))
    else: add(F("Front matter", "fail", "No Abstract found."))
    add(F("Front matter", "ok" if P["has_kw"] else "fail", ("Keywords / Index Terms present." if P["has_kw"] else "No “Keywords” / “Index Terms” line found.")))
    if re.search(r"@", d.text[:4000]): add(F("Front matter", "ok", "Author e-mail address found."))
    else: add(F("Front matter", "warn", "No author e-mail found near the title block.", "Conference template lists affiliation and e-mail for each author."))
    # --- headings
    heads = P["heads"]; names = [h[2].upper() for h in heads]
    if any(h[0] == "arabic" for h in heads) and d.kind == "pdf":
        ex = next(h for h in heads if h[0] == "arabic")
        add(F("Headings", "fail", "Section headings use Arabic numbers (e.g. “%s. %s”). IEEE uses Roman numerals in capitals (I. INTRODUCTION)." % (ex[1], ex[2])))
    roman = [h for h in heads if h[0] == "roman"]
    if roman:
        vals = [roman_to_int(h[1]) for h in roman]
        if vals == list(range(1, len(vals)+1)): add(F("Headings", "ok", "Section numbering I…%s is in order (%d sections)." % (roman[-1][1], len(roman))))
        else: add(F("Headings", "warn", "Section numbers are not consecutive: %s." % ", ".join(h[1] for h in roman)))
    for need in ("INTRODUCTION", "CONCLUSION"):
        if any(need in n for n in names) or (d.kind == "docx" and re.search(need, d.text, re.I)): add(F("Headings", "ok", "%s section present." % need.title()))
        else: add(F("Headings", "warn", "No %s section heading detected." % need.title()))
    add(F("Headings", "ok" if P["has_refs_heading"] else "fail", "References section found." if P["has_refs_heading"] else "No REFERENCES heading found."))
    if d.kind == "docx":
        hs = sum(v for k, v in d.styles.items() if k.lower().startswith("heading"))
        add(F("Headings", "ok" if hs else "warn", "Word heading styles in use (%d)." % hs if hs else "No Word “Heading” styles used; use the IEEE template styles so headings format correctly."))
    # --- figures
    capf = P["cap_figs"]; btxt = "\n".join(t for t, _ in P["body"])
    cited_f = set(int(x) for x in re.findall(r"\bFig(?:ure|s)?\.?\s*(\d+)", btxt))
    cited_f |= {int(y) for a, b in re.findall(r"\bFigs?\.?\s*(\d+)\s*(?:and|&|,|-|–)\s*(\d+)", btxt) for y in (a, b)}
    if capf:
        keys = sorted(capf)
        if keys == list(range(1, keys[-1]+1)): add(F("Figures", "ok", "%d figure captions, numbered 1…%d in order." % (len(keys), keys[-1])))
        else: add(F("Figures", "fail", "Figure numbers are not consecutive: %s." % ", ".join(map(str, keys))))
        bad = [k for k in keys if not capf[k][0].startswith("Fig.")]
        if bad: add(F("Figures", "warn", "Captions for figure(s) %s use “Figure”; IEEE caption labels are “Fig. N.”" % ", ".join(map(str, bad))))
        unc = [k for k in keys if k not in cited_f]
        if unc: add(F("Figures", "fail", "Figure(s) %s are never mentioned in the text." % ", ".join("Fig. %d" % k for k in unc), "Every figure must be cited in the text, before or near where it appears."))
        else: add(F("Figures", "ok", "Every figure is cited in the text."))
        miss = sorted(k for k in cited_f if k not in capf)
        if miss: add(F("Figures", "fail", "Text mentions %s but no matching caption was found." % ", ".join("Fig. %d" % k for k in miss)))
    elif d.images: add(F("Figures", "warn", "%d images found but no “Fig. N.” captions detected." % len(d.images)))
    else: add(F("Figures", "info", "No figures found."))
    small = []; blur = []; mid_w = []
    colw = ((d.page_w or 612) - 2*(d.margins[0] if d.margins else 45) - 18)/2
    for im in d.images:
        if im["w_pt"] and im["h_pt"] and im["w_pt"] < 30 and im["h_pt"] < 30: continue   # icons/bullets
        if im["src_w"] and im["w_pt"] and im["w_pt"] > 40:
            dpi = im["src_w"]/(im["w_pt"]/72)
            if dpi < 150: blur.append((im, dpi))
        if im["w_pt"] and colw*1.04 < im["w_pt"] < (d.page_w - 2*(d.margins[0] if d.margins else 45))*0.8: mid_w.append(im)
    nfig = len([i for i in d.images if not (i["w_pt"] and i["w_pt"] < 30)])
    if d.images:
        if blur:
            worst = min(b[1] for b in blur)
            add(F("Figures", "fail", "%d image(s) have low resolution (lowest ≈ %d dpi at printed size; aim for 300 dpi, minimum 150)." % (len(blur), worst), "Use vector graphics (PDF/EPS/SVG) or re-export raster images at 300 dpi."))
        else: add(F("Figures", "ok", "Image resolution is adequate (≥150 dpi) for all %d images." % nfig))
        if mid_w: add(F("Figures", "warn", "%d image(s) are wider than one column but not full-width; make a figure either one column wide (≈3.5 in) or span both columns." % len(mid_w)))
        over = [i for i in d.images if d.margins and i["w_pt"] and i["w_pt"] > d.page_w - d.margins[0] - d.margins[1] + 6]
        if over: add(F("Figures", "fail", "%d image(s) run past the page margins." % len(over)))
    # --- tables
    capt = P["cap_tabs"]
    cited_t = set()
    for a in re.findall(r"\bTables?\s*([IVXLC]+|\d+)\b", btxt, re.I):
        v = num(a)
        if v: cited_t.add(v)
    if capt:
        keys = sorted(k for k in capt if k)
        if keys == list(range(1, keys[-1]+1)): add(F("Tables", "ok", "%d table captions, numbered in order." % len(keys)))
        else: add(F("Tables", "fail", "Table numbers are not consecutive: %s." % ", ".join(int_to_roman(k) for k in keys)))
        arabic = [k for k in keys if capt[k][1].isdigit()]
        if arabic: add(F("Tables", "warn", "Table numbers use Arabic digits; IEEE uses Roman numerals (TABLE I, TABLE II…)."))
        low = [k for k in keys if capt[k][0] != "TABLE"]
        if low and d.kind == "pdf": add(F("Tables", "warn", "Table caption label should be capitals: “TABLE I”."))
        unc = [k for k in keys if k not in cited_t]
        if unc: add(F("Tables", "fail", "Table(s) %s are never mentioned in the text." % ", ".join("Table " + int_to_roman(k) for k in unc)))
        else: add(F("Tables", "ok", "Every table is cited in the text."))
        miss = sorted(k for k in cited_t if k not in capt)
        if miss: add(F("Tables", "fail", "Text mentions %s but no table caption was found." % ", ".join("Table " + int_to_roman(k) for k in miss)))
    else: add(F("Tables", "info", "No tables found."))
    # --- citations
    order = []; cited = set(); authyear = 0
    for t, _ in P["body"]:
        for m in CIT.finditer(t):
            for n in expand_cite(m.group(1)):
                cited.add(n)
                if n not in order: order.append(n)
        authyear += len(re.findall(r"\([A-Z][A-Za-z\-]+(?: et al\.?| and [A-Z][a-z]+| & [A-Z][a-z]+)?,? (?:19|20)\d\d[a-z]?\)", t))
    refs = P["refs"]
    ay_mode = authyear >= 5 and len(cited) < authyear / 2
    if ay_mode:
        add(F("Citations", "fail", "The text uses about %d author\u2013year citations like (Smith, 2020). IEEE requires numbered citations in square brackets, e.g. [1], numbered in order of first appearance." % authyear, "Number the references in order of first citation and replace each (Author, Year) with [n]. The numbering and uncited-reference checks are skipped until this is done."))
    if order and not ay_mode:
        exp = list(range(1, len(order)+1))
        if order == exp: add(F("Citations", "ok", "Citations appear in increasing order of first use ([1], [2], … [%d])." % len(order)))
        else:
            bad = next(i for i, (a, b) in enumerate(zip(order, exp)) if a != b)
            add(F("Citations", "fail", "Citations are not numbered in order of first appearance: expected [%d] but [%d] appears first at that point." % (exp[bad], order[bad]), "IEEE numbers references in the order they are first cited in the text."))
    elif not authyear and not ay_mode: add(F("Citations", "fail", "No numbered citations like [1] found in the text."))
    if refs and not ay_mode:
        unc = sorted(set(refs) - cited); miss = sorted(cited - set(refs))
        if unc: add(F("Citations", "fail", "Reference(s) never cited in the text: %s." % ", ".join("[%d]" % n for n in unc)))
        elif cited: add(F("Citations", "ok", "Every reference is cited in the text."))
        if miss: add(F("Citations", "fail", "Cited in the text but missing from the reference list: %s." % ", ".join("[%d]" % n for n in miss)))
    # --- references format
    if refs:
        add(F("References", "info", "%d references found." % len(refs)))
        keys = sorted(refs)
        if keys != list(range(1, len(keys)+1)): add(F("References", "fail", "Reference numbering is not continuous 1…%d." % len(keys)))
        surfirst = [n for n in keys if re.match(r"^[A-Z][a-z\-']+,\s+[A-Z]\.", refs[n])]
        if surfirst: add(F("References", "warn", "Author names should be written “A. B. Surname” (initials first). Check: %s." % ", ".join("[%d]" % n for n in surfirst[:12]), "Example: [1] A. Kumar and B. Rao, “Title of paper,” Abbrev. Journal, vol. 5, no. 2, pp. 10–20, 2023."))
        noyear = [n for n in keys if not re.search(r"\b(19|20)\d\d\b", refs[n])]
        if noyear: add(F("References", "warn", "No year found in: %s." % ", ".join("[%d]" % n for n in noyear[:15])))
        noquote = [n for n in keys if not re.search(r"[“\"].+?[”\"]", refs[n]) and not re.search(r"https?://|arXiv|vol\.|ed\.|Press|Springer|Wiley|Inc\.", refs[n])]
        if noquote: add(F("References", "info", "These entries have no quoted article title and no book/web markers; check the format: %s." % ", ".join("[%d]" % n for n in noquote[:15])))
        long = [n for n in keys if len(refs[n].split()) > 90]
        if long: add(F("References", "warn", "Unusually long entries (possible merged references): %s." % ", ".join("[%d]" % n for n in long[:10])))
        seen = {}; dup = []
        for n in keys:
            k = re.sub(r"\W+", "", refs[n].lower())[:80]
            if k in seen: dup.append((seen[k], n))
            else: seen[k] = n
        if dup: add(F("References", "warn", "Possible duplicate references: %s." % "; ".join("[%d] = [%d]" % x for x in dup)))
        yrs = [int(m.group(0)) for n in keys for m in [re.search(r"\b(19|20)\d\d\b", refs[n])] if m]
        if yrs:
            cy = opt.get("year", 2026); recent = sum(1 for y in yrs if y >= cy-5)
            add(F("References", "info", "%d of %d references (%d%%) are from the last 5 years." % (recent, len(yrs), round(100*recent/len(yrs)))))
        if d.kind == "docx" and not any(re.match(r"\[\d+\]", l[0]) for l in d.lines): add(F("References", "info", "Reference numbers come from Word auto-numbering; they are checked by position."))
    elif P["has_refs_heading"]: add(F("References", "fail", "REFERENCES heading found but no entries like “[1] …” could be read."))
    return out

# ------------------------------------------------------------------ reference relevance (local model only)
STOP = set("a an the of and or in on for to with by from at as is are was were be this that these those using use based via into over under between their its our we it can may also not no new study analysis approach method methods results paper proposed system systems".split())
def toks(s): return [w for w in re.findall(r"[a-z][a-z\-]{2,}", s.lower()) if w not in STOP]
def lexical(topic, ref):
    T = set(toks(topic)); R = set(toks(ref))
    shared = sorted(T & R)
    return shared

def loopback_only(url):
    from urllib.parse import urlparse
    h = urlparse(url).hostname
    if h != "localhost" and not _is_local((h,)): raise ValueError("Only a model running on this computer (localhost) is allowed.")

def ollama_models(url="http://localhost:11434"):
    loopback_only(url)
    with urllib.request.urlopen(url.rstrip("/") + "/api/tags", timeout=4) as r:
        return [m["name"] for m in json.load(r).get("models", [])]

def _strip_think(s): return re.sub(r"<think>.*?</think>", "", s, flags=re.S).strip()
def ask_model(url, model, system, user, timeout=180):
    loopback_only(url)
    body = json.dumps(dict(model=model, stream=False, format="json", options=dict(temperature=0),
                           messages=[dict(role="system", content=system), dict(role="user", content=user)])).encode()
    req = urllib.request.Request(url.rstrip("/") + "/api/chat", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return _strip_think(json.load(r)["message"]["content"])
def parse_json(s):
    try: return json.loads(s)
    except Exception:
        m = re.search(r"\{.*\}", s, re.S)
        return json.loads(m.group(0)) if m else None

SYS = ("You check ONLY whether a cited reference is topically related to a paper's subject area. "
       "You are given the paper's title, keywords and abstract, and ONE reference entry. "
       "Do NOT judge the paper's quality, methodology, results or novelty. Do NOT judge whether the reference is correct or real. "
       "Answer with JSON only: {\"verdict\": \"related\" | \"loosely related\" | \"unrelated\", \"reason\": \"<max 20 words>\"}.")

def relevance(P, url, model, progress=None):
    topic = "Title: %s\nKeywords: %s\nAbstract: %s" % (P["title"], P["keywords"], P["abstract"][:1500])
    res = {}
    n = len(P["refs"])
    for i, (k, ref) in enumerate(sorted(P["refs"].items()), 1):
        shared = lexical(P["title"] + " " + P["keywords"] + " " + P["abstract"], ref)
        try:
            raw = ask_model(url, model, SYS, topic + "\n\nReference: " + ref[:600])
            j = parse_json(raw) or {}
            v = str(j.get("verdict", "")).lower()
            v = "related" if v.startswith("related") else "loosely related" if v.startswith("loosely") else "unrelated" if v.startswith("unrel") else "unclear"
            res[k] = dict(verdict=v, reason=str(j.get("reason", ""))[:160], source="local model: " + model, shared=shared)
        except Exception as e:
            res[k] = dict(verdict="unclear", reason="Model did not answer (%s)" % type(e).__name__, source="error", shared=shared)
        if progress: progress(i, n)
    return res

def relevance_lexical(P):
    res = {}
    for k, ref in sorted(P["refs"].items()):
        sh = lexical(P["title"] + " " + P["keywords"] + " " + P["abstract"], ref)
        res[k] = dict(verdict="no model", reason=("Shares terms: " + ", ".join(sh[:6])) if sh else "No shared words with title/abstract (weak signal only; many valid references use different words).", source="word overlap", shared=sh)
    return res

# ------------------------------------------------------------------ top-level
def check(path, opt=None, progress=None):
    opt = opt or {}
    d = read_any(path); P = parse(d)
    findings = run_checks(d, P, opt)
    rel = None
    if P["refs"] and P["abstract"] or (P["refs"] and P["title"]):
        if opt.get("model"):
            rel = relevance(P, opt.get("ollama", "http://localhost:11434"), opt["model"], progress)
        else: rel = relevance_lexical(P)
        if opt.get("model"):
            un = [k for k, v in rel.items() if v["verdict"] == "unrelated"]
            if un: findings.append(F("Reference relevance", "warn", "The local model found reference(s) that look unrelated to the paper's subject: %s. Please check they belong." % ", ".join("[%d]" % k for k in un), "A small local model can be wrong - treat this as a prompt to double-check, not a verdict."))
            else: findings.append(F("Reference relevance", "ok", "The local model found no clearly unrelated references."))
        else:
            findings.append(F("Reference relevance", "info", "No local model selected, so only a simple word-overlap hint is shown. Start Ollama and choose a model for a better topical check."))
    summary = Counter(f["level"] for f in findings)
    return dict(file=opt.get("name") or path.replace("\\", "/").split("/")[-1], kind=d.kind, pages=(d.pages or None), title=P["title"], findings=findings, relevance=rel,
                refs=P["refs"], summary=dict(summary), model=opt.get("model"))
