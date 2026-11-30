"""HTML report for the IEEE Manuscript Compliance Checker."""
import html, json, datetime
E = html.escape
ORDER = ["Layout", "Length", "Front matter", "Headings", "Figures", "Tables", "Citations", "References", "Reference relevance"]
ICON = {"ok": "✓", "warn": "!", "fail": "✗", "info": "i"}
CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1c2430;--mut:#5b6675;--line:#dfe3e8;--ok:#1b7f3b;--okb:#e6f4ea;--warn:#8a5a00;--warnb:#fff4d6;--fail:#b3261e;--failb:#fde7e5;--info:#33516e;--infob:#e8eff6}
@media(prefers-color-scheme:dark){:root{--bg:#14181d;--card:#1c2229;--ink:#e8ecf1;--mut:#9aa6b4;--line:#2b343e;--ok:#6fd08c;--okb:#17301f;--warn:#f0c15a;--warnb:#352a0c;--fail:#ff8a80;--failb:#3a1815;--info:#8db4dd;--infob:#1a2733}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,Segoe UI,Roboto,sans-serif}
main{max-width:900px;margin:0 auto;padding:24px 16px 60px}h1{font-size:1.6rem;margin:0 0 4px}h2{font-size:1.05rem;margin:28px 0 8px}
.sub{color:var(--mut);margin:0 0 16px}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:12px 0}
.scope{border-left:4px solid var(--info);background:var(--infob);padding:10px 14px;border-radius:6px;color:var(--ink);font-size:.93rem}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}.stat{flex:1;min-width:120px;border-radius:10px;padding:10px 14px;border:1px solid var(--line);background:var(--card)}
.stat b{display:block;font-size:1.7rem;line-height:1.1}.s-fail b{color:var(--fail)}.s-warn b{color:var(--warn)}.s-ok b{color:var(--ok)}
.verdict{font-weight:600;padding:12px 14px;border-radius:8px;margin:10px 0}.v-fail{background:var(--failb);color:var(--fail)}.v-warn{background:var(--warnb);color:var(--warn)}.v-ok{background:var(--okb);color:var(--ok)}
.row{display:flex;gap:10px;padding:8px 0;border-top:1px solid var(--line)}.row:first-child{border-top:0}
.badge{flex:none;width:24px;height:24px;border-radius:50%;display:grid;place-items:center;font-weight:700;font-size:.85rem}
.b-ok{background:var(--okb);color:var(--ok)}.b-warn{background:var(--warnb);color:var(--warn)}.b-fail{background:var(--failb);color:var(--fail)}.b-info{background:var(--infob);color:var(--info)}
.hint{color:var(--mut);font-size:.9rem;margin-top:2px}table{width:100%;border-collapse:collapse;font-size:.92rem}td,th{padding:7px 8px;border-top:1px solid var(--line);text-align:left;vertical-align:top}th{color:var(--mut);font-weight:600}
.tag{display:inline-block;padding:1px 8px;border-radius:99px;font-size:.8rem;font-weight:600}.t-related{background:var(--okb);color:var(--ok)}.t-loosely{background:var(--warnb);color:var(--warn)}.t-unrelated{background:var(--failb);color:var(--fail)}.t-other{background:var(--infob);color:var(--info)}
.foot{color:var(--mut);font-size:.85rem;margin-top:28px}button,.btn{font:inherit;padding:8px 14px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer;text-decoration:none;display:inline-block}
@media print{.noprint{display:none}body{background:#fff}}
"""
def render(r, standalone=True):
    s = r["summary"]; nf, nw = s.get("fail", 0), s.get("warn", 0)
    if nf: verdict = ("v-fail", "%d item%s to fix before submission, %d to review." % (nf, "" if nf == 1 else "s", nw))
    elif nw: verdict = ("v-warn", "No blocking format problems. %d item%s worth a look." % (nw, "" if nw == 1 else "s"))
    else: verdict = ("v-ok", "No format problems found in the checks this tool covers.")
    fixes = [f for f in r["findings"] if f["level"] == "fail"]
    fixfirst = ""
    if fixes:
        fixfirst = "<h2>Fix these first</h2><div class='card'>" + "".join("<div class='row'><span class='badge b-fail'>%d</span><div>%s<span class='hint'> &middot; %s</span>%s</div></div>" % (i, E(f["msg"]), E(f["cat"]), ("<div class='hint'>%s</div>" % E(f["hint"])) if f["hint"] else "") for i, f in enumerate(fixes, 1)) + "</div>"
    cats = {}
    for f in r["findings"]: cats.setdefault(f["cat"], []).append(f)
    parts = []
    for c in sorted(cats, key=lambda c: ORDER.index(c) if c in ORDER else 99):
        rows = sorted(cats[c], key=lambda f: {"fail": 0, "warn": 1, "info": 2, "ok": 3}[f["level"]])
        parts.append("<h2>%s</h2><div class='card'>" % E(c))
        for f in rows:
            parts.append("<div class='row'><span class='badge b-%s'>%s</span><div>%s%s</div></div>" % (f["level"], ICON[f["level"]], E(f["msg"]), ("<div class='hint'>%s</div>" % E(f["hint"])) if f["hint"] else ""))
        parts.append("</div>")
    rel = ""
    if r.get("relevance"):
        rows = []
        for k, v in sorted(r["relevance"].items()):
            cls = {"related": "t-related", "loosely related": "t-loosely", "unrelated": "t-unrelated"}.get(v["verdict"], "t-other")
            rows.append("<tr><td>[%d]</td><td>%s</td><td><span class='tag %s'>%s</span><div class='hint'>%s</div></td></tr>" % (k, E(r["refs"].get(k, "")[:200]), cls, E(v["verdict"]), E(v["reason"])))
        src = ("Judged by the model <b>%s</b> running on this computer." % E(r["model"])) if r.get("model") else "No local model was used. This is only a word-overlap hint, not a judgement."
        rel = "<h2>Reference list vs. paper topic</h2><div class='card'><p class='hint'>%s Only the title, keywords and abstract are compared with each reference. A small local model can make mistakes: use this to double-check your list, not as a verdict.</p><table><tr><th>#</th><th>Reference</th><th>Topic match</th></tr>%s</table></div>" % (src, "".join(rows))
    body = """<main>
<h1>Manuscript Compliance Report</h1>
<p class='sub'>%s &middot; %s%s &middot; checked %s</p>
<div class='scope'><b>What this report covers:</b> IEEE format, figures, tables, citations and references. <b>What it does not cover:</b> methodology, results, novelty or technical scope &mdash; that is left entirely to the reviewers. This report was produced on your own computer; your paper was not uploaded anywhere.</div>
<div class='stats'><div class='stat s-fail'><b>%d</b>To fix</div><div class='stat s-warn'><b>%d</b>To review</div><div class='stat s-ok'><b>%d</b>Passed</div><div class='stat'><b>%d</b>Notes</div></div>
<div class='verdict %s'>%s</div>
%s%s%s
<p class='noprint'><button onclick='window.print()'>Print / save as PDF</button> <a class='btn' id='dl' download='compliance-report.json'>Download JSON</a></p>
<p class='foot'>Automated checks can miss things or misread unusual layouts, and passing them does not guarantee acceptance. Please read each flagged item against your own paper.</p>
<script type='application/json' id='data'>%s</script>
<script>try{var d=document.getElementById('data').textContent;document.getElementById('dl').href='data:application/json;charset=utf-8,'+encodeURIComponent(d)}catch(e){}</script>
</main>""" % (E(r["file"]), r["kind"].upper(), (" &middot; %d pages" % r["pages"]) if r.get("pages") else "", datetime.date.today().isoformat(),
              nf, nw, s.get("ok", 0), s.get("info", 0), verdict[0], E(verdict[1]), fixfirst, "".join(parts), rel,
              json.dumps({k: r[k] for k in ("file", "findings", "summary", "model")}).replace("</", "<\\/"))
    if not standalone: return body
    return "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Manuscript Compliance Report</title><style>%s</style></head><body>%s</body></html>" % (CSS, body)
