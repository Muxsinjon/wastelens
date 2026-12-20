"""The "ideal case" story page and the bin receipt, as plain HTML strings.

Rendered by dashboard.py with st.html(..., unsafe_allow_javascript=True). Stock videos are
hot-linked from Pexels (free to use); global figures are from the UNEP Food Waste Index
Report 2024. Everything about a kitchen on this page is synthetic DEMO data.
"""
from __future__ import annotations

import html
from dataclasses import dataclass

ICONS = {
    "pasta": "🍝", "sushi": "🍣", "pizza": "🍕", "burger": "🍔", "curry": "🍛", "soup": "🍲",
    "salad": "🥗", "rice": "🍚", "bread": "🍞", "plov": "🥘", "plate waste (mixed)": "🍽️",
    "prep scraps": "🥕", "unsure": "❔",
}

PEXELS = "https://videos.pexels.com/video-files"
VIDEOS = {
    "hero": f"{PEXELS}/8626681/8626681-hd_1280_720_25fps.mp4",      # a smoky hot pan
    "cook": f"{PEXELS}/8626269/8626269-sd_960_540_25fps.mp4",       # chef cooking
    "throw": f"{PEXELS}/8466808/8466808-sd_960_506_25fps.mp4",      # a bitten celery stick thrown away
    "plate": f"{PEXELS}/6529476/6529476-hd_1280_720_30fps.mp4",     # a plate of food
}

INK, BASIL, TOMATO, YOLK, PAPER, STEEL = "#1B2420", "#2C6A48", "#E2502F", "#F3C33C", "#FFFDF7", "#EEF1EE"


def icon(dish: str) -> str:
    return ICONS.get(str(dish).strip().lower(), "🍴")


def esc(text) -> str:
    return html.escape(str(text))


@dataclass
class ReceiptLine:
    dish: str
    kg: str
    cost: str
    estimated: bool = False


@dataclass
class Receipt:
    title: str
    date: str
    throws: int
    lines: list[ReceiptLine]
    total_kg: str
    total_cost: str
    footer: str


RECEIPT_CSS = f"""
.wl-receipt {{position: relative; width: min(100%, 360px); margin: 0 auto; font-family: 'Courier Prime', 'Courier New', monospace;
  color: {INK}; font-size: 14px; line-height: 1.5;}}
.wl-receipt .slot {{height: 14px; border-radius: 8px; background: #0E1411; box-shadow: inset 0 3px 4px rgba(0,0,0,.6);
  margin: 0 -14px; position: relative; z-index: 2;}}
.wl-receipt .paper {{background: {PAPER}; padding: 22px 22px 34px; margin-top: -6px; position: relative;
  box-shadow: 0 18px 30px -18px rgba(0,0,0,.45);
  -webkit-mask: conic-gradient(from -45deg at bottom, #0000, #000 1deg 89deg, #0000 90deg) 50% / 14px 100%;
          mask: conic-gradient(from -45deg at bottom, #0000, #000 1deg 89deg, #0000 90deg) 50% / 14px 100%;}}
.wl-receipt .head {{text-align: center; font-weight: 700; letter-spacing: .08em;}}
.wl-receipt .meta {{text-align: center; font-size: 12.5px; opacity: .75; margin-bottom: 6px;}}
.wl-receipt .rule {{border-top: 1.5px dashed rgba(27,36,32,.45); margin: 9px 0;}}
.wl-receipt .row {{display: grid; grid-template-columns: 1.6em 1fr auto 5.6em; gap: 0 .5em; align-items: baseline;}}
.wl-receipt .row .kg {{text-align: right; white-space: nowrap;}}
.wl-receipt .row .cost {{text-align: right; white-space: nowrap;}}
.wl-receipt .row .est {{font-size: 11px; opacity: .65;}}
.wl-receipt .total {{display: flex; justify-content: space-between; font-weight: 700; font-size: 15.5px;}}
.wl-receipt .total.big {{font-size: 19px;}}
.wl-receipt .foot {{text-align: center; font-size: 12px; opacity: .7; margin-top: 8px;}}
.wl-receipt .bars {{height: 34px; margin: 12px 18px 0; background: repeating-linear-gradient(90deg, {INK} 0 2px, transparent 2px 4px,
  {INK} 4px 5px, transparent 5px 8px, {INK} 8px 11px, transparent 11px 12px);}}
"""


def receipt_html(receipt: Receipt) -> str:
    rows = "".join(
        f'<div class="row line"><span>{icon(l.dish)}</span><span>{esc(l.dish)}'
        f'{" <span class=est>(est.)</span>" if l.estimated else ""}</span>'
        f'<span class="kg">{esc(l.kg)}</span><span class="cost">{esc(l.cost)}</span></div>'
        for l in receipt.lines)
    return (
        '<div class="wl-receipt"><div class="slot"></div><div class="paper">'
        f'<div class="head line">{esc(receipt.title)}</div>'
        f'<div class="meta line">{esc(receipt.date)} &nbsp;/&nbsp; {receipt.throws} throw{"s" if receipt.throws != 1 else ""}</div>'
        f'<div class="rule line"></div>{rows}<div class="rule line"></div>'
        f'<div class="total line"><span>Wasted</span><span>{esc(receipt.total_kg)}</span></div>'
        f'<div class="total big line"><span>You paid</span><span>{esc(receipt.total_cost)}</span></div>'
        f'<div class="rule line"></div><div class="foot line">{esc(receipt.footer)}</div>'
        '<div class="bars line"></div></div></div>')


STORY_CSS = f"""
#wl-story {{--ink: {INK}; --basil: {BASIL}; --tomato: {TOMATO}; --yolk: {YOLK}; --paper: {PAPER}; --steel: {STEEL};
  color: var(--ink); font-family: 'Figtree', system-ui, sans-serif; overflow: hidden;}}
#wl-story a {{color: inherit;}}
#wl-story .display {{font-family: 'Big Shoulders Display', 'Arial Narrow', sans-serif; font-weight: 800; line-height: .92;
  letter-spacing: -.005em;}}
#wl-story .wrap {{max-width: 1180px; margin: 0 auto; padding: 0 clamp(20px, 4vw, 56px);}}
#wl-story .btn {{display: inline-flex; align-items: center; gap: .5em; padding: .85em 1.35em; border-radius: 999px;
  font-weight: 650; text-decoration: none; font-size: 1rem; border: 2px solid transparent; cursor: pointer;
  transition: transform .15s ease, background .15s ease;}}
#wl-story .btn:hover {{transform: translateY(-2px);}}
#wl-story .btn:focus-visible {{outline: 3px solid var(--yolk); outline-offset: 3px;}}
#wl-story .btn.yolk {{background: var(--yolk); color: var(--ink);}}
#wl-story .btn.ghost {{border-color: rgba(255,255,255,.6); color: #fff;}}
#wl-story .btn.basil {{background: var(--basil); color: #fff;}}

/* hero */
#wl-story .hero {{position: relative; min-height: max(560px, 88vh); display: flex; align-items: flex-end; color: #fff;
  background: #0E1411;}}
#wl-story .hero {{isolation: isolate;}}
#wl-story .hero video {{position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; opacity: .62; z-index: 0;}}
#wl-story .hero::after {{content: ""; position: absolute; inset: 0; z-index: 1; pointer-events: none;
  background: linear-gradient(180deg, rgba(14,20,17,.15) 0%, rgba(14,20,17,.35) 45%, rgba(14,20,17,.92) 100%);}}
#wl-story .hero .top {{position: absolute; top: 0; left: 0; right: 0; z-index: 2; display: flex; justify-content: space-between;
  align-items: center; padding: 22px clamp(20px, 4vw, 56px);}}
#wl-story .brand {{font-family: 'Big Shoulders Display', sans-serif; font-weight: 800; font-size: 1.7rem; letter-spacing: .01em;}}
#wl-story .brand i {{font-style: normal; color: var(--yolk);}}
#wl-story .hero .body {{position: relative; z-index: 2; padding-bottom: clamp(40px, 8vh, 90px);}}
#wl-story .hero h1 {{font-size: clamp(3.2rem, 7.2vw, 7rem); margin: 0 0 .3em; color: #fff; padding: 0;
  line-height: .9; font-family: 'Big Shoulders Display', 'Arial Narrow', sans-serif; font-weight: 800;}}
#wl-story .hero h1 span {{display: block; white-space: nowrap; padding: 0; margin: 0;
  animation: wl-rise .9s cubic-bezier(.2,.8,.2,1) both;}}
#wl-story .hero h1 span:nth-child(2) {{animation-delay: .12s;}}
#wl-story .hero h1 span:nth-child(3) {{animation-delay: .24s;}}
#wl-story .hero p {{font-size: clamp(1.05rem, 1.6vw, 1.3rem); max-width: 34em; line-height: 1.5; margin: 0 0 1.6em;
  animation: wl-fade .8s .5s ease both; color: rgba(255,255,255,.9);}}
#wl-story .hero .ctas {{display: flex; gap: 12px; flex-wrap: wrap; animation: wl-fade .8s .7s ease both;}}
#wl-story .hero .note {{position: absolute; right: clamp(20px, 4vw, 56px); bottom: 26px; z-index: 2; font-size: .82rem;
  color: rgba(255,255,255,.65); max-width: 22em; text-align: right;}}
@keyframes wl-rise {{from {{transform: translateY(60%); opacity: 0;}}}}
@keyframes wl-fade {{from {{opacity: 0;}}}}

/* marquee */
#wl-story .marquee {{background: var(--basil); color: #fff; overflow: hidden; white-space: nowrap; padding: 16px 0;}}
#wl-story .marquee .track {{display: inline-flex; gap: 2.6rem; animation: wl-scroll 38s linear infinite; padding-left: 2.6rem;}}
#wl-story .marquee span {{font-family: 'Big Shoulders Display', sans-serif; font-weight: 800; font-size: 2.1rem; letter-spacing: .02em;}}
@keyframes wl-scroll {{to {{transform: translateX(-50%);}}}}

/* world */
#wl-story .world {{background: var(--steel); padding: clamp(70px, 11vh, 130px) 0;}}
#wl-story .world h2 {{font-size: clamp(2.8rem, 6vw, 5.2rem); margin: 0 0 .35em;}}
#wl-story .lead {{font-size: clamp(1.35rem, 2.4vw, 2rem); line-height: 1.35; max-width: 30em; margin: 0;}}
#wl-story .num {{font-family: 'Big Shoulders Display', sans-serif; font-weight: 800; font-size: 1.35em; color: var(--tomato);
  white-space: nowrap;}}
#wl-story .plates {{display: flex; align-items: flex-end; gap: clamp(10px, 2.4vw, 30px); margin: 54px 0 60px; flex-wrap: nowrap;}}
#wl-story .plate {{width: clamp(58px, 9vw, 118px); aspect-ratio: 1; border-radius: 50%; background: #fff;
  box-shadow: inset 0 0 0 7px #E3E8E4, 0 10px 18px -10px rgba(0,0,0,.35); display: grid; place-items: center;
  font-size: clamp(1.6rem, 3.6vw, 3.2rem); transition: transform 1.1s cubic-bezier(.5,0,.3,1) .5s, opacity .4s 1.5s;}}
#wl-story .bin {{width: clamp(70px, 10vw, 124px); margin-left: clamp(16px, 3vw, 40px); position: relative;}}
#wl-story .bin .lid {{height: 12px; background: var(--ink); border-radius: 6px; margin: 0 -6px 4px;
  transform-origin: left bottom; transition: transform .5s ease .5s;}}
#wl-story .bin .can {{height: clamp(78px, 11vw, 130px); background: var(--ink); border-radius: 4px 4px 12px 12px;
  background-image: repeating-linear-gradient(90deg, transparent 0 18%, rgba(255,255,255,.12) 18% 22%);}}
#wl-story .world.seen .plate.gone {{transform: translate(calc(clamp(70px, 10vw, 124px) + clamp(26px, 5vw, 70px)), 30px) rotate(160deg) scale(.55);
  opacity: 0;}}
#wl-story .world.seen .bin .lid {{transform: rotate(-38deg); transition-delay: .3s;}}
#wl-story .world.seen.closed .bin .lid {{transform: none;}}
#wl-story .facts {{display: grid; grid-template-columns: 1fr 1fr; gap: clamp(24px, 5vw, 80px); max-width: 1000px;}}
#wl-story .facts p {{font-size: clamp(1.1rem, 1.7vw, 1.4rem); line-height: 1.45; margin: 0;}}
#wl-story .source {{margin-top: 40px; font-size: .85rem; color: #5B6A62;}}

/* how */
#wl-story .how {{background: var(--paper); padding: clamp(70px, 11vh, 130px) 0;}}
#wl-story .how h2 {{font-size: clamp(2.6rem, 5.4vw, 4.6rem); margin: 0 0 1em;}}
#wl-story .steps {{display: grid; grid-template-columns: repeat(3, 1fr); gap: clamp(16px, 2.4vw, 32px); list-style: none;
  padding: 0; margin: 0;}}
#wl-story .steps li {{position: relative;}}
#wl-story .steps video {{width: 100%; aspect-ratio: 4 / 5; object-fit: cover; border-radius: 18px; display: block;
  background: #DDE3DE;}}
#wl-story .steps .n {{position: absolute; top: 14px; left: 14px; width: 2.4rem; height: 2.4rem; border-radius: 50%;
  background: var(--yolk); display: grid; place-items: center; font-family: 'Big Shoulders Display', sans-serif;
  font-weight: 900; font-size: 1.4rem;}}
#wl-story .steps h3 {{font-family: 'Big Shoulders Display', sans-serif; font-weight: 800; font-size: 2rem; margin: 18px 0 4px;}}
#wl-story .steps p {{margin: 0; color: #4A5852; line-height: 1.45; max-width: 24em;}}
#wl-story .arrow {{display: none;}}

/* receipt day */
#wl-story .day {{background: var(--ink); color: #EEF1EE; padding: clamp(70px, 11vh, 130px) 0;}}
#wl-story .day .grid {{display: grid; grid-template-columns: 1.1fr 1fr; gap: clamp(30px, 6vw, 90px); align-items: center;}}
#wl-story .day h2 {{font-size: clamp(2.6rem, 5.4vw, 4.6rem); margin: 0 0 .4em; color: #fff;}}
#wl-story .day .lead {{color: rgba(238,241,238,.85);}}
#wl-story .ticket {{margin-top: 34px; background: var(--yolk); color: var(--ink); border-radius: 6px; padding: 18px 22px 20px;
  max-width: 30em; transform: rotate(-1.2deg); box-shadow: 0 16px 30px -16px rgba(0,0,0,.6);}}
#wl-story .ticket b {{display: block; font-family: 'Big Shoulders Display', sans-serif; font-weight: 800;
  font-size: clamp(1.6rem, 2.6vw, 2.2rem); line-height: 1.05; margin-bottom: 6px;}}
#wl-story .ticket small {{font-size: .9rem; opacity: .8;}}
#wl-story .day .again {{margin-top: 22px; background: transparent; color: #EEF1EE; border-color: rgba(238,241,238,.35);}}
#wl-story .printer .paper {{clip-path: inset(0 0 100% 0);}}
#wl-story .printer.printing .paper {{animation: wl-print 2.4s steps(24, end) forwards;}}
#wl-story .printer.done .paper {{clip-path: none;}}
@keyframes wl-print {{to {{clip-path: inset(0 0 -40px 0);}}}}
{RECEIPT_CSS}

/* next */
#wl-story .next {{background: var(--steel); padding: clamp(60px, 9vh, 110px) 0 40px;}}
#wl-story .next h2 {{font-size: clamp(2.4rem, 5vw, 4.2rem); margin: 0 0 .3em;}}
#wl-story .next p {{font-size: 1.15rem; max-width: 36em; line-height: 1.5; margin: 0 0 1.4em;}}
#wl-story .credits {{margin-top: 70px; padding-top: 18px; border-top: 1px solid #D3DAD5; font-size: .82rem; color: #5B6A62;}}

@media (max-width: 860px) {{
  #wl-story .facts, #wl-story .day .grid {{grid-template-columns: 1fr;}}
  #wl-story .steps {{grid-template-columns: 1fr;}}
  #wl-story .steps video {{aspect-ratio: 16 / 10;}}
  #wl-story .hero .note {{position: static; text-align: left; margin-top: 18px;}}
}}
@media (prefers-reduced-motion: reduce) {{
  #wl-story *, #wl-story *::before, #wl-story *::after {{animation: none !important; transition: none !important;}}
  #wl-story .hero h1 span, #wl-story .hero p, #wl-story .hero .ctas {{transform: none; opacity: 1;}}
  #wl-story .printer .paper {{clip-path: none;}}
}}
"""

STORY_JS = """
(() => {
  const root = document.getElementById('wl-story');
  if (!root) return;
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  root.querySelectorAll('video').forEach(v => { v.muted = true; if (!still) v.play().catch(() => {}); });

  const count = el => {
    const end = parseFloat(el.dataset.to), dec = parseInt(el.dataset.dec || '0', 10);
    const unit = el.dataset.suffix ? '\u00a0' + el.dataset.suffix : '';
    const fmt = x => x.toLocaleString('en-US', {minimumFractionDigits: dec, maximumFractionDigits: dec});
    if (still) { el.textContent = fmt(end) + unit; return; }
    const t0 = performance.now(), dur = 1400;
    const tick = t => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = fmt(end * e) + unit; if (k < 1) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  };

  const printer = root.querySelector('.printer');
  const print = () => {
    if (!printer) return;
    printer.classList.remove('printing', 'done'); void printer.offsetWidth; printer.classList.add('printing');
  };
  const again = root.querySelector('[data-print]');
  if (again) again.addEventListener('click', print);

  const io = new IntersectionObserver(entries => entries.forEach(entry => {
    if (!entry.isIntersecting) return;
    const el = entry.target; io.unobserve(el);
    if (el.classList.contains('world')) {
      el.classList.add('seen'); el.querySelectorAll('[data-to]').forEach(count);
      setTimeout(() => el.classList.add('closed'), 2300);
    } else if (el.classList.contains('printer')) { print(); }
  }), {threshold: 0.35});
  root.querySelectorAll('.world, .printer').forEach(el => io.observe(el));
})();
"""


REAL_CSS = """
#wl-story .rhero {background: var(--ink); color: #EEF1EE; padding: clamp(50px, 8vh, 90px) 0 clamp(60px, 9vh, 100px);}
#wl-story .rhero .grid {display: grid; grid-template-columns: 1.15fr .85fr; gap: clamp(30px, 6vw, 90px); align-items: center;}
#wl-story .rhero .brand {display: block; margin-bottom: clamp(40px, 8vh, 80px);}
#wl-story .rhero h1 {font-size: clamp(3.2rem, 7vw, 6.6rem); margin: 0 0 .35em; color: #fff; padding: 0;
  font-family: 'Big Shoulders Display', 'Arial Narrow', sans-serif; font-weight: 800; line-height: .9;}
#wl-story .rhero h1 span {display: block;}
#wl-story .rhero h1 span + span {color: var(--yolk);}
#wl-story .rhero p {font-size: clamp(1.1rem, 1.7vw, 1.35rem); line-height: 1.5; max-width: 28em; margin: 0 0 1em;
  color: rgba(238,241,238,.88);}
#wl-story .rhero .note {font-size: .85rem; color: rgba(238,241,238,.6);}
#wl-story .phone {justify-self: center; width: min(100%, 330px); border: 10px solid #0B100D; border-radius: 34px;
  overflow: hidden; background: #0B100D; transform: rotate(2.5deg); box-shadow: 0 30px 60px -25px rgba(0,0,0,.8);}
#wl-story .phone video {display: block; width: 100%; aspect-ratio: 9 / 16; object-fit: cover;}
#wl-story .clipcap {font-size: .85rem; color: #5B6A62; margin-top: 10px;}
#wl-story .left {background: var(--paper); padding: clamp(70px, 11vh, 120px) 0;}
#wl-story .left h2, #wl-story .measured h2 {font-size: clamp(2.6rem, 5.4vw, 4.6rem); margin: 0 0 .3em;}
#wl-story .left .lead {margin-bottom: 44px;}
#wl-story .clips {display: grid; grid-template-columns: 1.75fr 1fr; gap: clamp(14px, 2vw, 26px);}
#wl-story .clips video {display: block; width: 100%; height: clamp(300px, 34vw, 460px); object-fit: cover; border-radius: 18px;
  background: #DDE3DE;}
#wl-story .measured {background: var(--steel); padding: clamp(70px, 11vh, 120px) 0;}
#wl-story .measured .grid {display: grid; grid-template-columns: 1.3fr 1fr; gap: clamp(30px, 5vw, 70px); align-items: start;}
#wl-story .throws {display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 18px; margin-top: 34px;}
#wl-story .throw {background: #fff; border-radius: 16px; overflow: hidden; border: 1px solid #D3DAD5;}
#wl-story .throw img {display: block; width: 100%; aspect-ratio: 4 / 3; object-fit: cover; background: #DDE3DE;}
#wl-story .throw .t {padding: 14px 16px 16px;}
#wl-story .throw b {display: block; font-family: 'Big Shoulders Display', sans-serif; font-weight: 800; font-size: 2rem;
  line-height: 1;}
#wl-story .throw small {display: block; color: #5B6A62; margin-top: 6px; line-height: 1.4;}
#wl-story .honest {margin-top: 28px; font-size: .95rem; color: #4A5852; max-width: 34em; line-height: 1.5;}
#wl-story .measured .printer {background: var(--ink); border-radius: 22px; padding: 24px 22px 30px;}
#wl-story .empty {padding: 40px; border: 2px dashed #C3CCC6; border-radius: 16px; color: #5B6A62; margin-top: 30px;}
@media (max-width: 860px) {
  #wl-story .rhero .grid, #wl-story .measured .grid, #wl-story .clips {grid-template-columns: 1fr;}
  #wl-story .phone {transform: none;}
}
"""


@dataclass
class RealThrow:
    photo: str | None   # data URI, or None when the photo is missing
    dish: str
    grams: str
    detail: str


def real_html(clips: dict[str, str | None], throws: list[RealThrow], receipt: Receipt | None,
              ideal_href: str, dashboard_href: str) -> str:
    """The real case: our own canteen footage, then only what the prototype physically measured."""
    def clip(key: str, label: str, cls: str = "") -> str:
        src = clips.get(key)
        return _video(src, label, cls) if src else f'<div class="empty">Video {esc(key)} is not in media/real/.</div>'

    def card(t: RealThrow) -> str:
        photo = f'<img src="{t.photo}" alt="{esc(t.dish)} in the bin">' if t.photo else ""
        return (f'<div class="throw">{photo}<div class="t"><b>{icon(t.dish)} {esc(t.dish)}, {esc(t.grams)}</b>'
                f'<small>{esc(t.detail)}</small></div></div>')

    cards = "".join(card(t) for t in throws)
    n = len(throws)
    if n:
        measured = (f'<p class="lead">{n} throw{"s" if n != 1 else ""} of real food, weighed on a real scale and named by '
                    f'Gemini from a single photo.</p><div class="throws">{cards}</div>'
                    '<p class="honest">These are bench tests, not a kitchen service yet. We will report accuracy only '
                    'after at least 10 throws have been checked by a person.</p>')
        printer = f'<div class="printer">{receipt_html(receipt)}</div>' if receipt else ""
    else:
        measured = ('<div class="empty">No physical measurements yet. Start capture with WASTELENS_DATASET=live '
                    'and they will appear here.</div>')
        printer = ""
    return f"""<style>{STORY_CSS}{REAL_CSS}
.block-container {{max-width: none !important; padding: 0 !important;}}
.stMainBlockContainer .stVerticalBlock {{gap: 0 !important; row-gap: 0 !important;}}
.stApp header.stAppHeader {{display: none;}}</style>
<div id="wl-story">
  <section class="rhero">
    <div class="wrap grid">
      <div>
        <span class="brand">Waste<i>Lens</i></span>
        <h1><span>17:00.</span><span>Lunch is over.</span></h1>
        <p>This canteen cooked these dishes for lunch. Hours later they are still on the shelves, and nobody is going
          to eat them.</p>
        <div class="note">Filmed by our team in a working canteen, December 2026.</div>
      </div>
      <div class="phone">{clip("fridge", "Bowls of cold soup and salad left in a canteen display fridge")}</div>
    </div>
  </section>

  <section class="left">
    <div class="wrap">
      <h2 class="display">Full trays. No numbers.</h2>
      <p class="lead">The chef can see that food is left. Nobody can say how many kilograms of each dish, or what
        they cost. That is the number WasteLens is built to collect.</p>
      <div class="clips">
        {clip("steam", "Leftover mash, rice, cutlets and sauce on a steam table")}
        {clip("trays", "Close-up of half-full trays after lunch")}
      </div>
    </div>
  </section>

  <section class="measured">
    <div class="wrap grid">
      <div>
        <h2 class="display">What our prototype has measured.</h2>
        {measured}
      </div>
      {printer}
    </div>
  </section>

  <section class="next">
    <div class="wrap">
      <h2 class="display">Next: one full service.</h2>
      <p>Put the bin under the line for one lunch, record every throw, and compare the receipt with what the chef
        thought was left.</p>
      <a class="btn basil" href="{esc(dashboard_href)}" target="_self">Open the real dashboard</a>
      <a class="btn" href="{esc(ideal_href)}" target="_self" style="color:var(--ink)">Back to the ideal case</a>
      <div class="credits">Videos on this page: filmed by our team. Numbers on this page: physical measurements
        from data/live/ only, never the demo data.</div>
    </div>
  </section>
</div>
<script>{STORY_JS}</script>"""


def _video(src: str, label: str, cls: str = "") -> str:
    return (f'<video class="{cls}" src="{esc(src)}" autoplay muted loop playsinline preload="metadata" '
            f'aria-label="{esc(label)}"></video>')


def story_html(receipt: Receipt | None, advice: str, advice_note: str, dashboard_href: str, real_href: str) -> str:
    dishes = ["pasta", "sushi", "pizza", "burger", "curry", "soup", "salad", "rice", "bread", "plov"]
    strip = "".join(f"<span>{icon(d)} {d}</span>" for d in dishes) * 2
    plates = "".join(f'<div class="plate{" gone" if i == 4 else ""}">{icon(d)}</div>'
                     for i, d in enumerate(["pasta", "sushi", "curry", "pizza", "salad"]))
    if receipt:
        paper = receipt_html(receipt)
        ticket = (f'<div class="ticket"><b>{esc(advice)}</b><small>{esc(advice_note)}</small></div>' if advice else "")
        again = '<button class="btn again" type="button" data-print>Print it again</button>'
    else:
        paper = ('<div class="wl-receipt"><div class="slot"></div><div class="paper"><div class="head">No demo data yet</div>'
                 '<div class="foot">Run py -3.13 make_sample_data.py to print a sample day.</div></div></div>')
        ticket, again = "", ""
    return f"""<style>{STORY_CSS}
.block-container {{max-width: none !important; padding: 0 !important;}}
.stMainBlockContainer .stVerticalBlock {{gap: 0 !important; row-gap: 0 !important;}}
.stApp header.stAppHeader {{display: none;}}</style>
<div id="wl-story">
  <section class="hero" aria-label="WasteLens">
    {_video(VIDEOS["hero"], "A hot pan smoking on a kitchen stove")}
    <div class="top"><span class="brand">Waste<i>Lens</i></span>
      <a class="btn ghost" href="{esc(dashboard_href)}" target="_self">Open the dashboard</a></div>
    <div class="wrap body">
      <h1 class="display"><span>Every</span><span>kitchen bin</span><span>keeps a receipt.</span></h1>
      <p>WasteLens weighs what a kitchen throws away, names the dish, and tells the chef how much to cook tomorrow.</p>
      <div class="ctas"><a class="btn yolk" href="#wl-day">Print a day's receipt</a>
        <a class="btn ghost" href="#wl-how">See how it works</a></div>
    </div>
    <div class="note">This is the ideal case: a kitchen that runs WasteLens every service. Kitchen numbers here are synthetic demo data.</div>
  </section>

  <div class="marquee" aria-hidden="true"><div class="track">{strip}</div></div>

  <section class="world">
    <div class="wrap">
      <h2 class="display">The world's bin is overflowing.</h2>
      <p class="lead">In 2022 the world threw away <span class="num" data-to="1.05" data-dec="2" data-suffix="billion">1.05 billion</span>
        tonnes of food. That's about one plate in every five.</p>
      <div class="plates" aria-hidden="true">{plates}<div class="bin"><div class="lid"></div><div class="can"></div></div></div>
      <div class="facts">
        <p><span class="num" data-to="290" data-suffix="million">290 million</span> tonnes came from restaurants, canteens
          and caterers: kitchens like the one WasteLens watches.</p>
        <p>Wasted food causes <span class="num">8–10%</span> of global greenhouse gas emissions, while
          <span class="num" data-to="783" data-suffix="million">783 million</span> people go hungry.</p>
      </div>
      <div class="source">Source: UNEP Food Waste Index Report 2024 (figures for 2022).</div>
    </div>
  </section>

  <section class="how" id="wl-how">
    <div class="wrap">
      <h2 class="display">Three steps, no extra work.</h2>
      <ol class="steps">
        <li>{_video(VIDEOS["cook"], "A chef cooking in a restaurant kitchen")}<span class="n">1</span>
          <h3>Cook as usual</h3><p>Nothing changes on the line. The bin stands on an ordinary kitchen scale.</p></li>
        <li>{_video(VIDEOS["throw"], "Someone throwing food away")}<span class="n">2</span>
          <h3>Throw it in the bin</h3><p>A camera sees which dish went in. The scale's display says how much it weighed.</p></li>
        <li>{_video(VIDEOS["plate"], "A plate of food")}<span class="n">3</span>
          <h3>Cook what gets eaten</h3><p>Each dish gets a suggested batch for tomorrow: what was eaten, plus 5%.</p></li>
      </ol>
    </div>
  </section>

  <section class="day" id="wl-day">
    <div class="wrap grid">
      <div>
        <h2 class="display">A day in the ideal kitchen.</h2>
        <p class="lead">Every throw becomes a line on the bin's receipt. At the end of service the chef sees what was
          wasted, what it cost, and what to change.</p>
        {ticket}
        {again}
      </div>
      <div class="printer">{paper}</div>
    </div>
  </section>

  <section class="next">
    <div class="wrap">
      <h2 class="display">Next: the real kitchen.</h2>
      <p>The ideal case shows where WasteLens is going. The real case shows how far we got: our own trials with a
        camera, a scale and real food.</p>
      <a class="btn basil" href="{esc(real_href)}" target="_self">See the real case</a>
      <a class="btn" href="{esc(dashboard_href)}" target="_self" style="color:var(--ink)">Explore the demo dashboard</a>
      <div class="credits">Videos: Pexels (free stock footage). Global figures: UNEP Food Waste Index Report 2024.
        Kitchen figures on this page: synthetic demo data.</div>
    </div>
  </section>
</div>
<script>{STORY_JS}</script>"""
