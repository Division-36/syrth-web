"""HTML views: an operator console for a trace-certificate analyser.

The visual system follows the tool's actual output: monospaced data, line
numbers, a source-to-sink path rendered like a stack trace, and colour reserved
for severity. It is a working console, not a marketing page.
"""

from __future__ import annotations

import html
from typing import Any
from urllib.parse import urlencode

SEVERITIES = ("critical", "high", "medium", "low", "info")

STYLE = """:root {
  --bg: #f7f7fb; --surface: #ffffff; --surface-2: #f3f3f8; --line: #e7e7ef;
  --line-strong: #d8d8e4; --text: #1c1b22; --muted: #6b6a7b; --faint: #9b9aab;
  --accent: #6e56f8; --accent-soft: #efecff; --nav: #10141f; --nav-text: #c9cede;
  --nav-muted: #7d8496; --nav-line: #232a3a;
  --critical: #d93636; --high: #c96a09; --medium: #9a7400; --low: #1f7a4d; --info: #54618f;
  --mono: ui-monospace, "Cascadia Code", "JetBrains Mono", "SFMono-Regular", Consolas, monospace;
  --sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Helvetica, sans-serif;
}
* { box-sizing: border-box; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.skip { position: absolute; left: -999px; top: 0; background: var(--accent); color: #fff;
  padding: .5rem .8rem; z-index: 100; }
.skip:focus { left: 1rem; top: 1rem; }
html { color-scheme: light; }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 14px/1.55 var(--sans); -webkit-font-smoothing: antialiased; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; text-underline-offset: 2px; }
.app { display: grid; grid-template-columns: 216px minmax(0, 1fr); min-height: 100vh; }
.rail { background: var(--nav); color: var(--nav-text); padding: 1.1rem .9rem;
  position: sticky; top: 0; height: 100vh; display: flex; flex-direction: column; gap: .4rem; }
.brand { display: flex; align-items: center; gap: .55rem; color: #fff; font-weight: 800;
  letter-spacing: .14em; font-size: .9rem; padding: .2rem .4rem 1.2rem; }
.brand svg { color: var(--accent); flex: none; }
.brand span { color: var(--nav-muted); font-weight: 500; letter-spacing: 0; }
.brand:hover { text-decoration: none; }
.rail nav { display: flex; flex-direction: column; gap: 2px; }
.rail-link { display: flex; align-items: center; gap: .65rem; color: var(--nav-text);
  padding: .5rem .6rem; border-radius: 7px; font-size: 13px; }
.rail-link svg { flex: none; opacity: .75; }
.rail-link:hover { background: #1a2133; text-decoration: none; color: #fff; }
.rail-link.active { background: #1a2133; color: #fff; }
.rail-link.active svg { color: var(--accent); opacity: 1; }
.rail-foot { margin-top: auto; color: var(--nav-muted); font-size: 11px; line-height: 1.6;
  padding: .4rem .6rem; border-top: 1px solid var(--nav-line); }
.main { display: flex; flex-direction: column; min-width: 0; }
.topbar { height: 52px; background: var(--surface); border-bottom: 1px solid var(--line);
  display: flex; align-items: center; gap: 1rem; padding: 0 1.6rem; }
.crumb { font-family: var(--mono); font-size: 12px; color: var(--muted); }
.top-actions { margin-left: auto; font-size: 11px; letter-spacing: .08em;
  text-transform: uppercase; color: var(--faint); }
.content { padding: 1.8rem 1.6rem 2rem; max-width: 1180px; width: 100%; }
h1, h2, h3 { font-family: var(--sans); font-weight: 700; letter-spacing: -.015em; }
h1 { font-size: clamp(1.3rem, 2.4vw, 1.7rem); line-height: 1.25; margin: 0 0 .8rem; }
h2 { font-size: .72rem; letter-spacing: .14em; text-transform: uppercase; color: var(--muted);
  margin: 2.2rem 0 .8rem; font-weight: 700; }
h3 { font-size: .95rem; margin: 1.2rem 0 .5rem; }
p { margin: .5rem 0; }
.sub { color: var(--muted); }
.faint { color: var(--faint); }
.eyebrow { font-family: var(--mono); font-size: .68rem; letter-spacing: .16em;
  text-transform: uppercase; color: var(--accent); margin-bottom: .8rem; }
.lead { font-size: 1rem; color: var(--muted); max-width: 44rem; }
.mono { font-family: var(--mono); }
.cmd { font-family: var(--mono); color: var(--low); }
.cmd::before { content: "$ "; color: var(--faint); }
.cursor { display: inline-block; width: .55em; height: 1.05em; background: var(--low);
  vertical-align: -2px; animation: blink 1.2s steps(1) infinite; }
@keyframes blink { 50% { opacity: 0; } }
.panel { border: 1px solid var(--line); background: var(--surface); border-radius: 10px;
  box-shadow: 0 1px 2px rgba(20, 20, 40, .04); overflow: hidden; }
.panel + .panel { margin-top: 1rem; }
.panel-head { padding: .6rem .9rem; border-bottom: 1px solid var(--line); font-size: 11px;
  letter-spacing: .12em; text-transform: uppercase; color: var(--muted); font-weight: 600;
  display: flex; gap: 1rem; align-items: center; background: #fbfbfd; }
.panel-head .right { margin-left: auto; color: var(--faint); font-weight: 500; }
.panel-body { padding: 1.1rem .9rem; }
.split { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1.2rem; }
@media (min-width: 980px) {
  .split { grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); align-items: start; }
  .aside { position: sticky; top: 1rem; }
}
label { display: block; margin: 1rem 0 .3rem; font-size: 11px; letter-spacing: .1em;
  text-transform: uppercase; color: var(--muted); font-weight: 600; }
label:first-of-type { margin-top: 0; }
input, select, textarea { width: 100%; padding: .55rem .65rem; border: 1px solid var(--line-strong);
  border-radius: 8px; background: var(--surface); color: var(--text); font: 13px var(--sans); }
input:focus, select:focus, textarea:focus { outline: none; border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft); }
textarea { min-height: 5rem; resize: vertical; }
.check { display: flex; gap: .55rem; align-items: flex-start; font-size: 12px;
  letter-spacing: 0; text-transform: none; font-weight: 400; color: var(--muted);
  margin-top: .8rem; }
.check input { width: auto; margin-top: .15rem; flex: none; accent-color: var(--accent); }
button, .button { display: inline-flex; align-items: center; gap: .45rem; border: 1px solid var(--accent);
  border-radius: 8px; padding: .5rem 1rem; background: var(--accent); color: #fff;
  font: 600 12px var(--sans); letter-spacing: .02em; cursor: pointer; }
button:hover, .button:hover { filter: brightness(1.07); text-decoration: none; }
button.secondary, .button.secondary { background: var(--surface); color: var(--accent); }
button.danger { background: var(--surface); color: var(--critical); border-color: var(--critical); }
.toolbar { display: flex; gap: .8rem; align-items: center; flex-wrap: wrap; }
.tag { display: inline-flex; align-items: center; gap: .35rem; font-size: 10px;
  letter-spacing: .08em; text-transform: uppercase; font-weight: 700; }
.tag::before { content: ""; width: 6px; height: 6px; border-radius: 2px;
  background: currentColor; }
.sev-critical { color: var(--critical); }
.sev-high { color: var(--high); }
.sev-medium { color: var(--medium); }
.sev-low { color: var(--low); }
.sev-info, .sev-unknown { color: var(--info); }
.tag.sev-critical, .tag.sev-high, .tag.sev-medium, .tag.sev-low, .tag.sev-info {
  border-radius: 4px; padding: .06rem .38rem; }
.tag.sev-critical { background: rgba(217, 54, 54, .10); }
.tag.sev-high { background: rgba(201, 106, 9, .12); }
.tag.sev-medium { background: rgba(154, 116, 0, .12); }
.tag.sev-low { background: rgba(31, 122, 77, .12); }
.tag.sev-info { background: rgba(84, 97, 143, .12); }
.copy { border: 1px solid var(--line); background: var(--surface); color: var(--muted);
  border-radius: 5px; font: 10px var(--mono); padding: .05rem .35rem; cursor: pointer; }
.copy:hover { color: var(--accent); border-color: var(--accent); }
.timeline { display: flex; gap: .5rem; align-items: center; flex-wrap: wrap; }
.timeline .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--line-strong); }
.timeline .dot.on { background: var(--accent); }
.timeline .dot.done { background: var(--low); }
.timeline .label { font-size: 11px; color: var(--muted); text-transform: uppercase;
  letter-spacing: .08em; }
.chip { font-size: 11px; color: var(--muted); border: 1px solid var(--line);
  background: var(--surface); border-radius: 6px; padding: .06rem .45rem;
  font-family: var(--mono); }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: .45rem .5rem; border-bottom: 1px solid var(--line);
  font-size: 12.5px; vertical-align: top; }
th { font-size: 10px; letter-spacing: .1em; text-transform: uppercase; color: var(--faint);
  font-weight: 600; border-bottom-color: var(--line-strong); }
tr:last-child td { border-bottom: 0; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; }
.kv { display: grid; grid-template-columns: max-content 1fr; gap: .3rem 1rem;
  font-size: 12.5px; margin: 0; }
.kv dt { color: var(--faint); }
.kv dd { margin: 0; }
.finding { border-bottom: 1px solid var(--line); border-left: 2px solid transparent; }
.finding:hover { background: #fbfbfe; }
.finding[open] { border-left-color: var(--accent); background: #fcfcff; }
.finding summary { cursor: pointer; list-style: none; display: grid;
  grid-template-columns: 3.2rem 7rem 6.2rem minmax(0, 1fr) auto; gap: .7rem;
  align-items: baseline; padding: .62rem .6rem .62rem .8rem; font-size: 12.5px; }
.finding summary::-webkit-details-marker { display: none; }
.finding summary .idx { color: var(--faint); font-family: var(--mono); }
.finding summary .loc { color: var(--muted); overflow: hidden; text-overflow: ellipsis;
  white-space: nowrap; }
.finding summary .lik { color: var(--faint); font-variant-numeric: tabular-nums; }
.finding .body { padding: .2rem .8rem 1.1rem 4.6rem; border-top: 1px dashed var(--line); }
.casefile { border-bottom: 1px solid var(--line); padding-bottom: 1rem; margin-bottom: 1.2rem; }
.strip { display: flex; flex-wrap: wrap; gap: 1.6rem; margin-top: 1rem; }
.strip .item b { display: block; font-size: 1.35rem; line-height: 1.1;
  font-variant-numeric: tabular-nums; }
.strip .item span { font-size: 10px; text-transform: uppercase; letter-spacing: .1em;
  color: var(--muted); }
.riskline { display: flex; height: 8px; margin: 1rem 0 .45rem; background: var(--surface-2);
  border-radius: 2px; overflow: hidden; }
.riskline i { display: block; height: 100%; }
.riskline .sev-critical { background: var(--critical); }
.riskline .sev-high { background: var(--high); }
.riskline .sev-medium { background: var(--medium); }
.riskline .sev-low { background: var(--low); }
.riskline .sev-info { background: var(--info); }
.filters { display: flex; gap: 1rem; align-items: end; flex-wrap: wrap;
  padding: 0 0 1rem; border-bottom: 1px solid var(--line); margin-bottom: 1rem; }
.workbench { display: grid; gap: 1rem; grid-template-columns: minmax(0, 1fr); }
@media (min-width: 1000px) {
  .workbench { grid-template-columns: minmax(0, .95fr) minmax(0, 1.15fr); align-items: start; }
  .detail-pane { position: sticky; top: 1rem; }
}
.find-list { padding: 0; }
.find-row { display: grid; grid-template-columns: 2.4rem auto 1fr auto;
  grid-template-areas: "idx sev cwe lik" ". where where where";
  gap: .15rem .6rem; align-items: baseline; padding: .5rem .8rem;
  border-bottom: 1px solid var(--line); color: var(--text); font-size: 12.5px; }
.find-row:last-child { border-bottom: 0; }
.find-row:hover { background: #f6f6fb; text-decoration: none; }
.find-row.active { background: var(--accent-soft); box-shadow: inset 2px 0 0 var(--accent); }
.find-row[data-sev="critical"] { border-left: 3px solid var(--critical); }
.find-row[data-sev="high"] { border-left: 3px solid var(--high); }
.find-row[data-sev="medium"] { border-left: 3px solid var(--medium); }
.find-row[data-sev="low"] { border-left: 3px solid var(--low); }
.find-row[data-sev="info"] { border-left: 3px solid var(--info); }
.find-row .idx { grid-area: idx; color: var(--faint); font-family: var(--mono); }
.find-row .tag { grid-area: sev; }
.find-row .mono { grid-area: cwe; }
.find-row .where { grid-area: where; color: var(--muted); font-size: 11.5px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.find-row .lik { grid-area: lik; color: var(--faint); font-variant-numeric: tabular-nums; }
.path { margin: .7rem 0 0; }
.path .node { display: grid; grid-template-columns: 3.6rem 5.4rem 7rem minmax(0, 1fr);
  gap: .6rem; font-size: 12px; padding: .3rem 0 .3rem 1rem; position: relative;
  border-left: 1px solid var(--line-strong); margin-left: .35rem; }
.path .node::before { content: ""; position: absolute; left: 0; top: .9rem; width: .55rem;
  border-top: 1px solid var(--line-strong); }
.path .node .line { color: var(--faint); text-align: right; font-family: var(--mono); }
.path .node .kind { font-size: 10px; text-transform: uppercase; letter-spacing: .07em;
  font-weight: 700; padding-top: .12rem; }
.path .node.k-source .kind { color: var(--accent); }
.path .node.k-sink .kind { color: var(--critical); }
.path .node.k-sanitize .kind { color: var(--low); }
.path .node.k-propagate .kind { color: var(--faint); }
.path .node .edge { color: var(--muted); font-family: var(--mono); }
.path .node .detail { font-family: var(--mono); overflow-wrap: anywhere; }
.path.compact .node { grid-template-columns: 2.8rem 4.8rem minmax(0, 1fr); }
.steps3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 1.6rem; margin-top: 2.6rem; border-top: 1px solid var(--line); padding-top: 1.6rem; }
.steps3 span { font-family: var(--mono); font-size: 11px; color: var(--accent);
  letter-spacing: .12em; }
.steps3 b { display: block; font-size: 1.05rem; margin: .25rem 0 .15rem; }
.steps3 p { margin: 0; color: var(--muted); font-size: .88rem; }
pre { background: var(--surface-2); border: 1px solid var(--line); border-radius: 8px;
  padding: .8rem; overflow: auto; white-space: pre-wrap; word-break: break-word;
  font-size: 12px; }
code { font-family: var(--mono); font-size: .92em; }
.notice { border-left: 3px solid var(--accent); background: var(--accent-soft);
  padding: .6rem .9rem; margin: 1.1rem 0; color: var(--text); font-size: 12.5px;
  border-radius: 0 8px 8px 0; }
.warn { border-left-color: var(--high); background: #fdf4e8; }
.error { border-left-color: var(--critical); background: #fdeeee; }
.ok { border-left-color: var(--low); background: #eaf6ef; }
.pager { display: flex; gap: 1rem; align-items: baseline; margin: .9rem 0;
  flex-wrap: wrap; font-size: 11px; letter-spacing: .04em; text-transform: uppercase;
  color: var(--muted); }
.pager .sub { text-transform: none; letter-spacing: 0; }
.spinner { width: 10px; height: 10px; border: 1.5px solid var(--line-strong);
  border-top-color: var(--accent); border-radius: 50%; animation: spin 1s linear infinite;
  display: inline-block; }
@keyframes spin { to { transform: rotate(360deg); } }
.empty { padding: 2.2rem 1rem; text-align: center; color: var(--muted); }
.chart { display: flex; align-items: flex-end; gap: 5px; height: 92px;
  border-bottom: 1px solid var(--line-strong); padding-bottom: 2px; margin: .4rem 0 0; }
.chart .col { flex: 0 0 32px; display: flex; flex-direction: column;
  justify-content: flex-end; align-items: center; gap: .25rem; height: 100%; }
.chart .col em { font-style: normal; font-size: .65rem; color: var(--muted); }
.chart .col i { display: block; width: 100%; background: var(--accent); min-height: 2px;
  border-radius: 3px 3px 0 0; }
.chart .col span { font-size: .58rem; color: var(--faint); }
footer { border-top: 1px solid var(--line); color: var(--faint); font-size: 11px;
  margin-top: 2.5rem; padding-top: 1.2rem; }
.sponsors { margin-top: .7rem; color: var(--faint); }
.sponsors a { color: var(--muted); }
.answer { white-space: pre-wrap; font-size: 13px; line-height: 1.65;
  background: var(--surface-2); border: 1px solid var(--line); border-radius: 8px;
  padding: .9rem 1rem; margin: 1rem 0; overflow-wrap: anywhere; }
@media (max-width: 860px) {
  .app { grid-template-columns: minmax(0, 1fr); }
  .rail { position: static; height: auto; flex-direction: row; align-items: center;
    flex-wrap: wrap; }
  .rail nav { flex-direction: row; flex-wrap: wrap; }
  .rail-foot { display: none; }
  .brand { padding: .2rem .4rem; }
  .finding summary { grid-template-columns: 2.4rem 1fr auto; }
  .finding summary .loc { grid-column: 1 / -1; }
  .finding .body { padding-left: 1rem; }
  .step { grid-template-columns: 3.4rem 1fr; }
  .step .edge, .step .detail { grid-column: 1 / -1; padding-left: 3.4rem; }
}
@media print {
  .rail, .topbar, footer, form, .pager, .copy, .notice { display: none !important; }
  .app { display: block; }
  .content { max-width: none; padding: 0; }
  .panel { box-shadow: none; border-color: #bbb; break-inside: avoid; }
  .finding { break-inside: avoid; }
  .finding[open] { background: none; }
}
"""


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


ICONS = {
    "analyse": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" stroke="currentColor" stroke-width="2"/><path d="m16 16 4.5 4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    "dataset": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><ellipse cx="12" cy="6" rx="7.5" ry="3" stroke="currentColor" stroke-width="2"/><path d="M4.5 6v12c0 1.66 3.36 3 7.5 3s7.5-1.34 7.5-3V6" stroke="currentColor" stroke-width="2"/><path d="M4.5 12c0 1.66 3.36 3 7.5 3s7.5-1.34 7.5-3" stroke="currentColor" stroke-width="2"/></svg>',
    "api": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m8 7-5 5 5 5M16 7l5 5-5 5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "openapi": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M7 3h7l5 5v13H7z" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M14 3v5h5M10 13h6M10 17h6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
}


def _nav_item(key: str, href: str, label: str, active: str) -> str:
    current = ' aria-current="page"' if key == active else ""
    page = " active" if key == active else ""
    return f'<a href="{href}" class="rail-link{page}"{current}>{ICONS[key]}{label}</a>'


def layout(title: str, body: str, path: str = "~/", active: str = "") -> bytes:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="Trace-certificate analysis of a Python repository: SYRTH hosted.">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect width='24' height='24' rx='5' fill='%236e56f8'/%3E%3Cpath d='M12 5 7 7.5V12c0 3 2.1 5.2 5 6 2.9-.8 5-3 5-6V7.5L12 5Z' fill='none' stroke='white' stroke-width='1.6'/%3E%3C/svg%3E">
<title>{_e(title)}</title><style>{STYLE}</style></head>
<body>
<a class="skip" href="#main">skip to content</a>
<div class="app">
<aside class="rail">
  <a class="brand" href="/"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="5" cy="5" r="2.4" fill="currentColor"/><path d="M5 7.4v4.1c0 1.6 1.3 2.9 2.9 2.9h8.2c1.6 0 2.9 1.3 2.9 2.9v.3" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><rect x="16.7" y="17.6" width="4.6" height="4.6" rx="1" fill="currentColor"/></svg>SYRTH<span>web</span></a>
  <nav>
    {_nav_item("analyse", "/", "analyse", active)}
    {_nav_item("dataset", "/stats", "dataset", active)}
    {_nav_item("api", "/v1/meta", "api", active)}
    {_nav_item("openapi", "/openapi.yaml", "openapi", active)}
  </nav>
  <div class="rail-foot">offline analyser &middot; no suppression
    <div class="sponsors">supported by
      <a href="https://sentry.io">Sentry</a> &middot;
      <a href="https://bump.sh">Bump.sh</a> &middot;
      <a href="https://www.appsignal.com">AppSignal</a> &middot;
      <a href="https://www.bugsnag.com">Bugsnag</a></div></div>
</aside>
<div class="main">
  <div class="topbar"><span class="crumb">{_e(path)}</span>
    <span class="top-actions">risk-surface map &middot; not a verdict</span></div>
  <div class="content" id="main">{body}
    <footer>trace certificate = a source-to-sink path with a structural
    identity. evidence of reachability, not proof of exploitability &mdash; a
    risk-surface map, not a verdict machine.</footer>
  </div>
</div>
</div>
<script>
function copyText(text, el) {{
  navigator.clipboard.writeText(text).then(() => {{
    const old = el.textContent;
    el.textContent = 'copied';
    setTimeout(() => {{ el.textContent = old; }}, 1200);
  }}).catch(() => {{}});
}}
</script>
</body></html>""".encode("utf-8")


# --------------------------------------------------------------------- pages
def index_page(stats: dict[str, Any] | None = None) -> bytes:
    totals = (stats or {}).get("totals") or {}
    snapshot = (
        f"""<div class="panel">
      <div class="panel-head">service snapshot</div>
      <div class="panel-body" style="padding:.4rem .9rem">
        <table><tbody>
          <tr><td>analyses</td><td class="n">{_e(totals.get('jobs', 0))}</td></tr>
          <tr><td>repositories</td><td class="n">{_e(totals.get('repositories', 0))}</td></tr>
          <tr><td>findings</td><td class="n">{_e(totals.get('findings', 0))}</td></tr>
          <tr><td><a href="/stats">open dataset &rarr;</a></td><td></td></tr>
        </tbody></table>
      </div>
    </div>"""
        if totals
        else ""
    )
    body = f"""
<h1>analyse a python repository</h1>
<p class="lead">SYRTH reports every source-to-sink path it finds as a trace
certificate: the path, its origins, the guards it passed. Paste a repository URL
and read the map. No score, no grade, no verdict.</p>

<div class="split" style="margin-top:1.8rem">
  <div>
  <div class="panel">
    <div class="panel-head">new analysis <span class="right">offline scan</span></div>
    <div class="panel-body">
    <form method="post" action="/analyze">
      <label for="repo_url">repository url</label>
      <input id="repo_url" name="repo_url" placeholder="https://github.com/owner/repo" required>
      <label for="ref">branch or tag <span class="faint">(optional)</span></label>
      <input id="ref" name="ref" placeholder="main">
      <label for="token">github/gitlab token <span class="faint">(optional, private repositories)</span></label>
      <input id="token" name="token" type="password" autocomplete="off" placeholder="read-only token">
      <label class="check"><input type="checkbox" name="ack" value="1">
        I understand: a pasted token is used for this clone only, kept in the
        server's memory, never stored, and I am responsible for the repositories
        it can read.</label>
      <label class="check"><input type="checkbox" name="opt_out" value="1">
        do not add this analysis to the public dataset</label>
      <p style="margin-top:1.5rem"><button type="submit">run analysis</button></p>
      <p class="faint" style="font-size:11px;line-height:1.6">public-repository analyses
      are kept in an open dataset &mdash; the full SYRTH result, including the code
      snippets it reports &mdash; for research and model training, unless the box is
      ticked. private-repository analyses are never kept. the served report is
      deleted after 24 hours; its dataset entry stays until the owner deletes it.</p>
    </form>
    </div>
  </div>
  <div class="panel">
    <div class="panel-head">a certificate, in short</div>
    <div class="panel-body">
      <p class="mono" style="font-size:12px;margin:0 0 .2rem">
        <span class="tag sev-critical">critical</span> CWE-94 &middot; run_command() &middot; L26</p>
      <div class="path compact" style="margin-top:.5rem">
        <div class="node k-source"><span class="line">L25</span><span class="kind">source</span><span class="detail">request.POST.get</span></div>
        <div class="node k-propagate"><span class="line">L26</span><span class="kind">propagate</span><span class="detail">arg cmd</span></div>
        <div class="node k-sink"><span class="line">L26</span><span class="kind">sink</span><span class="detail">os.popen(cmd)</span></div>
      </div>
    </div>
  </div>
  </div>
  <aside class="aside">
    {snapshot}
    <div class="panel">
      <div class="panel-head">the contract</div>
      <div class="panel-body">
        <dl class="kv">
          <dt>trace</dt><dd>source-to-sink path with a structural identity</dd>
          <dt>evidence</dt><dd>origins, guards, every step on the path</dd>
          <dt>limits</dt><dd>no precision or recall claim; a clean report is not &ldquo;safe&rdquo;</dd>
          <dt>suppression</dt><dd>none applied &mdash; exactly what SYRTH reported</dd>
        </dl>
      </div>
    </div>
  </aside>
</div>
<div class="steps3">
  <div><span>01</span><b>paste</b><p>a GitHub or GitLab URL, with an optional ref and token.</p></div>
  <div><span>02</span><b>scan</b><p>SYRTH parses the checkout offline. It never runs, imports or installs it.</p></div>
  <div><span>03</span><b>read</b><p>each source-to-sink path with its origins, guards and every step.</p></div>
</div>
"""
    return layout("SYRTH hosted analysis", body, path="~/", active="analyse")


def error_page(title: str, message: str, status: str = "") -> bytes:
    body = f"""
<h1>{_e(title)}</h1>
{f'<p class="faint">{_e(status)}</p>' if status else ''}
<div class="notice error">{_e(message)}</div>
<p><a href="/">&larr; back</a></p>
"""
    return layout(title, body, path="~/error")


def job_page(row: dict[str, Any]) -> bytes:
    status = row["status"]
    repo = _e(row["canonical_url"])
    path = f"~/jobs/{_e(row['id'][:12])}"
    if status in ("queued", "starting"):
        queued = "on" if status == "queued" else "done"
        scanning = "on" if status == "starting" else ""
        body = f"""
<h1>analysing <span class="mono" style="font-size:.75em">{repo}</span></h1>
<div class="panel">
  <div class="panel-head">job {_e(row['id'][:12])} <span class="right">{_e(status)}</span></div>
  <div class="panel-body">
    <p class="timeline">
      <span class="dot {queued}"></span><span class="label">queued</span>
      <span class="dot {scanning}"></span><span class="label">scanning</span>
      <span class="dot"></span><span class="label">report</span>
    </p>
    <p style="margin-top:1rem"><span class="spinner"></span> &nbsp;status: <strong>{_e(status)}</strong></p>
    <p class="sub">This page refreshes itself. A scan usually takes seconds to a
    few minutes; the whole job is bounded.</p>
    <dl class="kv">
      <dt>job</dt><dd>{_e(row['id'])}</dd>
      <dt>ref</dt><dd>{_e(row.get('requested_ref') or 'default branch')}</dd>
      <dt>created</dt><dd>{_e(row.get('created_at'))}</dd>
    </dl>
  </div>
</div>
<script>
async function poll() {{
  try {{
    const response = await fetch('/v1/analyses/{_e(row['id'])}', {{cache: 'no-store'}});
    if (response.ok) {{
      const job = await response.json();
      if (job.status === 'done') {{ location.href = '/jobs/{_e(row['id'])}/report'; return; }}
      if (job.status === 'failed' || job.status === 'cancelled') {{ location.reload(); return; }}
    }}
  }} catch (error) {{}}
  setTimeout(poll, 2000);
}}
setTimeout(poll, 1500);
</script>
"""
        return layout("Analysis running", body, path=path)
    if status == "failed":
        return layout(
            "Analysis failed",
            f"""<h1>analysis failed</h1>
<p class="sub">{repo}</p>
<div class="notice error"><strong>{_e(row.get('error_code'))}</strong>:
{_e(row.get('error_detail'))}</div>
<p><a class="button secondary" href="/">&larr; try another repository</a></p>""",
            path=path,
        )
    return layout(
        "Analysis finished",
        f"""<h1>analysis finished</h1>
<p><a class="button" href="/jobs/{_e(row['id'])}/report">open the report</a></p>""",
        path=path,
    )


_KIND_CLASS = {"source": "k-source", "sink": "k-sink", "sanitize": "k-sanitize"}


def _severity_key(finding: dict[str, Any]) -> int:
    severity = str(finding.get("severity") or "").lower()
    return SEVERITIES.index(severity) if severity in SEVERITIES else len(SEVERITIES)


def _path(steps: list[dict[str, Any]]) -> str:
    """The evidence path, drawn like a source excerpt: one node per step."""
    if not steps:
        return '<p class="faint" style="font-size:12px">no steps recorded</p>'
    rows = "".join(
        f'<div class="node {_KIND_CLASS.get(str(step.get("edge")), "k-propagate")}">'
        f'<span class="line">L{_e(step.get("line"))}</span>'
        f'<span class="kind">{_e(step.get("edge"))}</span>'
        f'<span class="edge">{_e(step.get("kind"))}</span>'
        f'<span class="detail">{_e(step.get("detail"))}</span></div>'
        for step in steps
    )
    return f'<div class="path" aria-label="evidence path">{rows}</div>'


def _finding_list_row(
    index: int, finding: dict[str, Any], href: str, active: bool
) -> str:
    severity = str(finding.get("severity") or "unknown").lower()
    return f"""<a class="find-row{' active' if active else ''}" data-sev="{_e(severity)}" href="{_e(href)}">
  <span class="idx">{index:03d}</span>
  <span class="tag sev-{_e(severity)}">{_e(severity)}</span>
  <span class="mono">{_e(finding.get('cwe'))}</span>
  <span class="where">{_e(finding.get('function'))}() &middot; {_e(finding.get('file'))}</span>
  <span class="lik">{_e(finding.get('confidence'))}</span>
</a>"""


def _detail_pane(index: int, finding: dict[str, Any] | None, ask_href: str = "") -> str:
    if finding is None:
        return '<div class="panel"><div class="panel-body empty">No finding selected.</div></div>'
    severity = str(finding.get("severity") or "unknown").lower()
    extras = []
    if finding.get("origins"):
        extras.append(
            f'<p><span class="faint">origins</span> <code>{_e(", ".join(finding["origins"]))}</code></p>'
        )
    if finding.get("kills"):
        extras.append(
            f'<p><span class="faint">sanitisers</span> <code>{_e(", ".join(finding["kills"]))}</code></p>'
        )
    if finding.get("reasons"):
        extras.append(
            "<ul>" + "".join(f"<li>{_e(reason)}</li>" for reason in finding["reasons"]) + "</ul>"
        )
    trace_id = finding.get("trace_id") or ""
    return f"""<div class="panel">
  <div class="panel-head">finding {index:03d}
    <span class="right"><span class="tag sev-{_e(severity)}">{_e(severity)}</span>
    &nbsp;{_e(finding.get('cwe'))}</span></div>
  <div class="panel-body">
    <h3 class="mono" style="margin-top:0">{_e(finding.get('function'))}() &middot;
      L{_e(finding.get('lineno'))}</h3>
    <p class="mono faint" style="font-size:11px;margin-top:0">{_e(finding.get('file'))}</p>
    <p><span class="faint">sink</span> <code>{_e(finding.get('sink_call'))}</code> &rarr;
      <code>{_e(finding.get('sink'))}</code> <span class="faint">via</span>
      <code>{_e(finding.get('sink_arg'))}</code></p>
    <p><span class="faint">detector</span> {_e(finding.get('detector'))}
      &nbsp; <span class="faint">likelihood</span> {_e(finding.get('confidence'))}</p>
    <p class="faint" style="font-size:11px">trace <span class="mono">{_e(trace_id)}</span>
      <button type="button" class="copy"
        onclick="copyText('{_e(trace_id)}', this)">copy</button></p>
    {''.join(extras)}
    <h3>evidence path</h3>
    {_path(finding.get('steps') or [])}
    {f'<p style="margin-top:1rem"><a href="{_e(ask_href)}">ask the assistant about this finding &rarr;</a></p>' if ask_href else ''}
  </div>
</div>"""


def report_page(
    row: dict[str, Any],
    payload: dict[str, Any],
    page: int,
    filters: dict[str, str],
    feedback_saved: bool = False,
    chat: dict[str, Any] | None = None,
) -> bytes:
    summary = payload.get("summary") or {}
    window: list[dict[str, Any]] = [
        finding for stored in payload.get("pages") or [] for finding in stored
    ]
    if filters.get("severity"):
        window = [f for f in window if str(f.get("severity")).lower() == filters["severity"]]
    if filters.get("cwe"):
        window = [f for f in window if f.get("cwe") == filters["cwe"]]
    if filters.get("detector"):
        window = [f for f in window if f.get("detector") == filters["detector"]]
    if filters.get("q"):
        needle = filters["q"].lower()
        window = [
            f for f in window
            if needle in str(f.get("file", "")).lower()
            or needle in str(f.get("function", "")).lower()
        ]
    if filters.get("confirmed"):
        window = [f for f in window if f.get("detector") != "pattern"]
    sort = filters.get("sort") or ""
    if sort == "severity":
        window.sort(key=lambda f: _severity_key(f))
    elif sort == "confidence":
        window.sort(key=lambda f: -float(f.get("confidence") or 0))
    elif sort == "location":
        window.sort(key=lambda f: (str(f.get("file")), int(f.get("lineno") or 0)))

    page_size = payload.get("page_size") or 100
    pages = max(1, (len(window) + page_size - 1) // page_size)
    page = min(max(1, page), pages)
    start = (page - 1) * page_size
    shown = window[start: start + page_size]
    try:
        selected = int(filters.get("selected") or 1)
    except ValueError:
        selected = 1
    selected = min(max(1, selected), max(1, len(window)))
    current = window[selected - 1] if window else None

    query = {k: v for k, v in filters.items() if v and k != "selected"}

    ask_href = "/jobs/{}/report?{}".format(
        row["id"],
        urlencode({**query, "page": str(page), "selected": str(selected), "ask": "1"}),
    )
    question_value = (chat or {}).get("question") or ""
    if not question_value and filters.get("ask") and current is not None:
        question_value = (
            f"Explain finding {selected}: {current.get('cwe')} in {current.get('function')}() "
            f"at {current.get('file')}:{current.get('lineno')} (sink {current.get('sink_call')}). "
            "What should I check, and how would I fix it?"
        )

    def link(target: int, selected_index: int = 1) -> str:
        params = {**query, "page": str(target)}
        if selected_index > 1:
            params["selected"] = str(selected_index)
        return "/jobs/{}/report?{}".format(row["id"], urlencode(params))

    def row_link(index: int) -> str:
        params = {**query, "page": str(page), "selected": str(index)}
        return "/jobs/{}/report?{}".format(row["id"], urlencode(params))

    pager = '<div class="pager">'
    if page > 1:
        pager += f'<a href="{_e(link(page - 1))}">&larr; prev</a>'
    pager += f"<span class='sub'>page {page}/{pages} &middot; {len(window)} stored findings</span>"
    if page < pages:
        pager += f'<a href="{_e(link(page + 1))}">next &rarr;</a>'
    pager += "</div>"

    severity_options = "".join(
        f'<option value="{_e(s)}" {"selected" if filters.get("severity") == s else ""}>{_e(s)}</option>'
        for s in SEVERITIES
    )
    detector_options = "".join(
        f'<option value="{_e(d)}" {"selected" if filters.get("detector") == d else ""}>{_e(d)}</option>'
        for d in ("taint", "pattern")
    )
    sort_options = "".join(
        f'<option value="{_e(value)}" {"selected" if filters.get("sort") == value else ""}>{_e(label)}</option>'
        for value, label in (("", "ranked"), ("severity", "severity"), ("confidence", "likelihood"),
                             ("location", "location"))
    )
    cwes = sorted({str(f.get("cwe")) for stored in payload.get("pages") or [] for f in stored})
    cwe_options = "".join(
        f'<option value="{_e(c)}" {"selected" if filters.get("cwe") == c else ""}>{_e(c)}</option>'
        for c in cwes
    )
    errors = payload.get("errors") or []
    window_size = page_size * (payload.get("pages_stored") or 0)
    truncation = (
        f'<div class="notice warn">Only the first {window_size} findings are browsable '
        "here; the full report is in the downloads.</div>"
        if payload.get("truncated") else ""
    )
    empty = (
        '<div class="notice">No sink contacts were reported. That is not a statement '
        "that the code is safe.</div>"
        if not payload.get("total_findings") else ""
    )
    coverage = payload.get("coverage") or {}
    suppression = (payload.get("suppression") or {}).get("note", "")
    by_cwe = summary.get("by_cwe") or {}
    by_severity = summary.get("by_severity") or {}
    counters = (
        ("findings", payload.get("total_findings")),
        ("files", summary.get("files_scanned", 0)),
        ("functions", summary.get("functions_scanned", 0)),
        ("traces", summary.get("traces", 0)),
        ("parse errors", coverage.get("parse_errors", 0)),
        ("read errors", coverage.get("errors", 0)),
    )
    strip = "".join(
        f'<div class="item"><b>{_e(value)}</b><span>{_e(label)}</span></div>'
        for label, value in counters
    )
    file_counts: dict[str, int] = {}
    for stored in payload.get("pages") or []:
        for finding in stored:
            name = str(finding.get("file") or "")
            file_counts[name] = file_counts.get(name, 0) + 1
    top_files = sorted(file_counts.items(), key=lambda item: (-item[1], item[0]))[:6]
    file_rows = "".join(
        f"<tr><td class='mono' style='word-break:break-all' title=\"{_e(name)}\">"
        f"{_e(name.rsplit('/', 1)[-1])}</td><td class='n'>{_e(count)}</td></tr>"
        for name, count in top_files
    )
    severity_strip = " ".join(
        f'<span class="tag sev-{name}">{name} {_e(by_severity.get(name, 0))}</span>'
        for name in SEVERITIES if by_severity.get(name)
    )
    severity_total = sum(int(by_severity.get(name, 0) or 0) for name in SEVERITIES)
    riskline = "".join(
        f'<i class="sev-{name}" style="width:'
        f'{100 * int(by_severity.get(name, 0) or 0) / severity_total:.2f}%" '
        f'title="{name} {by_severity.get(name, 0)}"></i>'
        for name in SEVERITIES
        if by_severity.get(name) and severity_total
    )
    cwe_rows = "".join(
        f"<tr><td class='mono'>{_e(cwe)}</td><td class='n'>{_e(count)}</td></tr>"
        for cwe, count in sorted(by_cwe.items(), key=lambda item: (-item[1], item[0]))
    )
    provider_options = "".join(
        f'<option value="{_e(name)}"'
        f'{" selected" if (chat or {}).get("provider") == name else ""}>{_e(name)}</option>'
        for name in ("openai", "anthropic", "groq", "mistral", "openrouter", "custom")
    )
    chat_block = ""
    if chat:
        if chat.get("answer"):
            chat_block = f'<div class="answer">{_e(chat["answer"])}</div>'
        elif chat.get("error"):
            chat_block = f'<div class="notice error">{_e(chat["error"])}</div>'

    body = f"""
<p class="faint" style="font-size:11px"><a href="/">&larr; analyse another repository</a></p>
<section class="casefile">
  <h1 class="mono" style="font-size:clamp(1rem,2.2vw,1.35rem);word-break:break-all">{_e(row['canonical_url'])}</h1>
  <p class="toolbar" style="margin:.4rem 0 0">
    <span class="chip">ref {_e(row.get('requested_ref') or 'default')}</span>
    <span class="chip">commit {_e((row.get('commit') or 'unknown')[:12])}</span>
    <span class="chip">job {_e(row['id'][:12])}</span>
    {f'<span class="chip">license {_e(row.get("license"))}</span>' if row.get('license') else ''}
    {f'<span class="chip">syrth {_e(payload.get("syrth_version"))}</span>' if payload.get('syrth_version') else ''}
    <span class="chip">model {_e(payload.get('model') or 'rule')}</span>
    <span class="chip">cross-fn {_e(payload.get('cross_function_count', 0))}</span>
    <span class="chip">{'collected' if row.get('collected') else 'not collected'}</span>
  </p>
  <div class="strip">{strip}</div>
  <div class="riskline" aria-label="severity distribution">{riskline}</div>
  <p style="margin:.3rem 0 0">{severity_strip}</p>
</section>

<div class="notice">{_e(suppression)}</div>
{truncation}{empty}
{f'<div class="notice error"><strong>{len(errors)} error(s)</strong> while reading the repository.<pre>{_e(errors[:10])}</pre></div>' if errors else ''}

<form method="get" action="/jobs/{_e(row['id'])}/report" class="filters">
    <div style="flex:1 1 7rem"><label for="severity">severity</label>
      <select id="severity" name="severity"><option value="">all</option>{severity_options}</select></div>
    <div style="flex:1 1 7rem"><label for="cwe">cwe</label>
      <select id="cwe" name="cwe"><option value="">all</option>{cwe_options}</select></div>
    <div style="flex:1 1 7rem"><label for="detector">detector</label>
      <select id="detector" name="detector"><option value="">all</option>{detector_options}</select></div>
    <div style="flex:1 1 7rem"><label for="sort">sort</label>
      <select id="sort" name="sort">{sort_options}</select></div>
    <div style="flex:2 1 10rem"><label for="q">file or function</label>
      <input id="q" name="q" value="{_e(filters.get('q', ''))}"></div>
    <div style="padding-bottom:.35rem"><label class="check" style="margin:0"><input
      type="checkbox" name="confirmed" value="1" {"checked" if filters.get("confirmed") else ""}>
      confirmed only</label></div>
    <div><button type="submit">filter</button>
      <a class="button secondary" href="/jobs/{_e(row['id'])}/report" style="margin-left:.4rem">clear</a></div>
</form>

<div class="workbench">
  <section>
    {pager}
    <div class="panel find-list">
      {''.join(_finding_list_row(start + n + 1, f, row_link(start + n + 1),
                                 start + n + 1 == selected) for n, f in enumerate(shown))
       or '<div class="empty">nothing matches this filter in the stored window.</div>'}
    </div>
    {pager}
  </section>
  <aside class="detail-pane">
    {_detail_pane(selected, current, ask_href)}
    <div class="panel">
      <div class="panel-head">where findings concentrate</div>
      <div class="panel-body" style="padding:.4rem .9rem">
        {f'<table><tbody>{file_rows}</tbody></table>' if file_rows else '<p class="sub">none</p>'}
      </div>
    </div>
    <div class="panel">
      <div class="panel-head">downloads</div>
      <div class="panel-body" style="padding:.8rem .9rem">
        <p><a class="button secondary" href="/v1/analyses/{_e(row['id'])}/artifacts/json">json</a>
        <a class="button secondary" href="/v1/analyses/{_e(row['id'])}/artifacts/sarif">sarif 2.1.0</a></p>
        <p class="faint" style="font-size:11px">deleted at <code>{_e(row['expires_at'])}</code>
        (24 hours), or now, by you.</p>
        <form method="post" action="/jobs/{_e(row['id'])}/delete">
          <button class="danger" type="submit">delete now</button>
        </form>
      </div>
    </div>
  </aside>
</div>

<div class="split" style="margin-top:2rem">
  <div>
    <h2>feedback</h2>
    {f'<div class="notice ok">thanks, your feedback was recorded.</div>' if feedback_saved else ''}
    <form method="post" action="/jobs/{_e(row['id'])}/feedback" class="panel">
      <div class="panel-body">
        <p class="faint" style="font-size:11px;letter-spacing:.12em;text-transform:uppercase;margin:0 0 .6rem">was this report useful?</p>
        <p class="toolbar">
          <label class="check" style="margin:0"><input type="radio" name="vote" value="up"> useful</label>
          <label class="check" style="margin:0"><input type="radio" name="vote" value="down"> not useful</label>
        </p>
        <label for="comment">comment <span class="faint">(optional, stored with the dataset)</span></label>
        <textarea id="comment" name="comment" maxlength="2000"
          placeholder="what did you expect, what was wrong, what would help?"></textarea>
        <p style="margin-top:1rem"><button type="submit">send feedback</button></p>
      </div>
    </form>
  </div>
  <aside class="aside">
    <div class="panel">
      <div class="panel-head">by cwe</div>
      <div class="panel-body" style="padding:0 .9rem">
        {f'<table><tbody>{cwe_rows}</tbody></table>' if cwe_rows else '<p class="sub">none</p>'}
      </div>
    </div>
  </aside>
</div>

<h2>ask about this report</h2>
<p class="faint" style="font-size:12px">Optional. Bring your own provider and key:
they are used for this request only and never stored. The report digest and
your question are sent to the provider you choose.</p>
{chat_block}
<form method="post" action="/jobs/{_e(row['id'])}/chat" class="panel">
  <div class="panel-body">
    <div class="toolbar" style="gap:1rem;align-items:end">
      <div style="flex:1 1 8rem"><label for="provider">provider</label>
        <select id="provider" name="provider">{provider_options}</select></div>
      <div style="flex:1 1 10rem"><label for="model">model <span class="faint">(optional)</span></label>
        <input id="model" name="model" value="{_e((chat or {}).get('model', ''))}"></div>
      <div style="flex:1 1 10rem"><label for="api_key">api key</label>
        <input id="api_key" name="api_key" type="password" autocomplete="off"></div>
    </div>
    <label for="base_url">custom base url <span class="faint">(only for the custom provider)</span></label>
    <input id="base_url" name="base_url" placeholder="https://provider.example/v1/chat/completions">
    <label for="question">question</label>
    <textarea id="question" name="question" maxlength="2000"
      placeholder="Which finding should I fix first, and why?">{_e(question_value)}</textarea>
    <p style="margin-top:1rem"><button type="submit">ask</button></p>
  </div>
</form>
"""
    return layout("SYRTH report", body, path=f"~/jobs/{_e(row['id'][:12])}/report", active="analyse")


def stats_page(stats: dict[str, Any]) -> bytes:
    totals = stats.get("totals") or {}
    feedback = totals.get("feedback") or {}
    days = stats.get("jobs_per_day") or []
    peak = max((d["jobs"] for d in days), default=0) or 1
    chart = "".join(
        f'<div class="col" title="{_e(d["day"])}"><em>{_e(d["jobs"])}</em>'
        f'<i style="height:{max(3, round(60 * d["jobs"] / peak))}px"></i>'
        f'<span>{_e(str(d["day"])[5:])}</span></div>'
        for d in days
    )
    cwe_rows = "".join(
        f"<tr><td>{_e(cwe)}</td><td class='n'>{_e(count)}</td></tr>"
        for cwe, count in list((stats.get("by_cwe") or {}).items())[:12]
    )
    repo_rows = "".join(
        f"<tr><td style='word-break:break-all'>{_e(r['repo'])}</td>"
        f"<td class='n'>{_e(r['jobs'])}</td><td class='n'>{_e(r['findings'])}</td></tr>"
        for r in stats.get("top_repositories") or []
    )
    severity = stats.get("by_severity") or {}
    severity_rows = "".join(
        f"<tr><td><span class='tag sev-{name}'>{name}</span></td><td class='n'>{_e(severity.get(name, 0))}</td></tr>"
        for name in SEVERITIES if severity.get(name)
    )
    license_rows = "".join(
        f"<tr><td class='mono'>{_e(name)}</td><td class='n'>{_e(count)}</td></tr>"
        for name, count in (stats.get("by_license") or {}).items()
    )
    recent_rows = "".join(
        f"<tr><td class='mono' style='word-break:break-all'>{_e(r['canonical_url'])}</td>"
        f"<td>{_e(r['license'] or '-')}</td><td class='n'>{_e(r['findings_count'])}</td>"
        f"<td><a href='/v1/dataset/results/{_e(r['id'])}.json'>result</a> "
        f"<a href='/v1/dataset/inputs/{_e(r['id'])}.tar.gz'>input</a></td></tr>"
        for r in stats.get("recent") or []
    )
    kpis = (
        ("analyses", totals.get("jobs", 0)),
        ("repositories", totals.get("repositories", 0)),
        ("findings", totals.get("findings", 0)),
        ("feedback entries", feedback.get("entries", 0)),
        ("useful / not useful", f"{feedback.get('up') or 0} / {feedback.get('down') or 0}"),
    )
    kpi_rows = "".join(
        f"<tr><td>{_e(label)}</td><td class='n'>{_e(value)}</td></tr>" for label, value in kpis
    )
    body = f"""
<h1>what the service has analysed</h1>
<p class="lead">Aggregates from every collected public-repository analysis.
Private-repository analyses and opted-out submissions are not here. No token and
no address is stored; a collected result includes the code snippets SYRTH
reported, kept for research and model training.</p>

<div class="split" style="margin-top:1.8rem">
  <div>
    <div class="panel">
      <div class="panel-head">analyses per day</div>
      <div class="panel-body">
        {f'<div class="chart">{chart}</div>' if chart else '<p class="sub">nothing yet.</p>'}
      </div>
    </div>
    <div class="panel">
      <div class="panel-head">findings by cwe</div>
      <div class="panel-body" style="padding:.4rem .9rem">
        {f'<table><tbody>{cwe_rows}</tbody></table>' if cwe_rows else '<p class="sub">nothing yet.</p>'}
      </div>
    </div>
    <div class="panel">
      <div class="panel-head">most analysed repositories</div>
      <div class="panel-body" style="padding:.4rem .9rem">
        {f'<table><thead><tr><th>repository</th><th class=n>analyses</th><th class=n>findings</th></tr></thead><tbody>{repo_rows}</tbody></table>' if repo_rows else '<p class="sub">nothing yet.</p>'}
      </div>
    </div>
    <div class="panel">
      <div class="panel-head">recent analyses</div>
      <div class="panel-body" style="padding:.4rem .9rem">
        {f'<table><thead><tr><th>repository</th><th>license</th><th class=n>findings</th><th>files</th></tr></thead><tbody>{recent_rows}</tbody></table>' if recent_rows else '<p class="sub">nothing yet.</p>'}
      </div>
    </div>
  </div>
  <aside class="aside">
    <div class="panel">
      <div class="panel-head">totals</div>
      <div class="panel-body" style="padding:.4rem .9rem">
        <table><tbody>{kpi_rows}</tbody></table>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head">by severity</div>
      <div class="panel-body" style="padding:.4rem .9rem">
        <table><tbody>{severity_rows or '<tr><td class="sub">nothing yet.</td></tr>'}</tbody></table>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head">by license</div>
      <div class="panel-body" style="padding:.4rem .9rem">
        <table><tbody>{license_rows or '<tr><td class="sub">nothing yet.</td></tr>'}</tbody></table>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head">export</div>
      <div class="panel-body" style="padding:.8rem .9rem">
        <p><a class="button secondary" href="/v1/dataset.jsonl">dataset (jsonl)</a></p>
        <p><a class="button secondary" href="/v1/stats">aggregates (json)</a></p>
      </div>
    </div>
  </aside>
</div>
"""
    return layout("Dataset", body, path="~/dataset", active="dataset")
