"""Shared page kit for the Project_Artifacts pages: CSS, SVG helpers and page shell. Everything is inline; the
pages must open on a computer with no internet."""

from __future__ import annotations

import html

CSS = r"""
:root {
  --bg: #f3f6fb; --card: #ffffff; --ink: #1c2838; --soft: #4a586d; --muted: #6b788c; --line: #d5deea; --tint: #eef2f8;
  --portal: #1d4e89; --portal-bg: #e6eef9; --api: #0f6e6e; --api-bg: #e2f3f1; --db: #5b3d91; --db-bg: #efe9fa;
  --ora: #a0441b; --ora-bg: #fbece3; --ai: #8a5a00; --ai-bg: #fdf3dc; --ok: #1f7a52; --ok-bg: #e5f5ec;
  --bad: #9b2333; --bad-bg: #fbe7ea; --code-bg: #0f1722; --code-ink: #d9e3f0;
  --shadow: 0 8px 24px rgba(28, 40, 56, .07);
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #0d121a; --card: #151c27; --ink: #e4ebf5; --soft: #b5c1d3; --muted: #8e9bb0; --line: #2a3546; --tint: #1b2432;
    --portal: #8fb6ec; --portal-bg: #17263b; --api: #6fd1c6; --api-bg: #12302e; --db: #c3a9f0; --db-bg: #261d3a;
    --ora: #f2a17a; --ora-bg: #3a2218; --ai: #f0c060; --ai-bg: #352a12; --ok: #74d6a4; --ok-bg: #143224;
    --bad: #f39aa6; --bad-bg: #3a1a20; --code-bg: #0a0f16; --code-ink: #d9e3f0; --shadow: none; color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #0d121a; --card: #151c27; --ink: #e4ebf5; --soft: #b5c1d3; --muted: #8e9bb0; --line: #2a3546; --tint: #1b2432;
  --portal: #8fb6ec; --portal-bg: #17263b; --api: #6fd1c6; --api-bg: #12302e; --db: #c3a9f0; --db-bg: #261d3a;
  --ora: #f2a17a; --ora-bg: #3a2218; --ai: #f0c060; --ai-bg: #352a12; --ok: #74d6a4; --ok-bg: #143224;
  --bad: #f39aa6; --bad-bg: #3a1a20; --code-bg: #0a0f16; --code-ink: #d9e3f0; --shadow: none; color-scheme: dark;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0; background: var(--bg); color: var(--ink);
  font: 15px/1.6 "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif;
}
.wrap { max-width: 1120px; margin: 0 auto; padding: 28px max(16px, env(safe-area-inset-right, 0px)) 64px max(16px, env(safe-area-inset-left, 0px)); }
header.hero { padding: 26px 0 18px; border-bottom: 1px solid var(--line); margin-bottom: 22px; }
.eyebrow { color: var(--muted); font-size: 12px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
h1 { margin: 6px 0 8px; font-size: clamp(26px, 4vw, 36px); line-height: 1.2; letter-spacing: -.01em; text-wrap: balance; }
h2 { margin: 0 0 10px; font-size: 23px; line-height: 1.3; text-wrap: balance; }
h3 { margin: 22px 0 8px; font-size: 17px; }
p { margin: 0 0 12px; max-width: 78ch; }
.lead { color: var(--soft); font-size: 17px; max-width: 80ch; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
.chip { padding: 3px 10px; border: 1px solid var(--line); border-radius: 999px; background: var(--card); color: var(--soft); font-size: 12.5px; }
nav.toc { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 14px 18px; margin: 0 0 26px; box-shadow: var(--shadow); }
nav.toc ol { columns: 2 260px; margin: 6px 0 0; padding-left: 20px; }
nav.toc a { color: var(--portal); text-decoration: none; }
nav.toc a:hover { text-decoration: underline; }
section.block { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 22px 24px; margin: 0 0 22px; box-shadow: var(--shadow); }
section.block > h2 .num { display: inline-grid; place-items: center; width: 30px; height: 30px; margin-right: 10px; border-radius: 9px; background: var(--portal); color: var(--card); font-size: 15px; vertical-align: 2px; }
figure { margin: 14px 0 16px; }
figure .canvas { overflow-x: auto; background: var(--tint); border: 1px solid var(--line); border-radius: 12px; padding: 12px; }
figure svg { display: block; width: 100%; min-width: 720px; height: auto; color: var(--ink); }
figcaption { margin-top: 8px; color: var(--muted); font-size: 13px; }
table { width: 100%; border-collapse: collapse; margin: 10px 0 14px; font-size: 14px; }
.tablewrap { overflow-x: auto; }
th, td { padding: 8px 10px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
th { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .05em; background: var(--tint); }
code { font-family: Consolas, "Cascadia Mono", "Courier New", monospace; font-size: .92em; background: var(--tint); padding: 1px 5px; border-radius: 4px; }
pre { position: relative; background: var(--code-bg); color: var(--code-ink); border-radius: 10px; padding: 14px 16px; overflow-x: auto; font: 13px/1.5 Consolas, "Cascadia Mono", "Courier New", monospace; }
pre code { background: none; padding: 0; color: inherit; }
pre .copy { position: absolute; top: 8px; right: 8px; padding: 3px 9px; border: 1px solid #3b4a5f; border-radius: 6px; background: #1c2735; color: #d9e3f0; font: 12px "Segoe UI", sans-serif; cursor: pointer; }
.callout { border-left: 4px solid var(--portal); background: var(--portal-bg); border-radius: 0; padding: 10px 14px; margin: 12px 0; }
.callout.ok { border-color: var(--ok); background: var(--ok-bg); }
.callout.warn { border-color: var(--ai); background: var(--ai-bg); }
.callout.bad { border-color: var(--bad); background: var(--bad-bg); }
.callout p:last-child { margin-bottom: 0; }
.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; }
.card { border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; background: var(--card); min-width: 0; }
.card h3 { margin-top: 0; }
.steps { counter-reset: step; list-style: none; padding: 0; margin: 0; }
.steps > li { counter-increment: step; position: relative; padding: 14px 16px 14px 62px; margin: 0 0 12px; border: 1px solid var(--line); border-radius: 12px; background: var(--card); min-width: 0; }
.steps > li::before { content: counter(step); position: absolute; left: 16px; top: 14px; width: 32px; height: 32px; display: grid; place-items: center; border-radius: 50%; background: var(--api); color: var(--card); font-weight: 700; }
.steps > li h3 { margin: 4px 0 6px; }
.kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 12px 0; }
.kpi div { border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; background: var(--tint); }
.kpi b { display: block; font-size: 22px; }
.kpi span { color: var(--muted); font-size: 13px; }
.tree { font: 13px/1.6 Consolas, "Cascadia Mono", monospace; background: var(--tint); border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; white-space: pre; overflow-x: auto; }
footer { color: var(--muted); font-size: 13px; margin-top: 30px; }
/* SVG classes: colours come from the page tokens, so diagrams follow light and dark. */
svg .t { fill: var(--ink); font: 600 13px "Segoe UI", system-ui, sans-serif; }
svg .ts { fill: var(--soft); font: 12px "Segoe UI", system-ui, sans-serif; }
svg .tm { fill: var(--muted); font: 11px "Segoe UI", system-ui, sans-serif; }
svg .tw { fill: var(--card); font: 700 12px "Segoe UI", system-ui, sans-serif; }
svg .tc { fill: var(--ink); font: 12px Consolas, "Cascadia Mono", monospace; }
svg .lane { fill: none; stroke: var(--line); stroke-dasharray: 5 5; }
svg .lanefill { fill: var(--card); stroke: var(--line); }
svg .edge { stroke: var(--soft); stroke-width: 1.6; fill: none; }
svg .edge.dash { stroke-dasharray: 6 5; }
svg .edge.ok { stroke: var(--ok); } svg .edge.bad { stroke: var(--bad); } svg .edge.ai { stroke: var(--ai); }
svg .ah { fill: var(--soft); }
svg .portal { fill: var(--portal-bg); stroke: var(--portal); } svg .api { fill: var(--api-bg); stroke: var(--api); }
svg .db { fill: var(--db-bg); stroke: var(--db); } svg .ora { fill: var(--ora-bg); stroke: var(--ora); }
svg .ai { fill: var(--ai-bg); stroke: var(--ai); } svg .ok { fill: var(--ok-bg); stroke: var(--ok); }
svg .bad { fill: var(--bad-bg); stroke: var(--bad); } svg .neutral { fill: var(--card); stroke: var(--line); }
svg .solid-portal { fill: var(--portal); } svg .solid-api { fill: var(--api); } svg .solid-db { fill: var(--db); }
svg .solid-ora { fill: var(--ora); } svg .solid-ai { fill: var(--ai); } svg .solid-ok { fill: var(--ok); }
svg .bar-before { fill: var(--bad); } svg .bar-after { fill: var(--ok); }
@media (max-width: 640px) { section.block { padding: 16px; } .steps > li { padding-left: 54px; } }
"""

JS = r"""
document.querySelectorAll('pre').forEach(function (block) {
  var button = document.createElement('button');
  button.className = 'copy'; button.type = 'button'; button.textContent = 'Copy';
  button.addEventListener('click', function () {
    var text = block.querySelector('code') ? block.querySelector('code').innerText : block.innerText;
    var done = function () { button.textContent = 'Copied'; setTimeout(function () { button.textContent = 'Copy'; }, 1400); };
    if (navigator.clipboard) { navigator.clipboard.writeText(text).then(done, function () {}); }
  });
  block.appendChild(button);
});
"""


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def page(title: str, eyebrow: str, heading: str, lead: str, chips: list[str], toc: list[tuple[str, str]], body: str) -> str:
    chip_html = "".join(f'<span class="chip">{esc(c)}</span>' for c in chips)
    toc_html = "".join(f'<li><a href="#{anchor}">{esc(label)}</a></li>' for anchor, label in toc)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(title)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header class="hero">
  <div class="eyebrow">{esc(eyebrow)}</div>
  <h1>{esc(heading)}</h1>
  <p class="lead">{lead}</p>
  <div class="chips">{chip_html}</div>
</header>
<nav class="toc" aria-label="Contents"><strong>Contents</strong><ol>{toc_html}</ol></nav>
{body}
<footer>Oracle Sentinel AI · Project_Artifacts · written 2026-12-03 from the code and the phase documents (Phases 0–35).
Opens offline: no fonts, scripts or images are loaded from the internet.</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""


def section(anchor: str, number: int, title: str, inner: str) -> str:
    return f'<section class="block" id="{anchor}"><h2><span class="num">{number}</span>{esc(title)}</h2>{inner}</section>\n'


def figure(svg: str, caption: str, label: str) -> str:
    return (f'<figure><div class="canvas">{svg}</div><figcaption>{caption}</figcaption></figure>'
            .replace("<svg ", f'<svg role="img" aria-label="{html.escape(label)}" ', 1))


def code(text: str) -> str:
    return f"<pre><code>{esc(text.strip())}</code></pre>"


def table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="tablewrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


# ---- SVG helpers ----------------------------------------------------------------------------------------------

DEFS = """<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
<path d="M0,0 L10,5 L0,10 z" class="ah"/></marker></defs>"""


def svg(width: int, height: int, inner: str) -> str:
    return f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">{DEFS}{inner}</svg>'


def box(x: float, y: float, w: float, h: float, title: str, sub: str = "", cls: str = "neutral", r: int = 10,
        sub2: str = "") -> str:
    lines = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" class="{cls}" stroke-width="1.5"/>']
    cy = y + h / 2 - (8 if sub else 0) - (7 if sub2 else 0) + 4
    lines.append(f'<text x="{x + w / 2}" y="{cy}" text-anchor="middle" class="t">{esc(title)}</text>')
    if sub:
        lines.append(f'<text x="{x + w / 2}" y="{cy + 17}" text-anchor="middle" class="ts">{esc(sub)}</text>')
    if sub2:
        lines.append(f'<text x="{x + w / 2}" y="{cy + 32}" text-anchor="middle" class="ts">{esc(sub2)}</text>')
    return "".join(lines)


def arrow(x1: float, y1: float, x2: float, y2: float, label: str = "", cls: str = "", dx: float = 0, dy: float = -6,
          both: bool = False) -> str:
    start = ' marker-start="url(#ah)"' if both else ""
    out = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" class="edge {cls}" marker-end="url(#ah)"{start}/>'
    if label:
        mx, my = (x1 + x2) / 2 + dx, (y1 + y2) / 2 + dy
        out += f'<text x="{mx}" y="{my}" text-anchor="middle" class="tm">{esc(label)}</text>'
    return out


def path(d: str, label: str = "", lx: float = 0, ly: float = 0, cls: str = "") -> str:
    out = f'<path d="{d}" class="edge {cls}" marker-end="url(#ah)"/>'
    if label:
        out += f'<text x="{lx}" y="{ly}" text-anchor="middle" class="tm">{esc(label)}</text>'
    return out


def text(x: float, y: float, value: str, cls: str = "ts", anchor: str = "middle") -> str:
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" class="{cls}">{esc(value)}</text>'


def lane(x: float, y: float, w: float, h: float, title: str) -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" class="lane"/>'
            f'<text x="{x + 14}" y="{y + 20}" class="tm" style="font-weight:700;letter-spacing:.06em">{esc(title.upper())}</text>')


def pill(x: float, y: float, w: float, value: str, cls: str = "solid-api") -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="22" rx="11" class="{cls}"/>'
            f'<text x="{x + w / 2}" y="{y + 15}" text-anchor="middle" class="tw">{esc(value)}</text>')
