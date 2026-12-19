"""File-based WasteLens kitchen dashboard."""
import base64
import json
import math
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from filelock import FileLock

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MENU = ROOT / "dishes.json"
TZ = timezone(timedelta(hours=5))
LOG = "id time dish grams reading_g prev_reading_g ai_dish ai_reading_g confidence source display_text photo".split()
COOKED = ["date", "dish", "portions"]
REVIEW = ["id", "true_dish", "true_reading_g", "checked_at"]
EXTRAS = ["plate waste (mixed)", "prep scraps", "unsure"]


def read_csv(name, columns):
    path = DATA / name
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame(columns=columns)
    return pd.read_csv(path, dtype=str, keep_default_na=False)[columns]


def atomic_write(path, contents):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
    try:
        temp.write_bytes(contents.encode("utf-8"))
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def upsert(name, columns, keys, rows):
    DATA.mkdir(exist_ok=True)
    with FileLock(DATA / (name + ".lock")):
        existing = read_csv(name, columns)
        updated = pd.concat([existing, pd.DataFrame(rows, columns=columns)])
        atomic_write(DATA / name, updated.drop_duplicates(keys, keep="last").to_csv(index=False))


def money(amount):
    return f"{amount:,.0f}".replace(",", " ") + " so‘m"


def photo_path(row):
    name = row.photo or f"{row.id}.jpg"
    if Path(name).name != name or "\\" in name or ":" in name or not name.lower().endswith(".jpg"):
        return None
    folder = DATA / "photos"
    path = (folder / name).resolve()
    return path if path.parent == folder.resolve() and path.is_file() else None


def today_page(day, log):
    kg, cost, throws = st.columns(3)
    kg.metric("Waste", f"{day.kg.sum():,.2f} kg")
    cost.metric("Estimated cost", money(day.cost.sum()))
    throws.metric("Throws", len(day))
    if not day.empty:
        totals = day.groupby("dish", as_index=False).kg.sum()
        chart = alt.Chart(totals).mark_bar(color="#327457").encode(
            x=alt.X("kg:Q", title="Kilograms"), y=alt.Y("dish:N", sort="-x", title=None),
            tooltip=["dish", alt.Tooltip("kg", format=".2f")])
        st.subheader("Waste by dish")
        st.altair_chart(chart)
        st.subheader("Latest throws")
        recent = day.nlargest(10, "timestamp").copy()
        def thumbnail(row):
            path = photo_path(row)
            if path:
                from PIL import Image
                from io import BytesIO
                with Image.open(path) as image:
                    image.thumbnail((120, 80))
                    buf = BytesIO()
                    image.convert("RGB").save(buf, "JPEG")
                return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
            return None
        recent["Photo"] = [thumbnail(row) for row in recent.itertuples()]
        st.dataframe(recent[["Photo", "time", "dish", "grams"]], hide_index=True,
                     column_config={"Photo": st.column_config.ImageColumn("Photo")})
    if not log.empty:
        st.subheader("Daily waste")
        st.bar_chart(log.groupby("date").kg.sum().rename("Kilograms"))


def portions(day, log, menu, date):
    cooked = read_csv("cooked.csv", COOKED)
    cooked["portions"] = pd.to_numeric(cooked.portions)
    current = cooked[cooked.date == date].set_index("dish").portions
    with st.form("cook-" + date):
        cols = st.columns(3)
        inputs = {}
        for i, name in enumerate(menu.index):
            inputs[name] = cols[i % 3].number_input(name, 0, value=int(current[name]) if name in current else None,
                                                      step=1, key=f"c-{date}-{name}")
        if st.form_submit_button("Save cooked portions"):
            rows = [[date, name, value] for name, value in inputs.items() if value is not None]
            if rows:
                upsert("cooked.csv", COOKED, ["date", "dish"], rows)
                st.rerun()
    history = cooked[cooked.date <= date].merge(
        log.groupby(["date", "dish"], as_index=False).grams.sum(), on=["date", "dish"], how="left")
    rows = []
    for name, dish in menu.iterrows():
        grams = day.loc[day.dish == name, "grams"].sum()
        wasted = grams / dish.grams_per_portion
        past = history[history.dish == name]
        cooked_now = current.get(name)
        eaten = cooked_now - wasted if cooked_now is not None else None
        suggested = None
        savings = None
        if len(past):
            mean = (past.portions - past.grams.fillna(0) / dish.grams_per_portion).mean()
            suggested = math.ceil(round(mean * 1.05, 12))
            if cooked_now is not None:
                savings = max(0, cooked_now - suggested)
        rows.append({"Dish": name, "Cooked": cooked_now, "Waste (kg)": grams / 1000,
                     "Wasted portions": wasted, "Eaten": eaten, "Days used": len(past),
                     "Suggested": suggested, "Portions saved": savings,
                     "Estimated saving": money(savings * dish.grams_per_portion / 1000 * dish.price_per_kg)
                     if savings is not None else None})
    st.subheader("Next preparation")
    st.caption("Suggested portions use average eaten across recorded cooking days through the selected date, plus 5%, rounded up.")
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    other = day[~day.dish.isin(menu.index)].groupby("dish")[["kg", "cost"]].sum()
    if len(other):
        st.subheader("Other waste")
        st.dataframe(other.assign(cost=other.cost.map(money)))


def check_throws(day, reviews, menu):
    if day.empty:
        return
    ids = day.id.tolist()
    if st.session_state.get("review_id") not in ids:
        st.session_state.review_id = ids[0]
    def advance():
        remaining = [key for key in ids if key not in set(reviews.id)]
        if remaining:
            st.session_state.review_id = remaining[0]
    st.button("Next unchecked", on_click=advance, disabled=day.id.isin(reviews.id).all())
    key = st.selectbox("Throw", ids, key="review_id")
    row = day[day.id == key].iloc[0]
    left, right = st.columns(2)
    path = photo_path(row)
    if path:
        left.image(str(path))
    else:
        left.info("Photo unavailable")
    with right:
        ai = pd.to_numeric(row.ai_reading_g, errors="coerce")
        st.write(f"AI dish: {row.ai_dish or 'Unknown'}")
        st.write(f"AI scale reading: {ai:g} g" if pd.notna(ai) else "AI scale reading unavailable")
        prior = reviews[reviews.id == key]
        dish = prior.iloc[0].true_dish if len(prior) else row.dish
        reading = float(prior.iloc[0].true_reading_g) if len(prior) else None
        options = list(dict.fromkeys([*menu.index, *EXTRAS, row.dish, dish]))
        with st.form("review-" + key):
            truth = st.selectbox("Actual dish", options, index=options.index(dish), key='dish-' + key)
            weight = st.number_input("Actual scale reading (g)", min_value=0., value=reading, key='weight-' + key)
            correct = st.form_submit_button("Correct", disabled=pd.isna(ai) or not row.ai_dish)
            save = st.form_submit_button("Save review")
        if correct or save:
            if correct:
                truth, weight = row.ai_dish, ai
            if weight is None:
                st.warning("Enter the scale reading to save this review.")
            else:
                upsert("review.csv", REVIEW, ["id"], [[key, truth, weight, datetime.now(TZ).isoformat()]])
                st.rerun()
        if len(prior):
            st.caption("Reviewed · " + prior.iloc[0].checked_at)


def accuracy(log, reviews):
    checked = reviews.merge(log, on="id")
    n = len(checked)
    st.metric("Reviewed throws", n)
    if n < 10:
        st.info("not enough checked yet")
    if n:
        ai = pd.to_numeric(checked.ai_reading_g, errors="coerce")
        truth = pd.to_numeric(checked.true_reading_g)
        match = (ai - truth).abs() <= (truth.abs() * .02).clip(lower=5)
        a, b = st.columns(2)
        a.metric("Dish accuracy", f"{100 * checked.ai_dish.eq(checked.true_dish).mean():.1f}%")
        b.metric("Scale accuracy", f"{100 * match.mean():.1f}%")
        st.caption("All reviewed throws. Scale tolerance is 2% or 5 g, whichever is larger. Missing AI readings count as misses.")
        st.subheader("True dish × AI dish")
        st.dataframe(pd.crosstab(checked.true_dish, checked.ai_dish.replace("", "Unknown")))


def edit_menu(document):
    cols = ["name", "grams_per_portion", "price_per_kg"]
    original = pd.DataFrame(document["dishes"])
    with st.form("menu"):
        edited = st.data_editor(original[cols], num_rows="dynamic", hide_index=True)
        if st.form_submit_button("Save menu"):
            names = edited.name.fillna("").str.strip()
            if (edited.empty or not names.all() or names.duplicated().any() or
                    edited.isna().any().any() or (edited.grams_per_portion <= 0).any() or
                    (edited.price_per_kg < 0).any()):
                st.error("Use unique dish names, positive portion weights and nonnegative prices.")
                return
            with FileLock(DATA / "menu.lock"):
                if json.loads(MENU.read_text("utf-8")) != document:
                    st.warning("Menu changed. Reload before saving.")
                    return
                edited["name"] = names
                dishes = []
                for index, values in zip(edited.index, edited.to_dict("records")):
                    previous = document["dishes"][index] if index in original.index else {}
                    dishes.append({**previous, **values})
                atomic_write(MENU, json.dumps({**document, "dishes": dishes}, ensure_ascii=False, indent=2) + "\n")
            st.success("Menu saved")


st.set_page_config(page_title="WasteLens", layout="wide")
st.sidebar.title("WasteLens")
page = st.sidebar.radio("Kitchen dashboard", ["Today", "Portions", "Check throws", "Accuracy", "Menu"])
live = st.sidebar.toggle("Refresh every 5 seconds")


@st.fragment(run_every=5 if live else None)
def render():
    DATA.mkdir(exist_ok=True)
    document = json.loads(MENU.read_text("utf-8"))
    menu = pd.DataFrame(document["dishes"]).set_index("name")
    log = read_csv("waste_log.csv", LOG)
    log["timestamp"] = pd.to_datetime(log.time, errors="coerce")
    log["grams"] = pd.to_numeric(log.grams, errors="coerce")
    log = log.dropna(subset=["timestamp", "grams"]).copy()
    log["date"] = log.timestamp.dt.strftime("%Y-%m-%d")
    log["kg"] = log.grams / 1000
    prices = menu.price_per_kg
    log["cost"] = log.kg * log.dish.map(prices).fillna(prices.mean())
    today = datetime.now(TZ).date()
    default = today if log.empty or today.isoformat() in set(log.date) else log.timestamp.max().date()
    st.title(page)
    if page in ("Today", "Portions", "Check throws"):
        date = st.date_input("Service date", default).isoformat()
        day = log[log.date == date]
        if day.empty:
            st.info("No throws recorded for this day. Start capture or run python make_sample_data.py in a demo checkout.")
    if page == "Today":
        today_page(day, log)
    elif page == "Portions":
        portions(day, log, menu, date)
    elif page == "Menu":
        edit_menu(document)
    else:
        reviews = read_csv("review.csv", REVIEW)
        if page == "Check throws":
            check_throws(day, reviews, menu)
        else:
            accuracy(log, reviews)


render()
