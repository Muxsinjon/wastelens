"""WasteLens kitchen dashboard.

    py -3.13 -m streamlit run dashboard.py

The dataset comes from WASTELENS_DATASET (live | demo, default live) and can be switched in
the sidebar. LIVE and DEMO statistics are never combined. All calculations are in
dashboard_core.py.
"""
import html
from datetime import date as Date
from datetime import datetime, timedelta, timezone

import altair as alt
import pandas as pd
import streamlit as st

import dashboard_core as core

TZ = timezone(timedelta(hours=5))
GREEN, GREEN_SOFT, AMBER, INK, MUTED, LINE = "#1F5C3A", "#A9CDB4", "#B7791F", "#16211B", "#5B6B61", "#E1E6E0"
PAGES = ["Overview", "Preparation", "Analytics", "Review", "Accuracy", "Menu"]

st.set_page_config(page_title="WasteLens", layout="wide", initial_sidebar_state="expanded")

st.markdown(f"""<style>
.block-container {{padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1320px;}}
.wl-head {{display: flex; align-items: center; gap: .75rem; flex-wrap: wrap;}}
.wl-title {{font-size: 1.85rem; font-weight: 700; color: {INK}; letter-spacing: -.01em;}}
.wl-badge {{font-size: .72rem; font-weight: 700; letter-spacing: .05em; padding: .28rem .65rem;
           border-radius: 999px; white-space: nowrap;}}
.wl-live {{background: #E3F0E7; color: {GREEN}; border: 1px solid #BFD9C7;}}
.wl-demo {{background: #FFF1D6; color: #7A4E0E; border: 1px solid #EFCD8F;}}
.wl-sub {{color: {MUTED}; font-size: .92rem; margin: .3rem 0 1.2rem;}}
.wl-kpi {{background: #fff; border: 1px solid {LINE}; border-radius: 12px; padding: .95rem 1.1rem;
         min-height: 118px;}}
.wl-kpi .label {{font-size: .74rem; text-transform: uppercase; letter-spacing: .07em; color: {MUTED};
                font-weight: 650;}}
.wl-kpi .value {{font-size: clamp(1.3rem, 2.1vw, 1.85rem); font-weight: 700; color: {INK};
                line-height: 1.25; margin-top: .4rem; white-space: nowrap; overflow: hidden;
                text-overflow: ellipsis;}}
.wl-kpi .note {{font-size: .8rem; color: {MUTED}; margin-top: .25rem;}}
.wl-rec {{background: {GREEN}; color: #fff; border-radius: 12px; padding: 1rem 1.3rem; margin: 1.1rem 0 .4rem;}}
.wl-rec .label {{font-size: .74rem; text-transform: uppercase; letter-spacing: .07em; opacity: .8; font-weight: 650;}}
.wl-rec .text {{font-size: 1.15rem; font-weight: 650; margin: .3rem 0 .2rem;}}
.wl-rec .note {{font-size: .86rem; opacity: .88;}}
.wl-hint {{background: #fff; border: 1px dashed #BFCBC2; border-radius: 12px; padding: .85rem 1.1rem;
          color: {MUTED}; margin: 1.1rem 0 .4rem; font-size: .92rem;}}
.wl-noimg {{background: #EEF1ED; border: 1px solid {LINE}; border-radius: 8px; aspect-ratio: 16/10;
           display: flex; align-items: center; justify-content: center; color: {MUTED}; font-size: .8rem;}}
.wl-cap {{font-size: .84rem; color: {INK}; margin: .35rem 0 .9rem; line-height: 1.35;}}
.wl-cap .muted {{color: {MUTED};}}
h3 {{font-size: 1.12rem !important; margin-top: .6rem !important;}}
</style>""", unsafe_allow_html=True)


# ---------- small view helpers ----------

def esc(text) -> str:
    return html.escape(str(text))


def badge(dataset: core.Dataset) -> str:
    if dataset.synthetic:
        return '<span class="wl-badge wl-demo">DEMO · SYNTHETIC DEMONSTRATION DATA</span>'
    return '<span class="wl-badge wl-live">LIVE · PHYSICAL MEASUREMENTS</span>'


def header(title: str, dataset: core.Dataset, sub: str = "") -> None:
    sub_html = f'<div class="wl-sub">{esc(sub)}</div>' if sub else '<div class="wl-sub"></div>'
    st.markdown(f'<div class="wl-head"><span class="wl-title">{esc(title)}</span>{badge(dataset)}</div>{sub_html}',
                unsafe_allow_html=True)


def kpi(column, label: str, value: str, note: str = "") -> None:
    column.markdown(f'<div class="wl-kpi"><div class="label">{esc(label)}</div>'
                    f'<div class="value" title="{esc(value)}">{esc(value)}</div>'
                    f'<div class="note">{esc(note)}</div></div>', unsafe_allow_html=True)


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


# ---------- data ----------

class Bundle:
    def __init__(self, dataset: core.Dataset):
        self.dataset = dataset
        self.menu = core.load_menu(dataset)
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
            st.info("The DEMO dataset is empty. Create synthetic sample data with "
                    "`py -3.13 make_sample_data.py`.")
        else:
            st.info("No waste events recorded in the LIVE dataset yet. Start capture with "
                    "`$env:WASTELENS_DATASET = 'live'; py -3.13 wastelens_test.py` and they will appear here.")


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
        "Dataset", core.DATASETS, key="dataset",
        format_func=lambda n: "LIVE: physical measurements" if n == "live" else "DEMO: synthetic data",
        help=f"Started with WASTELENS_DATASET = {configured}. The two datasets are never combined.")
    return core.Dataset(st.session_state.dataset, core.data_root())


def choose_page() -> str:
    if "page" not in st.session_state:
        asked = st.query_params.get("page")
        st.session_state.page = asked if asked in PAGES else PAGES[0]
    return st.sidebar.radio("Page", PAGES, key="page", label_visibility="collapsed")


# ---------- charts ----------

def cost_by_dish_chart(table: pd.DataFrame) -> alt.Chart:
    data = table.assign(price=table["price_estimated"].map(
        {True: "Average price (estimate)", False: "Menu price"}),
        cost_label=table["cost"].map(core.fmt_uzs), kg_label=table["kg"].map(core.fmt_kg))
    order = data.sort_values(["cost", "kg"], ascending=False)["dish"].tolist()
    top = float(data["cost"].max()) if len(data) else 0.0
    scale = alt.Scale(domain=[0, top * 1.22 if top > 0 else 1], nice=False)  # room for the kg labels
    base = alt.Chart(data).encode(y=alt.Y("dish:N", sort=order, title=None, axis=alt.Axis(labelLimit=180)))
    bars = base.mark_bar(cornerRadiusEnd=3, height=20).encode(
        x=alt.X("cost:Q", title="Estimated cost (UZS)", scale=scale, axis=alt.Axis(format="~s", grid=False)),
        color=alt.Color("price:N", title=None, legend=alt.Legend(orient="bottom"),
                        scale=alt.Scale(domain=["Menu price", "Average price (estimate)"], range=[GREEN, GREEN_SOFT])),
        tooltip=[alt.Tooltip("dish:N", title="Dish"), alt.Tooltip("kg_label:N", title="Waste"),
                 alt.Tooltip("cost_label:N", title="Cost"), alt.Tooltip("events:Q", title="Events"),
                 alt.Tooltip("price:N", title="Priced at")])
    labels = base.mark_text(align="left", dx=5, color=INK, fontSize=11).encode(
        x="cost:Q", text="kg_label:N")
    return (bars + labels).properties(height=bar_height(len(data))).configure_view(stroke=None)


def daily_chart(table: pd.DataFrame, selected: str | None = None) -> alt.Chart:
    data = table.assign(selected=table["date"] == selected, kg_label=table["kg"].map(core.fmt_kg),
                        cost_label=table["cost"].map(core.fmt_uzs))
    return alt.Chart(data).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X("date:N", title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("kg:Q", title="Waste (kg)", axis=alt.Axis(grid=True, gridColor="#ECEFEA")),
        color=alt.condition("datum.selected", alt.value(GREEN), alt.value(GREEN_SOFT)),
        tooltip=[alt.Tooltip("date:N", title="Day"), alt.Tooltip("kg_label:N", title="Waste"),
                 alt.Tooltip("cost_label:N", title="Cost"), alt.Tooltip("events:Q", title="Events")],
    ).properties(height=260).configure_view(stroke=None)


def hourly_chart(table: pd.DataFrame) -> alt.Chart:
    data = table.assign(hour_label=table["hour"].map(lambda h: f"{h:02d}:00"),
                        kg_label=table["kg"].map(core.fmt_kg))
    return alt.Chart(data).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X("hour_label:N", title="Hour of day", sort=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("kg:Q", title="Waste (kg)", axis=alt.Axis(grid=True, gridColor="#ECEFEA")),
        color=alt.Color("service:N", title=None, legend=alt.Legend(orient="bottom"),
                        scale=alt.Scale(domain=["Lunch", "Dinner", "Outside service hours"],
                                        range=[GREEN, "#4F8A65", "#B9C4BC"])),
        tooltip=[alt.Tooltip("hour_label:N", title="Hour"), alt.Tooltip("service:N", title="Service"),
                 alt.Tooltip("kg_label:N", title="Waste"), alt.Tooltip("events:Q", title="Events")],
    ).properties(height=260).configure_view(stroke=None)


# ---------- pages ----------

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
        decided = "chosen by staff" if row.source == "staff" else "AI"
        column.markdown(
            f'<div class="wl-cap"><b>{esc(row.dish)}</b> · {esc(core.fmt_g(row.grams))} · '
            f'{row.timestamp:%H:%M}<br><span class="muted">{esc(core.fmt_uzs(row.cost))}'
            f'{" (estimate)" if row.price_estimated else ""} · {decided}</span></div>',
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
            sub = f"Latest recorded waste event: {last:%Y-%m-%d %H:%M} ({core.ago(last.to_pydatetime(), now())})"
        else:
            sub = "No waste events recorded in this dataset yet."
        header("Overview", dataset, sub)
        bundle.show_problems()
        if ev.empty:
            bundle.empty_message()
            return
        date = date_picker(ev, key=f"overview-date-{dataset.name}")
        day = ev[ev["date"] == date]
        dishes = core.by_dish(day)

        c1, c2, c3, c4 = st.columns(4)
        kpi(c1, "Food wasted", core.fmt_kg(day["kg"].sum()) if len(day) else "0 kg",
            f"on {date}")
        estimated = int(day["price_estimated"].sum())
        kpi(c2, "Estimated cost", core.fmt_uzs(day["cost"].sum()) if len(day) else core.fmt_uzs(0),
            f"{estimated} event(s) at average price" if estimated else "at menu cost per kg")
        kpi(c3, "Waste events", str(len(day)),
            f"last at {day['timestamp'].max():%H:%M}" if len(day) else "none on this day")
        if len(dishes):
            top = dishes.iloc[0]
            kpi(c4, "Costliest dish", str(top["dish"]), f"{core.fmt_pct(top['share'])} of the day's cost")
        else:
            kpi(c4, "Costliest dish", "—", "no events on this day")

        plan = core.plan_for(ev, bundle.cooked, bundle.menu, date)
        rec = core.top_recommendation(plan)
        if rec:
            days = int(rec["days_used"])
            st.markdown(
                f'<div class="wl-rec"><div class="label">Recommendation · estimate</div>'
                f'<div class="text">Cook about {int(rec["suggested"])} portions of {esc(rec["dish"])} next time, '
                f'not {int(rec["cooked"])}.</div><div class="note">Based on {days} recorded service day'
                f'{"s" if days != 1 else ""}: about {rec["mean_eaten"]:.0f} portions eaten on average, plus a 5% buffer. '
                f'Potential saving about {int(rec["potential_portions"])} portions, '
                f'{esc(core.fmt_uzs(rec["potential_uzs"]))} per service. This is an estimate, not a measured saving.</div></div>',
                unsafe_allow_html=True)
        elif plan["cooked"].notna().any():
            st.markdown('<div class="wl-hint">No reduction suggested: for the dishes entered, cooked portions are '
                        'within the estimate (average eaten + 5%), or more data is needed.</div>',
                        unsafe_allow_html=True)
        else:
            st.markdown('<div class="wl-hint">No recommendation yet. Enter the portions cooked on this date on '
                        'the <b>Preparation</b> page, and WasteLens will estimate how many to cook next time.</div>',
                        unsafe_allow_html=True)

        if day.empty:
            st.info(f"No waste events on {date}. Pick another date above.")
            return
        left, right = st.columns([1.15, 1])
        with left:
            st.subheader("Where the money went")
            st.altair_chart(cost_by_dish_chart(dishes), width="stretch")
        with right:
            st.subheader("Waste per recorded day")
            st.altair_chart(daily_chart(core.by_day(ev), date), width="stretch")
            st.caption("Only days with recorded events are shown.")
        st.subheader("Latest waste events")
        recent_events(bundle, day)

    body()


def page_preparation(dataset: core.Dataset) -> None:
    bundle = Bundle(dataset)
    header("Preparation", dataset,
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
        columns = st.columns(4)
        values = {}
        for i, dish in enumerate(bundle.menu.names):
            current = entered.get(dish)
            values[dish] = columns[i % 4].number_input(
                dish, min_value=0, max_value=100_000, step=1,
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
    st.subheader("Next preparation")
    view = pd.DataFrame({
        "Dish": plan["dish"],
        "Cooked": plan["cooked"],
        "Wasted": plan["wasted_portions"],
        "Eaten (est.)": plan["eaten"],
        "Suggested": plan["suggested"],
        "Saving (portions)": plan["potential_portions"],
        "Saving (est.)": plan["potential_uzs"].map(lambda v: core.fmt_uzs(v) if pd.notna(v) else "—"),
        "Days": plan["days_used"],
        "Status": [s if d else f"{s} · not enough data"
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
    total = plan["potential_uzs"].dropna()
    if len(total) and total.sum() > 0:
        st.markdown(f"**Estimated potential saving if the suggestions are followed: "
                    f"{core.fmt_uzs(total.sum())} per service.** This is an estimate from recorded waste, "
                    "not a measured saving. A measured saving needs waste recorded before and after the change.")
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
    header("Analytics", dataset,
           f"All {len(days)} recorded day(s) in this dataset. Days without any recorded event are left out, "
           "not counted as zero waste." if days else "")
    bundle.show_problems()
    if ev.empty:
        bundle.empty_message()
        return
    dishes = core.by_dish(ev)
    c1, c2, c3, c4 = st.columns(4)
    kpi(c1, "Total waste", core.fmt_kg(ev["kg"].sum()), f"{len(ev)} events")
    kpi(c2, "Estimated cost", core.fmt_uzs(ev["cost"].sum()), f"over {len(days)} recorded day(s)")
    kpi(c3, "Average per day", core.fmt_kg(ev["kg"].sum() / len(days)), core.fmt_uzs(ev["cost"].sum() / len(days)))
    kpi(c4, "Costliest dish", str(dishes.iloc[0]["dish"]), f"{core.fmt_pct(dishes.iloc[0]['share'])} of the cost")

    st.subheader("Largest contributors to the cost")
    st.altair_chart(cost_by_dish_chart(dishes), width="stretch")
    if dishes["price_estimated"].any():
        st.caption("Categories that are not on the menu (plate waste, prep scraps, unsure, old dish names) are "
                   "costed at the average menu price per kg, an estimate.")

    left, right = st.columns(2)
    with left:
        st.subheader("Daily waste")
        st.altair_chart(daily_chart(core.by_day(ev)), width="stretch")
    with right:
        st.subheader("Time of day")
        st.altair_chart(hourly_chart(core.by_hour(ev)), width="stretch")
        services = core.by_service(ev)
        st.caption("Lunch is 11:00–16:00 and dinner 17:00–22:00. " + "  ·  ".join(
            f"{r.service}: {core.fmt_kg(r.kg_per_day)} per day" for r in services.itertuples()))

    st.subheader("Waste per cooked portion")
    per_serving = core.waste_per_serving(ev, bundle.cooked, bundle.menu)
    if per_serving.empty:
        st.markdown('<div class="wl-hint">Shown once cooked portions are entered on the Preparation page for days '
                    'with recorded waste.</div>', unsafe_allow_html=True)
    else:
        st.dataframe(pd.DataFrame({
            "Dish": per_serving["dish"], "Days": per_serving["days"], "Portions cooked": per_serving["cooked"],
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
        st.markdown('<div class="wl-hint">Needs at least two recorded days.</div>', unsafe_allow_html=True)
        return
    a, b = st.columns(2)
    first = a.selectbox("First day", days, index=len(days) - 2, key=f"cmp-a-{dataset.name}")
    second = b.selectbox("Second day", days, index=len(days) - 1, key=f"cmp-b-{dataset.name}")
    table = core.compare_days(ev, first, second)
    st.dataframe(table.rename(columns={"dish": "Dish", first: f"{first} (kg)", second: f"{second} (kg)",
                                       "change": "Change (kg)"}),
                 hide_index=True, width="stretch", column_config={
                     f"{first} (kg)": st.column_config.NumberColumn(format="%.3f"),
                     f"{second} (kg)": st.column_config.NumberColumn(format="%.3f"),
                     "Change (kg)": st.column_config.NumberColumn(format="%+.3f")})


def page_review(dataset: core.Dataset) -> None:
    bundle = Bundle(dataset)
    header("Review", dataset,
           "Check events against their photos. Your values become the reference for accuracy.")
    bundle.show_problems()
    if dataset.synthetic:
        st.warning("DEMO dataset: these events and reviews are synthetic. They say nothing about how the "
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
    labels = {r.id: f"{r.timestamp:%Y-%m-%d %H:%M} · {r.dish} · {core.fmt_g(r.grams)}"
              + (" · reviewed" if r.id in reviewed.index else "") for r in pool.itertuples()}
    event_id = st.selectbox(f"Event ({len(pool)})", list(labels), format_func=labels.get, key=f"rv-id-{dataset.name}")
    row = pool[pool["id"] == event_id].iloc[0]

    left, right = st.columns([1.2, 1])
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
                                     placeholder="Choose the dish")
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
    header("Accuracy", dataset, "Measured only on events a person checked on the Review page.")
    bundle.show_problems()
    if dataset.synthetic:
        st.warning("SYNTHETIC: these figures come from generated demo data and must not be used as evidence of "
                   "how the physical prototype performs.")
    result = core.accuracy(bundle.ev, bundle.reviews)
    n = result["n"]
    if n < core.MIN_REVIEWS:
        st.info(f"Only {n} reviewed event(s). With fewer than {core.MIN_REVIEWS}, these numbers can change a lot "
                "with each new review: report them with the sample size, not as overall accuracy.")
    c1, c2, c3, c4 = st.columns(4)
    kpi(c1, "Reviewed events", str(n), f"of {len(bundle.ev)} recorded")
    if n:
        kpi(c2, "Dish accuracy", core.fmt_pct(result["dish_accuracy"]),
            f"{result['dish_correct']} of {n} exact category matches")
        kpi(c3, "Scale reading accuracy", core.fmt_pct(result["scale_accuracy"]),
            f"{result['scale_correct']} of {n} within max(5 g, 2%)")
        kpi(c4, "Mean reading error", core.fmt_g(result["mae_g"]) if result["mae_g"] is not None else "—",
            f"over {result['mae_n']} AI readings")
    else:
        for column, label in ((c2, "Dish accuracy"), (c3, "Scale reading accuracy"), (c4, "Mean reading error")):
            kpi(column, label, "—", "no reviewed events yet")
        st.markdown('<div class="wl-hint">Review events on the <b>Review</b> page to measure accuracy. '
                    'Events the AI decided on its own are not reviews.</div>', unsafe_allow_html=True)
        return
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
    header("Menu", dataset, f"Cost per kg is the kitchen's estimated cost to make one kg of the cooked dish. "
                            f"Changes are saved only to {where}, for this dataset.")
    bundle.show_problems()
    if menu.source == dataset.menu:
        st.caption(f"Loaded from {where}.")
    else:
        st.caption(f"No saved menu for this dataset yet: showing the dishes.json template. Saving creates {where}.")
    table = menu.table.reset_index()[["name", "grams_per_portion", "price_per_kg"]]
    with st.form(f"menu-{dataset.name}"):
        edited = st.data_editor(table, num_rows="dynamic", hide_index=True, width="stretch",
                                key=f"menu-editor-{dataset.name}", column_config={
                                    "name": st.column_config.TextColumn("Dish", required=True, max_chars=60),
                                    "grams_per_portion": st.column_config.NumberColumn(
                                        "Grams per portion", min_value=1, max_value=5000, step=1, format="%d"),
                                    "price_per_kg": st.column_config.NumberColumn(
                                        "Estimated cost per kg (UZS)", min_value=0, max_value=10_000_000, step=500,
                                        format="localized")})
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

st.sidebar.markdown(f'<div style="font-size:1.35rem;font-weight:750;color:{GREEN};margin-bottom:.1rem">WasteLens</div>'
                    f'<div style="font-size:.82rem;color:{MUTED};margin-bottom:1rem">Food-waste feedback loop for '
                    'catering kitchens</div>', unsafe_allow_html=True)
selected = choose_dataset()
page = choose_page()
if selected.legacy_log.exists():
    st.sidebar.caption("The old data/waste_log.csv mixes sample and real events, so it is not used. "
                       "Data is read only from data/live/ or data/demo/.")
st.sidebar.caption("Observe waste → quantify it → find costly patterns → adjust preparation → measure again.")

{"Overview": page_overview, "Preparation": page_preparation, "Analytics": page_analytics,
 "Review": page_review, "Accuracy": page_accuracy, "Menu": page_menu}[page](selected)
