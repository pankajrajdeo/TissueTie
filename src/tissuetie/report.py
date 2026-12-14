import base64
import html
import io
import json
from pathlib import Path

from . import __version__, advice, config, verdict
from .overlay import FILE_NAME as OVERLAY_FILE
from .settings import Settings

TIERS = {"nucleus_verified": ("Nucleus-verified", "circle", "cell"), "tissue_verified": ("Tissue-verified", "square", "spot"),
         "region_level": ("Region-level", "diamond", "region"), "pending": ("Pending", "triangle", "pending")}
SHAPES = {"circle": '<circle cx="7" cy="7" r="5.5"/>', "square": '<rect x="1.5" y="1.5" width="11" height="11"/>',
          "triangle": '<path d="M7 1.5 13 12.5H1Z"/>', "diamond": '<path d="M7 1 13 7 7 13 1 7Z"/>'}
STATES = (("nucleus", "measured, within the nucleus limit"), ("tissue", "measured, within the tissue limit"),
          ("beyond", "measured, beyond the limits"), ("inconclusive", "inconclusive"), ("unmeasurable", "not measurable"))
ROLES = (("report", "report window: the number and tier come from these"), ("select", "select window: candidates were chosen here"),
         ("fit", "fit window: candidates were fitted here"))
TIER_SENTENCE = "A tier covers the tissue that could be read, on windows not used to fit. The record says how much of the section that is."
NOT_MET = "Not\u00a0met"
PLATE = '<rect width="20" height="20" rx="3" fill="hsl(var(--map-ground))" stroke="hsl(var(--border-strong))" stroke-width="0.75"/>'
ROLE_STROKES = {"report": ("hsl(var(--map-unread))", 2.5, ""), "select": ("hsl(var(--map-hatch))", 1.5, ' stroke-dasharray="4 2"'),
                "fit": ("hsl(var(--map-edge))", 1, "")}
CELL_MAX_PX, CELL_MIN_PX = 22, 6
EMBED_LONG_SIDE, EMBED_QUALITY = 1600, 82
BAR_UM = (50, 100, 200, 500, 1000, 2000, 5000, 10000)
FLAGS = {"tissue_um_per_px_declared": "--um-per-px", "reference_um_per_px_declared": "--reference-um-per-px",
         "reference_kind": "--reference-kind", "platform_declared": "--platform", "unit_declared": "--unit",
         "pairing_declared": "--pairing", "table_declared": "--table", "coordinate_um_per_px_declared": "--coordinate-um-per-px",
         "bin_size_declared": "--bin-size"}
FILE_FLAGS = {"reference_image_given": "--reference", "alignment_file_given": "--alignment", "scalefactors_file_given": "--scalefactors"}

CSS = """
:root{--background:220 14% 96%;--surface:0 0% 100%;--sunken:220 13% 93%;--foreground:220 22% 12%;--muted:220 10% 32%;--subtle:220 8% 38%;
--border:220 12% 85%;--border-strong:220 8% 50%;--accent:212 50% 34%;--accent-soft:212 40% 94%;--tier-cell:180 80% 26%;--tier-spot:260 50% 42%;
--tier-region:34 100% 31%;--tier-pending:0 65% 30%;--seq-0:53 100% 64%;--seq-3:222 5% 42%;--seq-5:215 100% 15%;--map-ground:220 13% 93%;
--map-edge:220 8% 62%;--map-hatch:220 8% 46%;--map-report:220 8% 58%;--map-unread:220 22% 12%;
--font-sans:ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif;
--font-mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root{--background:220 12% 9%;--surface:220 11% 13%;--sunken:220 12% 7%;--foreground:220 12% 92%;
--muted:220 8% 72%;--subtle:220 7% 64%;--border:220 9% 22%;--border-strong:220 8% 46%;--accent:212 75% 68%;--accent-soft:212 30% 18%;
--tier-cell:175 45% 56%;--tier-spot:260 80% 78%;--tier-region:38 85% 58%;--tier-pending:0 78% 70%}}
*{box-sizing:border-box}
td,li,p,.verdict,.mono,.sha{overflow-wrap:anywhere}
th{overflow-wrap:break-word}
td.pass,td.v{overflow-wrap:normal}
main,.block,.winmap{min-width:0;max-width:100%}
body{margin:0;background:hsl(var(--background));color:hsl(var(--foreground));font:15px/1.5 var(--font-sans);font-variant-numeric:tabular-nums}
main{max-width:62rem;margin:0 auto;padding:1rem}
h1{font-size:1.25rem;margin:.5rem 0 .25rem}
h2{font-size:1.1rem;margin:0}
h3{font-size:.8rem;margin:1.25rem 0 .4rem;color:hsl(var(--muted));text-transform:uppercase;letter-spacing:.04em}
p{margin:.4rem 0}
.note{font-size:.8125rem;color:hsl(var(--subtle))}
.block{background:hsl(var(--surface));border:1px solid hsl(var(--border));border-radius:6px;padding:1rem;margin:1rem 0}
.head{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:center;justify-content:space-between}
.chip{display:inline-flex;align-items:center;gap:.4rem;padding:.15rem .7rem;border:1.5px solid currentColor;border-radius:999px;font-weight:600;font-size:.875rem}
.chip svg{width:14px;height:14px;fill:currentColor}
.t-cell{color:hsl(var(--tier-cell))}.t-spot{color:hsl(var(--tier-spot))}.t-region{color:hsl(var(--tier-region))}.t-pending{color:hsl(var(--tier-pending))}
.verdict{font-family:var(--font-mono);font-size:.8125rem;overflow-wrap:anywhere}
.scroll{overflow-x:auto;max-width:100%}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;vertical-align:top;padding:.4rem .6rem;border-bottom:1px solid hsl(var(--border))}
th{font-weight:600}
.numbers td.v{font-weight:600;white-space:nowrap}
.pass{font-weight:600}
.legend{display:flex;flex-wrap:wrap;gap:.25rem 1.25rem;list-style:none;margin:.25rem 0 .6rem;padding:0;font-size:.8125rem}
.legend li{display:flex;align-items:center;gap:.4rem}
.legend svg{width:20px;height:20px;flex:none}
.mapbox{overflow:auto;width:fit-content;min-width:12rem;max-width:100%;max-height:80vh;border:1px solid hsl(var(--border-strong));border-radius:4px;background:hsl(var(--map-ground))}
.mapbox svg{display:block}
.wincap{min-height:1.5em;font-size:.8125rem;font-family:var(--font-mono);margin:.4rem 0 0;overflow-wrap:anywhere}
.axis{fill:hsl(220 22% 12%);font:11px var(--font-sans)}
img.overlay{max-width:100%;height:auto;border:1px solid hsl(var(--border));border-radius:4px;display:block}
ul.plain{margin:.25rem 0;padding-left:1.2rem}
code,.mono{font-family:var(--font-mono);font-size:.8125rem;overflow-wrap:anywhere}
ul.inputs{list-style:none;margin:0;padding:0}
ul.inputs li{padding:.4rem 0;border-bottom:1px solid hsl(var(--border))}
ul.inputs .sha{font-family:var(--font-mono);font-size:.75rem;word-break:break-all}
@media (max-width:520px){main{padding:.5rem}.block{padding:.7rem}th,td{padding:.3rem .4rem}
.numbers thead{display:none}.numbers tr{display:block;padding:.4rem 0;border-bottom:1px solid hsl(var(--border))}
.numbers th,.numbers td{display:block;border:0;padding:.1rem 0}.numbers td.v{white-space:normal}
.numbers td::before{content:attr(data-label) ": ";font-weight:400;color:hsl(var(--muted))}}
@media print{body{background:#fff;color:#111}.block{break-inside:avoid-page;border-color:#999}.mapbox{overflow:visible;max-height:none}
:root{--surface:0 0% 100%;--foreground:220 22% 12%;--muted:220 10% 32%;--subtle:220 8% 38%;--border:220 12% 70%;--tier-cell:180 80% 26%;
--tier-spot:260 50% 42%;--tier-region:34 100% 31%;--tier-pending:0 65% 30%}}
"""

SCRIPT = """
document.querySelectorAll('.winmap').forEach(function(box){
var d=JSON.parse(box.querySelector('script').textContent),rs=box.querySelectorAll('svg.map g rect'),cap=box.querySelector('.wincap'),at={};
rs.forEach(function(r,i){r.i=i;r.tabIndex=i?-1:0;at[d.w[i][0]+','+d.w[i][1]]=r;});
var say=function(e){var r=e.target;if(r.i===undefined)return;var w=d.w[r.i],t='Window '+w[0]+', '+w[1]+' ('+d.size+' um); role '+d.r[w[3]]+'; '+d.s[w[2]];
if(w[4]!==null)t+='; offset ('+w[4]+', '+w[5]+') um, length '+w[6]+' um';else if(w[8])t+='; '+w[8];
if(w[7]!==null)t+='; '+w[7]+' landmarks';cap.textContent=t;};
var svg=box.querySelector('svg.map');
['mouseover','focusin','click'].forEach(function(n){svg.addEventListener(n,say);});
svg.addEventListener('keydown',function(e){var k={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key],r=e.target;
if(!k||r.i===undefined)return;var w=d.w[r.i],n=at[(w[0]+k[0])+','+(w[1]+k[1])];
if(n){e.preventDefault();r.tabIndex=-1;n.tabIndex=0;n.focus();}});});
"""


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def num(value, digits: int = 3) -> str:
    if value is None:
        return "not measured"
    return f"{float(value) + 0.0:.{digits}g}"


def share(value) -> str:
    return "not recorded" if value is None else f"{float(value):.2f}"


def raw(value) -> str:
    return json.dumps(value)


def read_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else {}
    except (OSError, ValueError):
        return {}


def option_lines(options: dict) -> list[str]:
    out = []
    for flag, value in options.items():
        if value in (None, False, "", 0):
            continue
        out.append(flag if value is True else f"{flag} {value}")
    return out


def differing_settings(settings: dict | None, limits: dict | None, options: dict) -> list[str]:
    out = option_lines(options)
    for key, default in vars(Settings()).items():
        got = (settings or {}).get(key)
        if got is not None and got != default:
            out.append(f"{key} = {got:g} (default {default:g})")
    for key, value in ((settings or {}).get("config") or {}).items():
        if key in config.DEFAULTS and value != config.DEFAULTS[key]:
            out.append(f"{key} = {value} (default {config.DEFAULTS[key]})")
    if (settings or {}).get("elastic"):
        out.append("--elastic")
    return out


def source_sentence(doc: dict) -> str:
    source = doc.get("source")
    if source == "manual":
        return "set by hand in the review app, then measured"
    if source == "supplied":
        return f"a transform that was supplied (an alignment file, or a layer frame the vendor declares), measured and kept; proposer {doc.get('proposer')}"
    return f"fitted here by TissueTie (proposer {doc.get('proposer')}), then measured on windows it was not fitted or selected on"


def window_state(w: dict, limits: dict) -> str:
    if w.get("state") == "inconclusive":
        return "inconclusive"
    if w.get("state") != "measured" or w.get("length_um") is None:
        return "unmeasurable"
    length = float(w["length_um"])
    if limits.get("nucleus_level") is not None and length <= limits["nucleus_level"]:
        return "nucleus"
    if limits.get("tissue_level") is not None and length <= limits["tissue_level"]:
        return "tissue"
    return "beyond"


def window_role(w: dict) -> str:
    return w.get("set") if w.get("set") in ("fit", "select", "report") else ("report" if w.get("report") else "fit")


def swatch(state: str) -> str:
    fill = {"nucleus": "hsl(var(--seq-0))", "tissue": "hsl(var(--seq-3))", "beyond": "hsl(var(--seq-5))"}.get(state, "hsl(var(--map-ground))")
    extra = {"beyond": '<path d="M6 6 14 14M14 6 6 14" stroke="#fff" stroke-width="1.5"/>',
             "inconclusive": '<path d="M3 17 17 3M3 11 11 3M9 17 17 9" stroke="hsl(var(--map-hatch))" stroke-width="1.5"/>'}.get(state, "")
    dash = ' stroke-dasharray="2 2"' if state == "unmeasurable" else ""
    return (f'<svg viewBox="0 0 20 20" aria-hidden="true">{PLATE}<rect x="3" y="3" width="14" height="14" fill="{fill}" '
            f'stroke="hsl(var(--map-unread))" stroke-width="1"{dash}/>{extra}</svg>')


def role_swatch(role: str) -> str:
    colour, width, dash = ROLE_STROKES[role]
    return (f'<svg viewBox="0 0 20 20" aria-hidden="true">{PLATE}<rect x="4" y="4" width="12" height="12" fill="hsl(var(--map-ground))" '
            f'stroke="{colour}" stroke-width="{width}"{dash}/></svg>')


STATE_NAMES = [name for _, name in STATES]
FILLS = ("hsl(var(--seq-0))", "hsl(var(--seq-3))", "url(#b{n})", "url(#h{n})", "none")
STATE_INDEX = {key: i for i, (key, _) in enumerate(STATES)}
ROLE_INDEX = {key: i for i, (key, _) in enumerate(ROLES)}
TARGET_WIDTH_PX = 900


def map_css(n: int, cell: int) -> str:
    rules = []
    widths = (max(1.5, cell * 0.14), max(1.0, cell * 0.09), 1)
    for si in range(len(STATES)):
        for ri, role in enumerate(("report", "select", "fit")):
            colour, _, dash = ROLE_STROKES[role]
            dash = f"stroke-dasharray:{max(2, cell * 0.25):.0f} {max(1, cell * 0.12):.0f};" if role == "select" else ""
            rules.append(f"#m{n} .k{si}{ri}{{fill:{FILLS[si].format(n=n)};stroke:{colour};stroke-width:{widths[ri]:.1f};{dash}}}")
    return "".join(rules) + (f"#m{n} g rect:hover,#m{n} g rect:focus{{stroke:hsl(212 50% 34%);stroke-width:3;outline:none}}")


def map_svg(windows: list[dict], limits: dict, n: int = 0) -> tuple[str, dict, str]:
    xs, ys = [w["x"] for w in windows], [w["y"] for w in windows]
    x0, y0 = min(xs), min(ys)
    columns, rows = max(xs) - x0 + 1, max(ys) - y0 + 1
    cell = max(CELL_MIN_PX, min(CELL_MAX_PX, TARGET_WIDTH_PX // columns))
    size_um = float(windows[0].get("size_um") or 160.0)
    pad, strip, size = 8, 34, cell - 2
    width, height = columns * cell + 2 * pad, rows * cell + 2 * pad + strip
    counts = {name: 0 for name, _ in STATES}
    ordered = sorted(windows, key=lambda w: (w["y"], w["x"]))
    rects, rows_data = [], []
    for w in ordered:
        state, role = window_state(w, limits), window_role(w)
        counts[state] += 1
        si, ri = STATE_INDEX[state], ROLE_INDEX[role]
        rects.append(f'<rect class=k{si}{ri} x={(w["x"] - x0) * cell + 1} y={(w["y"] - y0) * cell + 1} width={size} height={size} />')
        measured = w.get("state") == "measured" and w.get("offset_um") is not None
        rows_data.append([w["x"], w["y"], si, ri, *(([round(float(w["offset_um"][0]) + 0.0, 3), round(float(w["offset_um"][1]) + 0.0, 3),
                          round(float(w["length_um"]) + 0.0, 3)]) if measured else [None, None, None]), w.get("n_points"),
                          None if measured else (w.get("reason") or None)])
    bar_um = next((b for b in BAR_UM if b / size_um * cell >= 48), BAR_UM[-1])
    bar_px = bar_um / size_um * cell
    by = rows * cell + 2 * pad + 12
    label = f"{bar_um / 1000:g} mm" if bar_um >= 1000 else f"{bar_um} um"
    bar = (f'<path d="M{pad} {by}h{bar_px:.1f}M{pad} {by - 4}v8M{pad + bar_px:.1f} {by - 4}v8" stroke="hsl(220 22% 12%)" stroke-width="2" fill="none"/>'
           f'<text class="axis" x="{pad}" y="{by + 18}">{label}</text>')
    defs = (f'<defs><pattern id="b{n}" width="{cell}" height="{cell}" patternUnits="userSpaceOnUse"><rect width="{cell}" height="{cell}" '
            f'fill="hsl(var(--seq-5))"/><path d="M4 4L{cell - 4} {cell - 4}M{cell - 4} 4L4 {cell - 4}" stroke="#fff" stroke-width="1.5" fill="none"/></pattern>'
            f'<pattern id="h{n}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" '
            'fill="hsl(var(--map-ground))"/><path d="M0 0V6" stroke="hsl(var(--map-hatch))" stroke-width="2"/></pattern></defs>')
    svg = (f'<svg class=map tabindex=-1 width={width} height={height} viewBox="0 0 {width} {height}" role="group" aria-label="Map of the section\'s windows">{defs}'
           f'<g transform="translate({pad} {pad})">{"".join(rects)}</g>{bar}</svg>')
    data = json.dumps({"size": size_um, "s": STATE_NAMES, "r": [t.split(" window")[0] for _, t in ROLES], "w": rows_data}, separators=(",", ":"))
    return svg, counts, data.replace("</", "<\\/")


def tier_chip(tier: str) -> str:
    name, shape, colour = TIERS.get(tier, TIERS["pending"])
    return f'<span class="chip t-{colour}"><svg viewBox="0 0 14 14" aria-hidden="true">{SHAPES[shape]}</svg><span>{name}</span></span>'


def pass_cell(ok: bool | None, yes: str, no: str = "Not met") -> str:
    if ok is None:
        return '<td class="pass" data-label="Result">Not applicable</td>'
    text = (yes if ok else no).replace("Not met", NOT_MET)
    return f'<td class="pass" data-label="Result">{esc(text)}</td>'


def numbers_table(view: dict) -> str:
    m, limits = view["measurement"], view["limits"]
    needs, residual = m.get("needs") or {}, view["residual_um"]
    has_nucleus = "nucleus_level" in (m.get("limits_um") or {"nucleus_level": 1})
    if m.get("route") == "image keypoints":
        statistic = "90th percentile of the image matches the fit did not see"
    elif m.get("n_measured"):
        statistic = "observed 90th percentile of the measured windows' offset lengths, on windows the fit did not see"
    else:
        statistic = f"the error as stored, from the basis {view.get('basis') or 'not recorded'}; no window was measured"
    if residual is None:
        first = '<td class="pass" data-label="Result">Not measured</td>'
    elif residual <= limits["nucleus_um"] and has_nucleus:
        first = pass_cell(True, "Pass, within the nucleus limit")
    elif residual <= limits["tissue_um"]:
        first = pass_cell(True, "Pass, within the tissue limit")
    else:
        first = pass_cell(False, "")
    err_limit = f"{limits['nucleus_um']:g} um nucleus, {limits['tissue_um']:g} um tissue" if has_nucleus else f"{limits['tissue_um']:g} um tissue"
    covered, unread = m.get("covered_share"), m.get("largest_unread_share")
    need_cov, need_unread = needs.get("covered_share"), needs.get("largest_unread_share_max")
    rows = [("residual_um", "Reported error", statistic, residual, "not measured" if residual is None else f"{num(residual)} um", err_limit,
             first),
            ("covered_share", "Share of the section measured",
             "measured windows over the windows with enough landmarks (the covered share)", covered, share(covered),
             "not recorded" if need_cov is None else f"at least {need_cov:g}",
             pass_cell(None if covered is None or need_cov is None else covered >= need_cov, "Pass")),
            ("largest_unread_share", "Largest unread share",
             "the largest connected group of unread windows, as a share of the windows with enough landmarks", unread, share(unread),
             "not recorded for this route" if need_unread is None else f"at most {need_unread:g}",
             pass_cell(None if unread is None or need_unread is None else unread <= need_unread, "Pass"))]
    body = "".join(f'<tr><th scope="row">{esc(label)}<div class="note">{esc(what)}</div></th>'
                   f'<td class="v" data-label="Value" data-field="{key}" data-value="{esc(raw(value))}">{esc(shown)}</td>'
                   f'<td data-label="Limit">{esc(limit)}</td>{cell}</tr>'
                   for key, label, what, value, shown, limit, cell in rows)
    return ('<div class="scroll"><table class="numbers"><thead><tr><th>What</th><th>Value</th><th>Limit</th><th>Result</th></tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def map_block(view: dict, n: int = 0) -> str:
    m = view["measurement"]
    windows = m.get("window_map") or []
    if not windows:
        return "<p>No window map is stored for this section.</p>"
    limits = m.get("limits_um") or {}
    svg, counts, data = map_svg(windows, limits, n)
    cell = max(CELL_MIN_PX, min(CELL_MAX_PX, TARGET_WIDTH_PX // (max(w["x"] for w in windows) - min(w["x"] for w in windows) + 1)))
    used = [(k, t) for k, t in STATES if k != "nucleus" or limits.get("nucleus_level") is not None]
    bound = {"nucleus": limits.get("nucleus_level"), "tissue": limits.get("tissue_level")}
    items = "".join(f"<li>{swatch(k)}<span>{esc(t)}{'' if bound.get(k) is None else f' ({bound[k]:g} um)'}: {counts[k]}</span></li>"
                    for k, t in used)
    roles = "".join(f"<li>{role_swatch(r)}<span>{esc(t)}</span></li>" for r, t in ROLES)
    return (f'<div class="winmap" id="m{n}"><style>{map_css(n, cell)}</style><ul class="legend" aria-label="Window states">{items}</ul>'
            f'<ul class="legend" aria-label="Window roles">{roles}</ul>'
            f'<div class="mapbox" tabindex="-1">{svg}</div>'
            '<p class="wincap" aria-live="polite">Hover or focus a window, then use the arrow keys, to read its offset and state. '
            'Tab enters the map once and leaves it once.</p>'
            f'<noscript><p class="note">The offsets of the windows are shown on hover or focus and need JavaScript.</p></noscript>'
            f'<script type="application/json">{data}</script></div>')


def overlay_bytes(path: Path) -> tuple[bytes, tuple[int, int], tuple[int, int]]:
    from PIL import Image

    with Image.open(path) as img:
        size = img.size
        if max(size) <= EMBED_LONG_SIDE:
            return Path(path).read_bytes(), size, size
        small = img.convert("RGB")
        small.thumbnail((EMBED_LONG_SIDE, EMBED_LONG_SIDE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        small.save(out, "JPEG", quality=EMBED_QUALITY, optimize=True)
        return out.getvalue(), size, small.size


def overlay_block(view: dict) -> str:
    path = view.get("overlay")
    if path and Path(path).is_file():
        data, full, shown = overlay_bytes(Path(path))
        where = f"sections/{view['section']}/{view['layer']}/{OVERLAY_FILE}"
        note = (f"This picture is reduced from {full[0]} by {full[1]} to {shown[0]} by {shown[1]} pixels for this page; " if shown != full
                else "") + f"the full picture is {where} in the project folder."
        return (f'<img class="overlay" alt="The layer\'s points drawn over the tissue image for {esc(view["section"])}" '
                f'src="data:image/jpeg;base64,{base64.b64encode(data).decode("ascii")}"><p class="note">{esc(note[0].upper() + note[1:])}</p>')
    return f"<p>No overlay picture is stored for this section. {esc(view.get('overlay_note') or 'tissuetie align writes one.')}</p>"


def list_block(lines: list[str], empty: str) -> str:
    return "<ul class=\"plain\">" + "".join(f"<li>{esc(l)}</li>" for l in lines) + "</ul>" if lines else f"<p>{esc(empty)}</p>"


def inputs_table(inputs: list[dict]) -> str:
    if not inputs:
        return "<p>No input files were recorded.</p>"
    rows = []
    for i in inputs:
        sha = i.get("sha256") or f"partial: first 64 MB {i.get('sha256_first_64MB')}, last 64 MB {i.get('sha256_last_64MB')}"
        rows.append(f'<li><span class="mono">{esc(Path(i["path"]).name)}</span> <span class="note">{esc(i.get("size", ""))} bytes</span>'
                    f'<div class="sha">SHA-256 {esc(sha)}</div></li>')
    return '<ul class="inputs">' + "".join(rows) + "</ul>"


def section_block(view: dict, index: int) -> str:
    checked = (f'<table class="checked"><tbody><tr><th scope="row">Transform</th><td>{esc(view["source"])}</td></tr>'
               f'<tr><th scope="row">Settings that differ from the defaults</th><td>'
               f'{list_block(view["settings"], "None: every setting is the default.")}</td></tr>'
               f'<tr><th scope="row">Package version</th><td>{esc(view["version"])}</td></tr></tbody></table>'
               f"<h3>Input files</h3>{inputs_table(view['inputs'])}<p class=\"note\">{esc(TIER_SENTENCE)}</p>")
    return (f'<section class="block" id="section-{index}" data-section="{esc(view["section"])}" data-layer="{esc(view["layer"])}" '
            f'data-tier="{esc(view["tier"])}"><div class="head"><h2>{esc(view["section"])} / {esc(view["layer"])}</h2>{tier_chip(view["tier"])}</div>'
            f'<p class="verdict">{esc(view["verdict"])}</p>'
            f"<h3>Numbers</h3>{numbers_table(view)}"
            f"<h3>Window map</h3>{map_block(view, index)}"
            f"<h3>Overlay</h3>{overlay_block(view)}"
            f'<h3>Reasons and next steps</h3>{list_block(view["details"], "No reason is recorded: the section has a tier.")}'
            f'{list_block(["Next: " + s for s in view["next"]], "") if view["next"] else ""}'
            f"<h3>What was checked</h3>{checked}</section>")


def render(views: list[dict], title: str) -> str:
    blocks = "".join(section_block(v, i) for i, v in enumerate(views, 1))
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)}</title><style>{CSS}</style></head><body><main><h1>{esc(title)}</h1>"
            f'<p class="note">Written by tissuetie {esc(__version__)}. Every number comes from the record the run wrote.</p>{blocks}'
            f"</main><script>{SCRIPT}</script></body></html>")


def write(path, views: list[dict], title: str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(views, title), encoding="utf-8")
    return path


def project_options(pair: dict, run: dict | None) -> dict:
    options = {flag: pair.get(key) for key, flag in FLAGS.items()}
    options.update({flag: Path(pair[key]).name for key, flag in FILE_FLAGS.items() if pair.get(key)})
    options["--seed"] = pair.get("seed")
    options["--elastic"] = bool(pair.get("elastic"))
    options["--pixel-size-confirmed"] = bool(pair.get("pixel_size_confirmed"))
    return options


def view_from_project(root, pair: dict, doc: dict, m: dict, folder: Path) -> dict:
    run = (doc.get("audit") or {}).get("run") or {}
    settings = dict(run.get("settings") or {})
    inputs = (doc.get("audit") or {}).get("inputs") or pair.get("inputs") or []
    limits = doc.get("limits") or {}
    return {"section": doc["section"], "layer": doc["layer"], "tier": doc.get("tier") or "pending", "residual_um": doc.get("residual_um"),
            "limits": limits, "basis": doc.get("measurement_kind"), "verdict": verdict.align_line(doc),
            "details": verdict.align_details(doc) + [n for n in m.get("notes") or [] if n not in verdict.align_details(doc)], "measurement": m.get("measurement") or {}, "source": source_sentence(doc),
            "next": advice.next_steps(advice.merged(root, doc, m)), "inputs": inputs,
            "settings": differing_settings(settings, limits, project_options(pair, run)),
            "version": (f"tissuetie {doc.get('tissuetie_version')}" if doc.get("tissuetie_version") in (None, __version__)
                        else f"measured with tissuetie {doc.get('tissuetie_version')}; this report written by tissuetie {__version__}"),
            "overlay": folder / OVERLAY_FILE, "overlay_note": "tissuetie align writes one unless --no-overlay is given."}


def view_from_check(r: dict, options: dict) -> dict:
    d = r["detail"]
    record, m = d["record"], d["measurement"]
    return {"section": r["section"], "layer": r["layer"], "tier": r["tier"], "residual_um": r["residual_um"], "limits": r["limits"],
            "basis": r["basis"], "verdict": verdict.check_line(r), "details": verdict.check_details(r) + [x["text"] for x in record["reasons"]
                                                                                    if x["text"] not in verdict.check_details(r)],
            "measurement": m.get("measurement") or {}, "source": r["transform"], "next": advice.next_steps(r), "inputs": d["inputs"],
            "settings": differing_settings({"nucleus_residual_um": r["limits"]["nucleus_um"], "tissue_residual_um": r["limits"]["tissue_um"]},
                                           r["limits"], options),
            "version": f"tissuetie {__version__}", "overlay": None,
            "overlay_note": "tissuetie check writes none; tissuetie align writes one."}


def project_views(root, pairs=None) -> list[dict]:
    from .project import ProjectError, pair_files, read_project

    root = Path(root)
    project = read_project(root)
    wanted = {tuple(p) for p in pairs} if pairs else None
    views = []
    for pair in project["pairs"]:
        if wanted is not None and (pair["section"], pair["layer"]) not in wanted:
            continue
        folder = root / "sections" / pair["section"] / pair["layer"]
        transform, measurement = pair_files(folder)
        doc = read_json(transform)
        if not doc:
            raise ProjectError(f"{pair['section']}/{pair['layer']}: the project holds no readable transform.json. Run `tissuetie align` again.")
        views.append(view_from_project(root, pair, doc, read_json(measurement), folder))
    if not views:
        raise ProjectError("no section in the project matches. Name sections that `tissuetie align` wrote, or leave --section out.")
    return views


def write_project_report(root, path, pairs=None) -> Path:
    from .project import read_project

    project = read_project(Path(root))
    return write(path, project_views(root, pairs), f"TissueTie quality report: {project['name']}")
