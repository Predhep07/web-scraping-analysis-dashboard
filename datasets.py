import io

import pandas as pd
import streamlit as st

from database import db
from modules import data_cleaning as dc
from modules import data_service as ds
from modules import dataset_loader as dl
from utils.helpers import (PROCESSED_DIR, UPLOADED_DIR, fmt_int, save_dataframe, to_csv_bytes, to_excel_bytes, unique_path)
from utils.ui import hero, kpi_row, paged_table, section, show_chart, show_df


def _raw_options() -> dict:
    opts = {}
    for p in ds.uploaded_files():
        opts[f"file: {p.name}"] = ("file", p)
    for s in ds.scraped_sources():
        opts[f"web: {s}"] = ("web", s)
    return opts


def _get_raw(kind, ref) -> pd.DataFrame:
    if kind == "file":
        return ds.load_raw(str(ref), ref.stat().st_mtime)
    sc = ds.load_scraped_latest(db.db_version())
    return sc[sc["source"] == ref].drop(columns=["run_id"], errors="ignore").reset_index(drop=True)


def render(ctx):
    hero("Dataset Management", "Upload, inspect, profile, clean and export datasets - original files are never modified")
    tab_up, tab_ex, tab_cl = st.tabs(["⬆ Upload", "🔍 Explore & profile", "🧹 Clean & export"])
    with tab_up:
        _upload_tab()
    opts = _raw_options()
    with tab_ex:
        _explore_tab(opts)
    with tab_cl:
        _clean_tab(opts)


def _upload_tab():
    st.session_state.setdefault("upl_key", 0)
    if msg := st.session_state.pop("upload_msg", None):
        getattr(st, msg[0])(msg[1])
    files = st.file_uploader("Upload CSV or Excel files", type=["csv", "xlsx", "xls", "xlsm"], accept_multiple_files=True,
                             key=f"uploader_{st.session_state.upl_key}",
                             help="Files are copied into data/uploaded/. Existing files are never overwritten. Excel: first sheet is used.")
    if files and st.button("Save & validate uploaded files", type="primary"):
        saved, errors = [], []
        with st.spinner("Validating and saving..."):
            for f in files:
                data = f.getvalue()
                try:
                    df = dl.load_dataset(io.BytesIO(data), f.name)
                except dl.DatasetError as exc:
                    errors.append(f"**{f.name}** was not saved: {exc}")
                    continue
                path = unique_path(UPLOADED_DIR, f.name)
                path.write_bytes(data)
                saved.append(f"{path.name} ({len(df):,} rows × {df.shape[1]} columns)")
        if errors:
            st.session_state["upload_msg"] = ("error", "\n\n".join(errors) + ("\n\nSaved: " + "; ".join(saved) if saved else ""))
        elif saved:
            st.session_state["upload_msg"] = ("success", "Saved: " + "; ".join(saved))
        st.session_state.upl_key += 1
        st.rerun()
    section("Datasets in the project")
    summary = ds.dataset_summary()
    if summary.empty:
        st.info("No datasets yet - upload a file above.")
    else:
        show_df(summary)


def _explore_tab(opts):
    if not opts:
        st.info("No datasets available.")
        return
    choice = st.selectbox("Dataset", list(opts), key="explore_choice")
    kind, ref = opts[choice]
    try:
        raw = _get_raw(kind, ref)
    except dl.DatasetError as exc:
        st.error(str(exc))
        return
    dup = dl.duplicate_report(raw)
    kpi_row([("Records", fmt_int(len(raw)), "detected automatically"), ("Columns", fmt_int(raw.shape[1]), ""),
             ("Memory", f"{dl.memory_mb(raw):.1f} MB", "in pandas"),
             ("Duplicate rows", fmt_int(dup["full_row_duplicates"]), f"{dup['id_column'] or 'no id column'}: {fmt_int(dup['id_duplicates'])} duplicates",
              "warn" if dup["full_row_duplicates"] or dup["id_duplicates"] else "good")])
    section("Preview")
    paged_table(raw, key="explore_prev", page_size=25)
    section("Column information")
    info = dl.column_info(raw)
    show_df(info)
    section("Missing values")
    miss = info[info["missing"] > 0]
    if miss.empty:
        st.success("No missing values in this dataset.")
    else:
        import plotly.express as px
        fig = px.bar(miss, x="column", y="missing_%", text="missing", color_discrete_sequence=["#2563EB"], title="Missing values by column (%)")
        fig.update_layout(template="plotly_white", height=340)
        show_chart(fig, key="explore_missing")
    section("Duplicates & inconsistent values")
    c1, c2 = st.columns(2)
    c1.metric("Full-row duplicates", f"{dup['full_row_duplicates']:,}")
    c2.metric(f"Duplicate {dup['id_column'] or 'id'} values", f"{dup['id_duplicates']:,}" if dup["id_column"] else "n/a")
    inc = dl.inconsistency_report(raw)
    if inc.empty:
        st.success("No whitespace, blank-string, missing-token or case-variant problems detected in text columns.")
    else:
        show_df(inc)
    if len(opts) > 1:
        section("Common columns between datasets")
        frames = {}
        for label, (k, r) in opts.items():
            try:
                frames[label] = _get_raw(k, r).head(1)
            except dl.DatasetError:
                pass
        common = dl.find_common_columns(frames)
        st.write("Columns present in **all** datasets: " + (", ".join(f"`{c}`" for c in common["all"]) or "none"))
        for pair, cols in common["pairs"].items():
            st.caption(f"{pair}: {', '.join(cols) or 'none'}")


def _clean_tab(opts):
    if not opts:
        st.info("No datasets available.")
        return
    c1, c2, c3 = st.columns([2, 1, 2])
    choice = c1.selectbox("Dataset to clean", list(opts), key="clean_choice")
    dedupe = c2.checkbox("Remove duplicates", value=True)
    strategy = c3.selectbox("Missing values", list(dc.MISSING_STRATEGIES), format_func=lambda k: dc.MISSING_STRATEGIES[k])
    if st.button("Run cleaning", type="primary"):
        kind, ref = opts[choice]
        try:
            raw = _get_raw(kind, ref)
            with st.spinner("Cleaning..."):
                clean, rep = dc.clean_dataframe(raw, source_name=choice.split(": ", 1)[1].rsplit(".", 1)[0] if kind == "file" else ref,
                                                origin="uploaded" if kind == "file" else "scraped",
                                                drop_duplicates=dedupe, missing_strategy=strategy)
            st.session_state["clean_result"] = (choice, clean, rep)
            st.session_state.pop("clean_xlsx", None)
        except Exception as exc:
            st.error(f"Cleaning failed: {type(exc).__name__}: {exc}")
    res = st.session_state.get("clean_result")
    if not res:
        st.caption("The original data stays untouched; cleaning produces a new table you can download or save to data/processed/.")
        return
    name, clean, rep = res
    st.success(f"Cleaned **{name}**: {rep['rows_in']:,} → {rep['rows_out']:,} rows.")
    kpi_row([("Duplicates removed", fmt_int(rep["duplicates_removed"]), f"key: {rep['duplicate_key']}"),
             ("Invalid prices → missing", fmt_int(rep["invalid_price"]), "price ≤ 0"),
             ("Invalid ratings → missing", fmt_int(rep["invalid_rating"]), "outside 0–5"),
             ("Invalid stock → missing", fmt_int(rep["invalid_stock"]), "negative values")])
    kpi_row([("Text cells trimmed", fmt_int(rep["text_trimmed"]), ""), ("Categories normalised", fmt_int(rep["categories_normalized"]), "title case"),
             ("Non-numeric coerced", fmt_int(rep["non_numeric_coerced"]), "unparseable → missing"),
             ("Rows dropped (missing)", fmt_int(rep["rows_dropped_missing"]), "per chosen strategy")])
    for n in rep["notes"]:
        st.info(n)
    with st.expander("Column mapping (original → standardised)"):
        show_df(pd.DataFrame({"original": list(rep["column_mapping"]), "standardised": list(rep["column_mapping"].values())}))
    section("Cleaned preview")
    paged_table(clean, key="clean_prev", page_size=25)
    section("Download / save")
    d1, d2, d3 = st.columns(3)
    stem = name.split(": ", 1)[-1].rsplit(".", 1)[0]
    d1.download_button("⬇ CSV", to_csv_bytes(clean), f"{stem}_cleaned.csv", "text/csv")
    if d2.button("Prepare Excel (.xlsx)"):
        with st.spinner("Building Excel file..."):
            try:
                st.session_state["clean_xlsx"] = to_excel_bytes(clean)
            except Exception as exc:
                st.error(f"Excel export failed: {exc}")
    if st.session_state.get("clean_xlsx"):
        d2.download_button("⬇ Excel", st.session_state["clean_xlsx"], f"{stem}_cleaned.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if d3.button("Save to data/processed/"):
        paths = save_dataframe(clean, PROCESSED_DIR, f"{stem}_cleaned", excel=False)
        st.success(f"Saved {paths['csv'].name}")
