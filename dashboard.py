"""WasteLens kitchen dashboard.

    py -3.13 -m streamlit run dashboard.py

The dataset comes from WASTELENS_DATASET (live | demo, default live) and can be switched in
the sidebar: "Ideal case" is the synthetic DEMO dataset, "Real case" the LIVE one. Their
statistics are never combined. Calculations live in dashboard_core.py; the story page and
the bin receipt in dashboard_story.py.
"""
import base64
import html
from datetime import date as Date
from datetime import datetime, timedelta, timezone
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import dashboard_core as core
import dashboard_story as story

TZ = timezone(timedelta(hours=5))
INK, BASIL, BASIL_SOFT, TOMATO, TOMATO_SOFT, YOLK = "#1B2420", "#2C6A48", "#A8C9B4", "#E2502F", "#F2B3A2", "#F3C33C"
MUTED, LINE, PAPER = "#5B6A62", "#D3DAD5", "#FFFDF7"
PAGES = ["Story", "Real", "Overview", "Preparation", "Analytics", "Review", "Accuracy", "Menu"]
PAGE_LABELS = {"Story": "The story", "Real": "The real kitchen", "Overview": "Today", "Preparation": "Cook less", "Analytics": "Trends",
               "Review": "Check throws", "Accuracy": "Accuracy", "Menu": "Menu"}
DATASET_LABELS = {"demo": "Ideal case", "live": "Real case"}

st.set_page_config(page_title="WasteLens", page_icon="🗑️", layout="wide", initial_sidebar_state="expanded")

st.markdown(f"""<style>
.block-container {{padding-top: 2.4rem; padding-bottom: 4rem; max-width: 1280px;}}
header[data-testid="stHeader"] {{background: transparent;}}
h1, h2, h3 {{letter-spacing: -.005em;}}
h3 {{font-size: 1.9rem !important; font-weight: 800 !important; margin-top: 1.4rem !important;}}

.wl-head {{display: flex; align-items: baseline; gap: 1rem; flex-wrap: wrap; margin-bottom: .2rem;}}
.wl-title {{font-family: 'Big Shoulders Display', sans-serif; font-weight: 800; font-size: clamp(2.8rem, 5vw, 4rem);
           line-height: .95; color: {INK};}}
.wl-pill {{font-size: .82rem; padding: .3rem .75rem; border-radius: 999px; white-space: nowrap; position: relative; top: -.5rem;}}
.wl-pill b {{font-weight: 700; margin-right: .35em;}}
.wl-live {{background: {BASIL}; color: #fff;}}
.wl-demo {{background: {YOLK}; color: {INK};}}
.wl-sub {{color: {MUTED}; font-size: 1rem; margin: .5rem 0 1.4rem; max-width: 60em;}}

.wl-strip {{display: grid; grid-template-columns: repeat(4, 1fr); background: #fff; border-radius: 16px;
           border: 1px solid {LINE}; overflow: hidden; margin: .4rem 0 1.2rem;}}
.wl-cell {{padding: 1.05rem 1.3rem 1.1rem; position: relative; min-width: 0;}}
.wl-cell + .wl-cell {{border-left: 2px dashed {LINE};}}
.wl-cell .label {{font-size: .9rem; color: {MUTED};}}
.wl-cell .value {{font-family: 'Big Shoulders Display', sans-serif; font-weight: 800; font-size: clamp(2rem, 3.2vw, 2.9rem);
                 line-height: 1.05; color: {INK}; margin-top: .15rem; white-space: nowrap; overflow: hidden;
                 text-overflow: ellipsis;}}
.wl-cell .value.money {{color: {TOMATO};}}
.wl-cell .note {{font-size: .82rem; color: {MUTED}; margin-top: .1rem;}}
@media (max-width: 900px) {{ .wl-strip {{grid-template-columns: 1fr 1fr;}}
  .wl-cell:nth-child(3) {{border-left: none;}} .wl-cell:nth-child(n+3) {{border-top: 2px dashed {LINE};}} }}

.wl-ticket {{background: {YOLK}; color: {INK}; border-radius: 8px; padding: 1.1rem 1.4rem 1.2rem; margin: .4rem 0 1rem;
            box-shadow: 0 14px 26px -18px rgba(27,36,32,.55); position: relative;}}
.wl-ticket .label {{font-size: .88rem; font-weight: 600; opacity: .8;}}
.wl-ticket .text {{font-family: 'Big Shoulders Display', sans-serif; font-weight: 800; font-size: clamp(1.7rem, 2.6vw, 2.3rem);
                  line-height: 1.02; margin: .25rem 0 .45rem;}}
.wl-ticket .note {{font-size: .9rem; opacity: .85; line-height: 1.45;}}
.wl-hint {{background: transparent; border: 2px dashed #BFCBC2; border-radius: 12px; padding: .95rem 1.2rem;
          color: {MUTED}; margin: .4rem 0 1rem; font-size: .95rem;}}
.wl-noimg {{background: #E2E8E3; border-radius: 12px; aspect-ratio: 16/10; display: flex; align-items: center;
           justify-content: center; color: {MUTED}; font-size: .85rem;}}
.wl-cap {{font-size: .9rem; color: {INK}; margin: .45rem 0 1.1rem; line-height: 1.35;}}
.wl-cap .muted {{color: {MUTED};}}
[data-testid="stImage"] img {{border-radius: 12px;}}
{story.RECEIPT_CSS}
.wl-receipt-wrap {{background: {INK}; border-radius: 18px; padding: 1.6rem 1.2rem 1.8rem;}}

section[data-testid="stSidebar"] .wl-brand {{font-family: 'Big Shoulders Display', sans-serif; font-weight: 800;
  font-size: 2.1rem; color: #fff; line-height: 1;}}
section[data-testid="stSidebar"] .wl-brand i {{font-style: normal; color: {YOLK};}}
section[data-testid="stSidebar"] .wl-tag {{font-size: .85rem; color: #AEBBB3; margin: .35rem 0 1.4rem;}}
</style>""", unsafe_allow_html=True)


# ---------- small view helpers ----------

def esc(text) -> str:
    return html.escape(str(text))


def money(amount) -> str:
    return core.fmt_money(amount, st.session_state.get("currency", "UZS"))


def currency() -> str:
    return st.session_state.get("currency", "UZS")


def badge(dataset: core.Dataset) -> str:
    if dataset.synthetic:
        return '<span class="wl-pill wl-demo"><b>Ideal case</b>synthetic demonstration data</span>'
    return '<span class="wl-pill wl-live"><b>Real case</b>physical measurements</span>'


def header(title: str, dataset: core.Dataset, sub: str = "") -> None:
    st.markdown(f'<div class="wl-head"><span class="wl-title">{esc(title)}</span>{badge(dataset)}</div>'
                f'<div class="wl-sub">{esc(sub)}</div>', unsafe_allow_html=True)


def strip(cells: list[tuple[str, str, str, bool]]) -> None:
    """One perforated ticket strip: (label, value, note, is_money) per cell."""
    st.markdown('<div class="wl-strip">' + "".join(
        f'<div class="wl-cell"><div class="label">{esc(label)}</div>'
        f'<div class="value{" money" if is_money else ""}" title="{esc(value)}">{esc(value)}</div>'
        f'<div class="note">{esc(note)}</div></div>' for label, value, note, is_money in cells) + '</div>',
        unsafe_allow_html=True)


def ticket(label: str, text: str, note: str) -> None:
    st.markdown(f'<div class="wl-ticket"><div class="label">{esc(label)}</div><div class="text">{esc(text)}</div>'
                f'<div class="note">{esc(note)}</div></div>', unsafe_allow_html=True)


def hint(text_html: str) -> None:
    st.markdown(f'<div class="wl-hint">{text_html}</div>', unsafe_allow_html=True)


def now() -> datetime:
    return datetime.now(TZ).replace(tzinfo=None)


def default_date(events: pd.DataFrame) -> str:
    today = now().date().isoformat()
    dates = sorted(set(events["date"]))
    return today if not dates or today in dates else dates[-1]


def date_picker(events: pd.DataFrame, key: str) -> str:
    column, _ = st.columns([1, 3])
    chosen = column.date_input("Service date", value=Date.fromisoformat(default_date(events)),
                               key=key, format="YYYY-MM-DD")
    return chosen.isoformat()


def bar_height(rows: int) -> int:
    return max(140, 34 * rows + 40)


def dish_label(dish: str) -> str:
    return f"{story.icon(dish)} {dish}"


# ---------- data ----------

class Bundle:
    def __init__(self, dataset: core.Dataset):
        self.dataset = dataset
        self.menu = core.load_menu(dataset)
        st.session_state["currency"] = self.menu.currency
        self.events = core.load_events(dataset, self.menu)
        self.cooked, self.cooked_skipped, self.cooked_error = core.load_cooked(dataset)
        self.reviews, self.reviews_skipped, self.reviews_error = core.load_reviews(dataset)

    @property
    def ev(self) -> pd.DataFrame:
        return self.events.frame

    def show_problems(self) -> None:
        for message in (self.events.error, self.cooked_error, self.reviews_error):
            if message:
                st.error(message)
        if self.menu.problems:
            st.warning("Menu problem: " + " ".join(self.menu.problems)
                       + (" Using the dishes.json template instead." if self.menu.source else ""))
        skipped = self.events.skipped + self.cooked_skipped + self.reviews_skipped
        if skipped:
            st.caption(f"{skipped} incomplete or invalid row(s) were ignored.")

    def empty_message(self) -> None:
        if self.dataset.synthetic:
            hint("The ideal-case kitchen has no data yet. Create synthetic sample data with "
                 "<code>py -3.13 make_sample_data.py</code>.")
        else:
            hint("No waste events recorded in the LIVE dataset yet. Start capture with "
                 "<code>$env:WASTELENS_DATASET = 'live'; py -3.13 wastelens_test.py</code> and they will appear here.")


def receipt_for(bundle: Bundle, day: pd.DataFrame, date: str) -> story.Receipt:
    dishes = core.by_dish(day)
    lines = [story.ReceiptLine(r.dish, core.fmt_kg(r.kg), money(r.cost), bool(r.price_estimated))
             for r in dishes.itertuples()]
    title = "IDEAL KITCHEN BIN" if bundle.dataset.synthetic else "WASTELENS BIN"
    footer = ("Synthetic demo data. Not a real kitchen." if bundle.dataset.synthetic
              else "Physical measurements. Costs at menu prices.")
    return story.Receipt(title, date, len(day), lines, core.fmt_kg(day["kg"].sum()), money(day["cost"].sum()), footer)


def recommendation_text(rec: dict) -> tuple[str, str]:
    days = int(rec["days_used"])
    text = f'Cook about {int(rec["suggested"])} portions of {rec["dish"]} next time, not {int(rec["cooked"])}.'
    note = (f'Based on {days} recorded service day{"s" if days != 1 else ""}: about {rec["mean_eaten"]:.0f} portions '
            f'eaten on average, plus a 5% buffer. Potential saving about {int(rec["potential_portions"])} portions, '
            f'{money(rec["potential_uzs"])} per service. This is an estimate, not a measured saving.')
    return text, note


def choose_dataset() -> core.Dataset:
    try:
        configured = core.selected_dataset()
    except core.DataError as exc:
        st.error(str(exc))
        st.stop()
    if "dataset" not in st.session_state:
        asked = st.query_params.get("dataset")
        st.session_state.dataset = asked if asked in core.DATASETS else configured
    st.sidebar.radio(
        "Kitchen", ["demo", "live"], key="dataset",
        format_func=lambda n: "Ideal case: synthetic demo data" if n == "demo" else "Real case: our measurements",
        help=f"Started with WASTELENS_DATASET = {configured}. The two datasets are never combined.")
    return core.Dataset(st.session_state.dataset, core.data_root())


def choose_page() -> str:
    if "page" not in st.session_state:
        asked = st.query_params.get("page")
        st.session_state.page = asked if asked in PAGES else PAGES[0]
    return st.sidebar.radio("Page", PAGES, key="page", format_func=PAGE_LABELS.get, label_visibility="collapsed")


# ---------- charts ----------

def styled(chart: alt.Chart) -> alt.Chart:
    return (chart.configure_view(stroke=None)
            .configure_axis(labelFont="Figtree", titleFont="Figtree", labelColor=MUTED, titleColor=MUTED,
                            labelFontSize=12, titleFontSize=12, titleFontWeight=500, domainColor=LINE, tickColor=LINE)
            .configure_legend(labelFont="Figtree", labelColor=MUTED, labelFontSize=12, symbolType="circle"))


def cost_by_dish_chart(table: pd.DataFrame) -> alt.Chart:
    data = table.assign(price=table["price_estimated"].map(
        {True: "Average price (estimate)", False: "Menu price"}),
        label=table["dish"].map(dish_label),
        cost_label=table["cost"].map(money), kg_label=table["kg"].map(core.fmt_kg))
    order = data.sort_values(["cost", "kg"], ascending=False)["label"].tolist()
    top = float(data["cost"].max()) if len(data) else 0.0
    scale = alt.Scale(domain=[0, top * 1.3 if top > 0 else 1], nice=False)  # room for the labels
    base = alt.Chart(data).encode(y=alt.Y("label:N", sort=order, title=None,
                                          axis=alt.Axis(labelLimit=200, labelFontSize=13, labelColor=INK, ticks=False,
                                                        domain=False, labelPadding=8)))
    bars = base.mark_bar(cornerRadiusEnd=6, height=22).encode(
        x=alt.X("cost:Q", title=f"Estimated cost ({currency()})", scale=scale,
                axis=alt.Axis(format="~s", grid=False, labels=False, ticks=False, domain=False, title=None)),
        color=alt.Color("price:N", title=None, legend=alt.Legend(orient="bottom"),
                        scale=alt.Scale(domain=["Menu price", "Average price (estimate)"], range=[TOMATO, TOMATO_SOFT])),
        tooltip=[alt.Tooltip("dish:N", title="Dish"), alt.Tooltip("kg_label:N", title="Waste"),
                 alt.Tooltip("cost_label:N", title="Cost"), alt.Tooltip("events:Q", title="Events"),
                 alt.Tooltip("price:N", title="Priced at")])
    labels = base.mark_text(align="left", dx=7, color=INK, fontSize=12.5, font="Figtree").encode(
        x="cost:Q", text=alt.Text("cost_label:N"))
    kg = base.mark_text(align="left", dx=7, dy=13, color=MUTED, fontSize=11, font="Figtree").encode(
        x="cost:Q", text="kg_label:N")
    return styled((bars + labels + kg).properties(height=bar_height(len(data)) + 14 * len(data) // 2))


def daily_chart(table: pd.DataFrame, selected: str | None = None) -> alt.Chart:
    data = table.assign(selected=table["date"] == selected, kg_label=table["kg"].map(core.fmt_kg),
                        cost_label=table["cost"].map(money),
                        day=pd.to_datetime(table["date"]).dt.strftime("%a %d"))
    return styled(alt.Chart(data).mark_bar(cornerRadiusTopLeft=8, cornerRadiusTopRight=8, size=34).encode(
        x=alt.X("day:N", title=None, sort=None, axis=alt.Axis(labelAngle=0, ticks=False, domain=False)),
        y=alt.Y("kg:Q", title="kg wasted", axis=alt.Axis(grid=True, gridColor="#E2E8E3", ticks=False, domain=False,
                                                          tickCount=4)),
        color=alt.condition("datum.selected", alt.value(BASIL), alt.value(BASIL_SOFT)),
        tooltip=[alt.Tooltip("date:N", title="Day"), alt.Tooltip("kg_label:N", title="Waste"),
                 alt.Tooltip("cost_label:N", title="Cost"), alt.Tooltip("events:Q", title="Events")],
    ).properties(height=280))


def hourly_chart(table: pd.DataFrame) -> alt.Chart:
    data = table.assign(hour_label=table["hour"].map(lambda h: f"{h:02d}:00"),
                        kg_label=table["kg"].map(core.fmt_kg))
    return styled(alt.Chart(data).mark_bar(cornerRadiusTopLeft=8, cornerRadiusTopRight=8).encode(
        x=alt.X("hour_label:N", title=None, sort=None, axis=alt.Axis(labelAngle=0, ticks=False, domain=False)),
        y=alt.Y("kg:Q", title="kg wasted", axis=alt.Axis(grid=True, gridColor="#E2E8E3", ticks=False, domain=False,
                                                          tickCount=4)),
        color=alt.Color("service:N", title=None, legend=alt.Legend(orient="bottom"),
                        scale=alt.Scale(domain=["Lunch", "Dinner", "Outside service hours"],
                                        range=[BASIL, YOLK, "#B9C4BC"])),
        tooltip=[alt.Tooltip("hour_label:N", title="Hour"), alt.Tooltip("service:N", title="Service"),
                 alt.Tooltip("kg_label:N", title="Waste"), alt.Tooltip("events:Q", title="Events")],
    ).properties(height=280))


# ---------- pages ----------

def page_story(_: core.Dataset) -> None:
    """The ideal case, told with the DEMO dataset only (never the live one)."""
    demo =Bundle(core.Dataset("demo", core.data_root()))
    ev, receipt, advice, note = demo.ev, None, "", ""
    if len(ev):
        date = sorted(set(ev["date"]))[-1]
        receipt = receipt_for(demo, ev[ev["date"] == date], date)
        rec = core.top_recommendation(core.plan_for(ev, demo.cooked, demo.menu, date))
        if rec:
            advice, note = recommendation_text(rec)
    st.html(story.story_html(receipt, advice, note, dashboard_href="?dataset=demo&page=Overview",
                             real_href="?dataset=live&page=Real"),
            unsafe_allow_javascript=True)
    if ev.empty:
        demo.empty_message()


REAL_CLIPS = {"fridge": "fridge.mp4", "steam": "steam-table.mp4", "trays": "trays.mp4"}


@st.cache_data(show_spinner=False)
def clip_uri(path: str, mtime: float) -> str:
    return "data:video/mp4;base64," + base64.b64encode(Path(path).read_bytes()).decode("ascii")


def real_clips() -> dict[str, str | None]:
    folder = Path(__file__).resolve().parent / "media" / "real"
    clips = {}
    for key, name in REAL_CLIPS.items():
        path = folder / name
        clips[key] = clip_uri(str(path), path.stat().st_mtime) if path.is_file() else None
    return clips


def page_real(_: core.Dataset) -> None:
    """The real case, told with our canteen footage and the LIVE dataset only (never the demo one)."""
    live = Bundle(core.Dataset("live", core.data_root()))
    ev = live.ev.sort_values("timestamp")
    throws = []
    for row in ev.itertuples():
        image = core.thumbnail(core.photo_file(live.dataset, row.photo, row.id))
        photo = "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii") if image else None
        parts = [f"{row.timestamp:%d %b, %H:%M}"]
        ai_g = pd.to_numeric(getattr(row, "ai_reading_g", None), errors="coerce")
        if pd.notna(ai_g):
            parts.append(f"Gemini read {core.fmt_g(ai_g)} on the scale")
        conf = pd.to_numeric(getattr(row, "confidence", None), errors="coerce")
        if pd.notna(conf) and row.source != "staff":
            parts.append(f"named it {row.ai_dish} ({conf:.0%} sure, its own guess)")
        elif row.source == "staff":
            parts.append("dish chosen by staff")
        throws.append(story.RealThrow(photo, row.dish, core.fmt_g(row.grams), ", ".join(parts) + "."))
    receipt = None
    if len(ev):
        dates = sorted(set(ev["date"]))
        receipt = receipt_for(live, ev, dates[0] if len(dates) == 1 else f"{dates[0]} to {dates[-1]}")
    st.html(story.real_html(real_clips(), throws, receipt, ideal_href="?dataset=demo&page=Story",
                            dashboard_href="?dataset=live&page=Overview"),
            unsafe_allow_javascript=True)
    live.show_problems()


def recent_events(bundle: Bundle, day: pd.DataFrame, limit: int = 8) -> None:
    recent = day.sort_values("timestamp", ascending=False).head(limit)
    columns = st.columns(4)
    for i, row in enumerate(recent.itertuples()):
        column = columns[i % 4]
        image = core.thumbnail(core.photo_file(bundle.dataset, row.photo, row.id))
        if image:
            column.image(image, width="stretch")
        else:
            column.markdown('<div class="wl-noimg">Photo unavailable</div>', unsafe_allow_html=True)
        decided = "chosen by staff" if row.source == "staff" else "named by AI"
        column.markdown(
            f'<div class="wl-cap"><b>{esc(dish_label(row.dish))}</b> &nbsp;{esc(core.fmt_g(row.grams))} at '
            f'{row.timestamp:%H:%M}<br><span class="muted">{esc(money(row.cost))}'
            f'{" (estimate)" if row.price_estimated else ""}, {decided}</span></div>',
            unsafe_allow_html=True)


def page_overview(dataset: core.Dataset) -> None:
    refresh = st.sidebar.toggle("Auto-refresh every 5 s", key="refresh",
                                help="Only this page refreshes by itself, so entering data elsewhere is never interrupted.")

    @st.fragment(run_every=5 if refresh else None)
    def body():
        bundle = Bundle(dataset)
        ev = bundle.ev
        if len(ev):
            last = ev["timestamp"].max()
            sub = f"Latest recorded waste event: {last:%Y-%m-%d %H:%M} ({core.ago(last.to_pydatetime(), now())})."
        else:
            sub = "No waste events recorded in this dataset yet."
        header("Today", dataset, sub)
        bundle.show_problems()
        if ev.empty:
            bundle.empty_message()
            return
        date = date_picker(ev, key=f"overview-date-{dataset.name}")
        day = ev[ev["date"] == date]
        dishes = core.by_dish(day)

        estimated = int(day["price_estimated"].sum())
        top_cell = (("Costliest dish", dish_label(dishes.iloc[0]["dish"]),
                     f"{core.fmt_pct(dishes.iloc[0]['share'])} of the day's cost", False) if len(dishes)
                    else ("Costliest dish", "—", "no events on this day", False))
        strip([
            ("Food wasted", core.fmt_kg(day["kg"].sum()) if len(day) else "0 kg", f"on {date}", False),
            ("Estimated cost", money(day["cost"].sum() if len(day) else 0),
             f"{estimated} event(s) at average price" if estimated else "at menu cost per kg", True),
            ("Waste events", str(len(day)), f"last at {day['timestamp'].max():%H:%M}" if len(day) else "none on this day",
             False),
            top_cell,
        ])

        if day.empty:
            hint(f"No waste events on {date}. Pick another date above.")
            return
        left, right = st.columns([1, 1.35], gap="large")
        with left:
            st.markdown('<div class="wl-receipt-wrap">' + story.receipt_html(receipt_for(bundle, day, date))
                        + '</div>', unsafe_allow_html=True)
        with right:
            plan = core.plan_for(ev, bundle.cooked, bundle.menu, date)
            rec = core.top_recommendation(plan)
            if rec:
                text, note = recommendation_text(rec)
                ticket("Tomorrow's suggestion (estimate)", text, note)
            elif plan["cooked"].notna().any():
                hint("No reduction suggested: for the dishes entered, cooked portions are within the estimate "
                     "(average eaten + 5%), or more data is needed.")
            else:
                hint("No recommendation yet. Enter the portions cooked on this date on the <b>Cook less</b> page, "
                     "and WasteLens will estimate how many to cook next time.")
            st.subheader("Waste per recorded day")
            st.altair_chart(daily_chart(core.by_day(ev), date), width="stretch")
            st.caption("Only days with recorded events are shown.")
        st.subheader("Where the money went")
        st.altair_chart(cost_by_dish_chart(dishes), width="stretch")
        st.subheader("Latest throws")
        recent_events(bundle, day)

    body()


def page_preparation(dataset: core.Dataset) -> None:
    bundle = Bundle(dataset)
    header("Cook less", dataset,
           "Enter what the kitchen cooked. WasteLens estimates what was eaten and suggests the next batch.")
    bundle.show_problems()
    if not bundle.menu.names:
        st.error("The menu has no valid dishes. Fix it on the Menu page.")
        return
    ev = bundle.ev
    date = date_picker(ev, key=f"prep-date-{dataset.name}")
    entered = bundle.cooked[bundle.cooked["date"] == date].set_index("dish")["portions"]
    with st.form(f"cooked-{dataset.name}-{date}"):
        st.markdown(f"**Portions cooked on {date}.** Leave a dish empty if you don't know; 0 means none was cooked.")
        columns = st.columns(5)
        values = {}
        for i, dish in enumerate(bundle.menu.names):
            current = entered.get(dish)
            values[dish] = columns[i % 5].number_input(
                dish_label(dish), min_value=0, max_value=100_000, step=1,
                value=int(current) if current is not None and pd.notna(current) else None,
                placeholder="not entered", key=f"cooked-{dataset.name}-{date}-{dish}")
        if st.form_submit_button("Save cooked portions", type="primary"):
            saved = core.save_cooked(dataset, date, values)
            st.session_state["prep-saved"] = f"Saved {saved} dish(es) for {date}."
            st.rerun()
    if message := st.session_state.pop("prep-saved", None):
        st.success(message)

    plan = core.plan_for(ev, bundle.cooked, bundle.menu, date)
    if date not in set(ev["date"]):
        st.warning(f"No waste events were recorded on {date}, so this day's waste is unknown (not zero). "
                   "Suggestions use other recorded days only.")
    total = plan["potential_uzs"].dropna()
    if len(total) and total.sum() > 0:
        ticket("If the suggestions are followed (estimate)",
               f"About {money(total.sum())} less food in the bin per service.",
               "Estimated from recorded waste, not a measured saving. A measured saving needs waste recorded before "
               "and after the change.")
    st.subheader("Next preparation")
    view = pd.DataFrame({
        "Dish": plan["dish"].map(dish_label),
        "Cooked": plan["cooked"],
        "Wasted": plan["wasted_portions"],
        "Eaten (est.)": plan["eaten"],
        "Suggested": plan["suggested"],
        "Saving (portions)": plan["potential_portions"],
        "Saving (est.)": plan["potential_uzs"].map(lambda v: money(v) if pd.notna(v) else "—"),
        "Days": plan["days_used"],
        "Status": [s if d else f"{s}, not enough data"
                   for s, d in zip(plan["status"], plan["days_used"])],
    })
    st.dataframe(view, hide_index=True, width="stretch", height=36 * (len(view) + 1) + 4, column_config={
        "Cooked": st.column_config.NumberColumn("Cooked", format="%d", help="Portions cooked on this date"),
        "Wasted": st.column_config.NumberColumn("Wasted", format="%.1f", help="Portions in the waste bin"),
        "Eaten (est.)": st.column_config.NumberColumn(format="%.1f", help="Cooked − wasted"),
        "Suggested": st.column_config.NumberColumn("Suggested next time", format="%d",
                                                   help="Average eaten over the days used, + 5%, rounded up"),
        "Saving (portions)": st.column_config.NumberColumn(format="%d", help="Cooked − suggested, if positive"),
        "Saving (est.)": st.column_config.TextColumn(help="Estimated potential saving per service, not measured"),
        "Days": st.column_config.NumberColumn("Days used", format="%d"),
        "Status": st.column_config.TextColumn(width="medium"),
    })
    if (plan["days_flagged"] > 0).any():
        st.warning("Some days have more waste than cooked portions for a dish. Those days are left out; "
                   "check the cooked entry and the portion weight on the Menu page.")
    with st.expander("How the suggestion is calculated"):
        st.markdown(
            "- **Wasted portions** = grams discarded ÷ grams per portion (from the menu).\n"
            "- **Estimated eaten** = portions cooked − wasted portions.\n"
            "- **Suggested next time** = the average estimated eaten over the recorded days, plus a **5% buffer**, "
            "rounded up. The buffer covers normal day-to-day variation, so the kitchen does not run out.\n"
            "- Example: 120 cooked, 24 wasted → 96 eaten → 96 × 1.05 = 100.8 → **101** suggested.\n"
            "- A day is used only when portions were entered **and** the camera recorded at least one waste event "
            "that day. On such a day, a dish with no events counts as zero waste; a day with no events at all "
            "is unknown and left out.\n"
            "- This is a transparent average of past days, not a machine-learning forecast. More days make it "
            "more reliable; the kitchen's own judgement (events, holidays) still matters.")


def page_analytics(dataset: core.Dataset) -> None:
    bundle = Bundle(dataset)
    ev = bundle.ev
    days = sorted(set(ev["date"]))
    header("Trends", dataset,
           f"All {len(days)} recorded day(s) in this dataset. Days without any recorded event are left out, "
           "not counted as zero waste." if days else "")
    bundle.show_problems()
    if ev.empty:
        bundle.empty_message()
        return
    dishes = core.by_dish(ev)
    strip([
        ("Total waste", core.fmt_kg(ev["kg"].sum()), f"{len(ev)} throws", False),
        ("Estimated cost", money(ev["cost"].sum()), f"over {len(days)} recorded day(s)", True),
        ("Average per day", core.fmt_kg(ev["kg"].sum() / len(days)), money(ev["cost"].sum() / len(days)), False),
        ("Costliest dish", dish_label(dishes.iloc[0]["dish"]), f"{core.fmt_pct(dishes.iloc[0]['share'])} of the cost",
         False),
    ])

    st.subheader("Largest contributors to the cost")
    st.altair_chart(cost_by_dish_chart(dishes), width="stretch")
    if dishes["price_estimated"].any():
        st.caption("Categories that are not on the menu (plate waste, prep scraps, unsure, old dish names) are "
                   "costed at the average menu price per kg, an estimate.")

    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Day by day")
        st.altair_chart(daily_chart(core.by_day(ev)), width="stretch")
    with right:
        st.subheader("Time of day")
        st.altair_chart(hourly_chart(core.by_hour(ev)), width="stretch")
        services = core.by_service(ev)
        st.caption("Lunch is 11:00–16:00 and dinner 17:00–22:00. " + ", ".join(
            f"{r.service}: {core.fmt_kg(r.kg_per_day)} per day" for r in services.itertuples()) + ".")

    st.subheader("Waste per cooked portion")
    per_serving = core.waste_per_serving(ev, bundle.cooked, bundle.menu)
    if per_serving.empty:
        hint("Shown once cooked portions are entered on the Cook less page for days with recorded waste.")
    else:
        st.dataframe(pd.DataFrame({
            "Dish": per_serving["dish"].map(dish_label), "Days": per_serving["days"],
            "Portions cooked": per_serving["cooked"],
            "Wasted (kg)": per_serving["wasted_g"] / 1000, "Wasted g per cooked portion": per_serving["g_per_portion"],
            "Share of each portion wasted": per_serving["share"] * 100,
        }), hide_index=True, width="stretch", column_config={
            "Portions cooked": st.column_config.NumberColumn(format="%d"),
            "Wasted (kg)": st.column_config.NumberColumn(format="%.2f"),
            "Wasted g per cooked portion": st.column_config.NumberColumn(format="%.0f g"),
            "Share of each portion wasted": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
        })

    st.subheader("Compare two days")
    if len(days) < 2:
        hint("Needs at least two recorded days.")
        return
    a, b = st.columns(2)
    first = a.selectbox("First day", days, index=len(days) - 2, key=f"cmp-a-{dataset.name}")
    second = b.selectbox("Second day", days, index=len(days) - 1, key=f"cmp-b-{dataset.name}")
    table = core.compare_days(ev, first, second)
    table["dish"] = table["dish"].map(dish_label)
    st.dataframe(table.rename(columns={"dish": "Dish", first: f"{first} (kg)", second: f"{second} (kg)",
                                       "change": "Change (kg)"}),
                 hide_index=True, width="stretch", column_config={
                     f"{first} (kg)": st.column_config.NumberColumn(format="%.3f"),
                     f"{second} (kg)": st.column_config.NumberColumn(format="%.3f"),
                     "Change (kg)": st.column_config.NumberColumn(format="%+.3f")})


def page_review(dataset: core.Dataset) -> None:
    bundle = Bundle(dataset)
    header("Check throws", dataset,
           "Check events against their photos. Your values become the reference for accuracy.")
    bundle.show_problems()
    if dataset.synthetic:
        st.warning("Ideal case: these events and reviews are synthetic. They say nothing about how the "
                   "physical prototype performs.")
    ev = bundle.ev.sort_values("timestamp", ascending=False)
    if ev.empty:
        bundle.empty_message()
        return
    reviewed = bundle.reviews.set_index("id")
    show = st.radio("Show", ["Not yet reviewed", "All events"], horizontal=True, key=f"rv-filter-{dataset.name}")
    pool = ev if show == "All events" else ev[~ev["id"].isin(reviewed.index)]
    if pool.empty:
        st.success("Every event in this dataset has been reviewed.")
        return
    labels = {r.id: f"{r.timestamp:%Y-%m-%d %H:%M}  {story.icon(r.dish)} {r.dish}, {core.fmt_g(r.grams)}"
              + (" (reviewed)" if r.id in reviewed.index else "") for r in pool.itertuples()}
    event_id = st.selectbox(f"Event ({len(pool)})", list(labels), format_func=labels.get, key=f"rv-id-{dataset.name}")
    row = pool[pool["id"] == event_id].iloc[0]

    left, right = st.columns([1.2, 1], gap="large")
    with left:
        image = core.thumbnail(core.photo_file(dataset, row["photo"], row["id"]), size=(960, 600))
        if image:
            st.image(image, width="stretch")
        else:
            st.markdown('<div class="wl-noimg">Photo unavailable</div>', unsafe_allow_html=True)
    with right:
        ai_reading = row["ai_reading_g"]
        st.markdown("**What was recorded**")
        st.dataframe(pd.DataFrame({
            "": ["Dish", "Scale reading after the throw", "Weight of the throw", "Decided by"],
            "AI (original)": [row["ai_dish"] or "—", core.fmt_g(ai_reading) if pd.notna(ai_reading) else "not read", "", ""],
            "Final record": [row["dish"], core.fmt_g(row["reading_g"]), core.fmt_g(row["grams"]),
                             "staff" if row["source"] == "staff" else "AI"],
        }), hide_index=True, width="stretch")
        confidence = row["confidence"]
        if pd.notna(confidence):
            st.caption(f"The AI reported {confidence:.0%} confidence. That is its own guess, not measured accuracy.")
        prior = reviewed.loc[event_id] if event_id in reviewed.index else None
        options = list(dict.fromkeys(bundle.menu.names + core.EXTRAS + [row["dish"], row["ai_dish"]]
                                     + ([prior["true_dish"]] if prior is not None else [])))
        options = [o for o in options if o]
        with st.form(f"review-{dataset.name}-{event_id}"):
            st.markdown("**Your check.** Look at the photo, not at the AI's answer.")
            true_dish = st.selectbox("Dish you see", options,
                                     index=options.index(prior["true_dish"]) if prior is not None else None,
                                     placeholder="Choose the dish", format_func=dish_label)
            true_reading = st.number_input("Scale reading you see in the photo (g)", min_value=0.0, max_value=200_000.0,
                                           step=1.0, format="%.0f",
                                           value=float(prior["true_reading_g"]) if prior is not None else None,
                                           placeholder="Type the number on the display")
            if st.form_submit_button("Save verified values", type="primary"):
                if true_dish is None or true_reading is None:
                    st.error("Choose the dish and type the scale reading before saving.")
                else:
                    core.save_review(dataset, event_id, true_dish, true_reading, now())
                    st.session_state["review-saved"] = "Review saved."
                    st.rerun()
        if message := st.session_state.pop("review-saved", None):
            st.success(message)
        if prior is not None:
            st.caption(f"Reviewed {prior['checked_at']}. Saving again replaces that review.")


def page_accuracy(dataset: core.Dataset) -> None:
    bundle = Bundle(dataset)
    header("Accuracy", dataset, "Measured only on events a person checked on the Check throws page.")
    bundle.show_problems()
    if dataset.synthetic:
        st.warning("SYNTHETIC: these figures come from generated demo data and must not be used as evidence of "
                   "how the physical prototype performs.")
    result = core.accuracy(bundle.ev, bundle.reviews)
    n = result["n"]
    if n < core.MIN_REVIEWS:
        st.info(f"Only {n} reviewed event(s). With fewer than {core.MIN_REVIEWS}, these numbers can change a lot "
                "with each new review: report them with the sample size, not as overall accuracy.")
    if not n:
        strip([("Reviewed events", "0", f"of {len(bundle.ev)} recorded", False),
               ("Dish accuracy", "—", "no reviewed events yet", False),
               ("Scale reading accuracy", "—", "no reviewed events yet", False),
               ("Mean reading error", "—", "no reviewed events yet", False)])
        hint("Review events on the <b>Check throws</b> page to measure accuracy. "
             "Events the AI decided on its own are not reviews.")
        return
    strip([
        ("Reviewed events", str(n), f"of {len(bundle.ev)} recorded", False),
        ("Dish accuracy", core.fmt_pct(result["dish_accuracy"]), f"{result['dish_correct']} of {n} exact matches", False),
        ("Scale reading accuracy", core.fmt_pct(result["scale_accuracy"]),
         f"{result['scale_correct']} of {n} within max(5 g, 2%)", False),
        ("Mean reading error", core.fmt_g(result["mae_g"]) if result["mae_g"] is not None else "—",
         f"over {result['mae_n']} AI readings", False),
    ])
    notes = []
    if result["missing_ai_readings"]:
        notes.append(f"{result['missing_ai_readings']} event(s) where the AI could not read the scale count as misses.")
    if result["orphans"]:
        notes.append(f"{result['orphans']} review(s) refer to events not in this dataset and are ignored.")
    st.caption("A scale reading passes when it is within 5 g or 2% of the reviewed reading, whichever is larger. "
               "The AI's reported confidence is never used here. " + " ".join(notes))
    st.subheader("Verified dish × AI dish")
    st.caption("Rows: what the reviewer saw. Columns: what the AI chose. The diagonal is correct.")
    confusion = result["confusion"]
    st.dataframe(confusion, width="stretch", height=36 * (len(confusion) + 1) + 4)
    st.subheader("Reviewed events")
    table = result["table"].sort_values("timestamp", ascending=False)
    st.dataframe(pd.DataFrame({
        "Time": table["timestamp"].dt.strftime("%Y-%m-%d %H:%M"), "Verified dish": table["true_dish"],
        "AI dish": table["ai_dish"].replace("", "—"), "Dish ✓": table["dish_ok"],
        "Verified reading (g)": table["true_reading_g"], "AI reading (g)": table["ai_reading_g"],
        "Reading ✓": table["scale_ok"],
    }), hide_index=True, width="stretch", column_config={
        "Verified reading (g)": st.column_config.NumberColumn(format="%.0f"),
        "AI reading (g)": st.column_config.NumberColumn(format="%.0f")})


def page_menu(dataset: core.Dataset) -> None:
    bundle = Bundle(dataset)
    menu = bundle.menu
    where = f"data/{dataset.name}/menu.json"
    header("Menu", dataset, f"Cost per kg is the kitchen's estimated cost to make one kg of the cooked dish, in "
                            f"{menu.currency}. Changes are saved only to {where}, for this dataset.")
    bundle.show_problems()
    if menu.source == dataset.menu:
        st.caption(f"Loaded from {where}.")
    else:
        st.caption(f"No saved menu for this dataset yet: showing the dishes.json template. Saving creates {where}.")
    table = menu.table.reset_index()[["name", "grams_per_portion", "price_per_kg"]]
    small = menu.currency in core.CURRENCY_SYMBOLS
    with st.form(f"menu-{dataset.name}"):
        edited = st.data_editor(table, num_rows="dynamic", hide_index=True, width="stretch",
                                key=f"menu-editor-{dataset.name}", column_config={
                                    "name": st.column_config.TextColumn("Dish", required=True, max_chars=60),
                                    "grams_per_portion": st.column_config.NumberColumn(
                                        "Grams per portion", min_value=1, max_value=5000, step=1, format="%d"),
                                    "price_per_kg": st.column_config.NumberColumn(
                                        f"Estimated cost per kg ({menu.currency})", min_value=0, max_value=10_000_000,
                                        step=0.1 if small else 500, format="%.2f" if small else "localized")})
        if st.form_submit_button("Save menu", type="primary"):
            problems = core.save_menu(dataset, edited.to_dict("records"), menu)
            if problems:
                for problem in problems:
                    st.error(problem)
            else:
                st.session_state["menu-saved"] = f"Menu saved to {where}."
                st.rerun()
    if message := st.session_state.pop("menu-saved", None):
        st.success(message)
    others = sorted(set(bundle.ev["dish"]) - set(menu.names) - set(core.EXTRAS))
    st.caption("Past events keep the dish name they were recorded with; renaming a dish here does not change them."
               + (f" Recorded names not on this menu: {', '.join(others)}. They are costed at the average price "
                  "(an estimate)." if others else ""))


# ---------- app ----------

st.sidebar.markdown('<div class="wl-brand">Waste<i>Lens</i></div>'
                    '<div class="wl-tag">The bin that tells the kitchen what to cook.</div>', unsafe_allow_html=True)
selected = choose_dataset()
page = choose_page()
if selected.legacy_log.exists():
    st.sidebar.caption("The old data/waste_log.csv mixes sample and real events, so it is not used. "
                       "Data is read only from data/live/ or data/demo/.")

{"Story": page_story, "Real": page_real, "Overview": page_overview, "Preparation": page_preparation, "Analytics": page_analytics,
 "Review": page_review, "Accuracy": page_accuracy, "Menu": page_menu}[page](selected)
