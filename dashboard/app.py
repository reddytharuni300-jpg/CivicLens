import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, inspect, text
from sklearn.cluster import KMeans

# =========================================================
# CIVICLENS - INTEGRATED ADMIN DASHBOARD
# Legacy complaint analytics + citizen portal + GHMC data
# =========================================================

st.set_page_config(
    page_title="CivicLens | Admin Dashboard",
    page_icon="🏙️",
    layout="wide",
    initial_sidebar_state="expanded",
)

BASE_DIR = Path(__file__).resolve().parent.parent
DATASET_DIR = BASE_DIR / "datasets"
UPLOAD_DIR = BASE_DIR / "uploads"
load_dotenv(BASE_DIR / ".env", override=True)

st.markdown(
    """
    <style>
    .stApp { background: #f5f8fc; }
    h1 { color: #17365d; font-weight: 800; }
    h2, h3 { color: #24476b; }
    div[data-testid="stMetric"] {
        background: white; padding: 15px; border-radius: 12px;
        border: 1px solid #e3eaf2;
    }
    section[data-testid="stSidebar"] { background: #edf2f8; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_engine():
    required = ["DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME"]
    missing = [key for key in required if os.getenv(key) is None]
    if missing:
        raise ValueError("Missing .env settings: " + ", ".join(missing))

    url = URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME"),
    )
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=60)
def load_legacy_complaints():
    query = text("""
        SELECT unique_key, created_date, closed_date, complaint_type,
               borough, incident_zip, latitude, longitude, status,
               resolution_hours, resolution_status
        FROM complaints
    """)
    with get_engine().connect() as conn:
        return pd.read_sql(query, conn)


@st.cache_data(ttl=30)
def load_citizen_complaints():
    engine = get_engine()
    inspector = inspect(engine)
    if not inspector.has_table("citizen_complaints"):
        return pd.DataFrame()

    with engine.connect() as conn:
        return pd.read_sql(
            text("""
                SELECT complaint_id, citizen_name, complaint_type,
                       description, photo_path, address, latitude,
                       longitude, status, ai_category, ai_severity,
                       ai_confidence, priority_score, department,
                       created_at
                FROM citizen_complaints
                ORDER BY created_at DESC
            """),
            conn,
        )


@st.cache_data(ttl=86400)
def load_ghmc_wards():
    path = DATASET_DIR / "ghmc_ward_dataset.csv"
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def safe_numeric(series):
    return pd.to_numeric(series, errors="coerce")


def metric_row(data, total_col, resolved_col=None):
    total = len(data)
    st.metric(total_col, f"{total:,}")
    if resolved_col:
        resolved = (
            data[resolved_col].astype(str).str.strip().str.lower()
            .isin(["resolved", "closed"])
            .sum()
        )
        st.metric("Resolved", f"{resolved:,}")


# ---------------------------- Header ----------------------------
st.title("🏙️ CivicLens")
st.markdown("### Smart City Complaint & Resolution Analytics")
st.caption(
    "Integrated municipal analytics, citizen-submitted complaints, "
    "AI-assisted classification and Hyderabad civic reference data."
)

try:
    engine = get_engine()
    legacy = load_legacy_complaints()
    citizen = load_citizen_complaints()
    wards = load_ghmc_wards()
except Exception as exc:
    st.error(f"Unable to load dashboard data: {exc}")
    st.stop()

# ---------------------- Legacy data preparation ------------------
if not legacy.empty:
    for col in ["created_date", "closed_date"]:
        legacy[col] = pd.to_datetime(legacy[col], errors="coerce")
    for col in ["latitude", "longitude", "resolution_hours"]:
        legacy[col] = safe_numeric(legacy[col])
    for col in ["complaint_type", "borough", "status", "resolution_status"]:
        legacy[col] = legacy[col].fillna("Unknown").astype(str).str.strip()

# ---------------------- Citizen data preparation ----------------
if not citizen.empty:
    citizen["created_at"] = pd.to_datetime(citizen["created_at"], errors="coerce")
    for col in ["latitude", "longitude", "priority_score", "ai_confidence"]:
        citizen[col] = safe_numeric(citizen[col])
    for col in [
        "complaint_type", "address", "status", "ai_category",
        "department", "description", "photo_path", "complaint_id"
    ]:
        citizen[col] = citizen[col].fillna("Unknown").astype(str).str.strip()

# ------------------------------ Sidebar ---------------------------
st.sidebar.title("🔎 Dashboard Filters")
st.sidebar.caption("Filters apply to the legacy analytics dataset.")

if not legacy.empty:
    categories = sorted(legacy["complaint_type"].unique().tolist())
    areas = sorted(legacy["borough"].unique().tolist())
    chosen_categories = st.sidebar.multiselect(
        "Complaint category", categories, default=categories
    )
    chosen_areas = st.sidebar.multiselect(
        "Area / borough", areas, default=areas
    )
    valid_dates = legacy["created_date"].dropna()
    if not valid_dates.empty:
        min_date, max_date = valid_dates.min().date(), valid_dates.max().date()
        selected_dates = st.sidebar.date_input(
            "Date range", value=(min_date, max_date), format="DD/MM/YYYY"
        )
    else:
        selected_dates = ()
    filtered = legacy[
        legacy["complaint_type"].isin(chosen_categories)
        & legacy["borough"].isin(chosen_areas)
    ].copy()
    if isinstance(selected_dates, (tuple, list)) and len(selected_dates) == 2:
        start_date, end_date = selected_dates
        filtered = filtered[
            filtered["created_date"].notna()
            & filtered["created_date"].dt.date.between(start_date, end_date)
        ]
else:
    filtered = pd.DataFrame()
    st.sidebar.info("Legacy complaints table is empty.")

st.sidebar.divider()
st.sidebar.metric("Citizen submissions", f"{len(citizen):,}")
st.sidebar.metric("GHMC ward records", f"{len(wards):,}")

# --------------------------- Overview -----------------------------
st.header("📊 Overall Overview")
a, b, c, d = st.columns(4)
a.metric("Legacy complaints", f"{len(filtered):,}")

if not filtered.empty:
    resolved_legacy = filtered["resolution_status"].str.lower().isin(
        ["resolved", "closed"]
    ).sum()
    pending_legacy = filtered["resolution_status"].str.lower().eq("pending").sum()
    resolution_rate = resolved_legacy / len(filtered) * 100
    b.metric("Legacy resolved", f"{resolved_legacy:,}")
    c.metric("Legacy pending", f"{pending_legacy:,}")
    d.metric("Legacy resolution rate", f"{resolution_rate:.1f}%")
else:
    b.metric("Legacy resolved", "0")
    c.metric("Legacy pending", "0")
    d.metric("Legacy resolution rate", "0.0%")

e, f, g, h = st.columns(4)
e.metric("Citizen complaints", f"{len(citizen):,}")
if not citizen.empty:
    citizen_resolved = citizen["status"].str.lower().isin(
        ["resolved", "closed"]
    ).sum()
    citizen_pending = len(citizen) - citizen_resolved
    f.metric("Citizen resolved", f"{citizen_resolved:,}")
    g.metric("Citizen open", f"{citizen_pending:,}")
    avg_priority = citizen["priority_score"].dropna().mean()
    h.metric(
        "Average citizen priority",
        f"{avg_priority:.1f}/100" if pd.notna(avg_priority) else "N/A",
    )
else:
    f.metric("Citizen resolved", "0")
    g.metric("Citizen open", "0")
    h.metric("Average citizen priority", "N/A")

st.divider()

# --------------------- Legacy complaint analytics ----------------
st.header("📈 Existing Complaint Dataset Analytics")
if filtered.empty:
    st.info("No legacy complaint records match the selected filters.")
else:
    left, right = st.columns(2)
    with left:
        cat = filtered.groupby("complaint_type").size().reset_index(name="count")
        st.plotly_chart(
            px.bar(cat.sort_values("count", ascending=False),
                   x="complaint_type", y="count", color="count",
                   title="Complaints by Category", color_continuous_scale="Blues"),
            use_container_width=True,
        )
    with right:
        area = filtered.groupby("borough").size().reset_index(name="count")
        st.plotly_chart(
            px.bar(area.sort_values("count", ascending=False),
                   x="borough", y="count", color="count",
                   title="Complaints by Area", color_continuous_scale="Teal"),
            use_container_width=True,
        )

    status_counts = filtered.groupby("resolution_status").size().reset_index(name="count")
    st.plotly_chart(
        px.pie(status_counts, names="resolution_status", values="count",
               hole=0.48, title="Legacy Complaint Resolution Status"),
        use_container_width=True,
    )

    dated = filtered.dropna(subset=["created_date"]).copy()
    if not dated.empty:
        dated["month"] = dated["created_date"].dt.to_period("M").astype(str)
        monthly = dated.groupby("month").size().reset_index(name="complaints")
        st.plotly_chart(
            px.line(monthly, x="month", y="complaints", markers=True,
                    title="Monthly Complaint Trend"),
            use_container_width=True,
        )

    st.subheader("🚨 Area-level Civic Priority (legacy dataset)")
    p = filtered.groupby("borough").agg(
        complaint_count=("unique_key", "count"),
        pending_count=("resolution_status",
                       lambda x: x.str.lower().eq("pending").sum()),
        mean_resolution_hours=("resolution_hours", "mean"),
    ).reset_index()
    p["pending_pct"] = (
        p["pending_count"] / p["complaint_count"].replace(0, pd.NA) * 100
    ).fillna(0)

    def norm(s):
        lo, hi = s.min(), s.max()
        return (s - lo) / (hi - lo) if hi != lo else pd.Series(0.0, index=s.index)

    p["score"] = (
        norm(p["complaint_count"]) * 40
        + (p["pending_pct"] / 100) * 35
        + norm(p["mean_resolution_hours"].fillna(0)) * 25
    )
    p["priority"] = pd.cut(
        p["score"], bins=[-1, 40, 70, 100],
        labels=["Low", "Medium", "High"]
    ).astype(str)
    st.dataframe(p.sort_values("score", ascending=False),
                 use_container_width=True, hide_index=True)

    # Geographic clustering of legacy records
    geo = filtered.dropna(subset=["latitude", "longitude"]).copy()
    geo = geo[
        geo["latitude"].between(-90, 90)
        & geo["longitude"].between(-180, 180)
        & (geo["latitude"] != 0)
        & (geo["longitude"] != 0)
    ]
    if len(geo) >= 2:
        st.subheader("🗺️ Legacy Complaint Geographic Hotspots")
        k = min(5, len(geo))
        geo["cluster"] = KMeans(
            n_clusters=k, random_state=42, n_init=10
        ).fit_predict(geo[["latitude", "longitude"]])
        st.plotly_chart(
            px.scatter_map(
                geo, lat="latitude", lon="longitude", color="cluster",
                hover_name="complaint_type",
                hover_data=["borough", "resolution_status"],
                map_style="open-street-map", zoom=9, height=550,
                title="Geographic Complaint Clusters",
            ),
            use_container_width=True,
        )

st.divider()

# ----------------------- Citizen complaint centre ----------------
st.header("📷 Citizen-Reported Complaints")
st.caption(
    "Live records submitted through dashboard/citizen_portal.py. "
    "AI similarity scores are model outputs, not verified probabilities."
)

if citizen.empty:
    st.info(
        "No citizen submissions found yet. Submit a test complaint through "
        "the Citizen Portal to populate this section."
    )
else:
    # Citizen filters
    cc1, cc2, cc3 = st.columns(3)
    with cc1:
        citizen_statuses = sorted(citizen["status"].unique().tolist())
        chosen_status = st.multiselect(
            "Citizen complaint status", citizen_statuses,
            default=citizen_statuses, key="cit_status"
        )
    with cc2:
        citizen_categories = sorted(
            citizen["ai_category"].replace("", "Unknown").unique().tolist()
        )
        chosen_ai = st.multiselect(
            "AI category", citizen_categories,
            default=citizen_categories, key="cit_ai"
        )
    with cc3:
        departments = sorted(citizen["department"].unique().tolist())
        chosen_dept = st.multiselect(
            "Department", departments, default=departments, key="cit_dept"
        )

    citizen_view = citizen[
        citizen["status"].isin(chosen_status)
        & citizen["ai_category"].isin(chosen_ai)
        & citizen["department"].isin(chosen_dept)
    ].copy()

    if not citizen_view.empty:
        citizen_view = citizen_view.sort_values(
            "priority_score", ascending=False, na_position="last"
        )

        display_cols = [
            "complaint_id", "created_at", "complaint_type",
            "ai_category", "department", "address", "status",
            "priority_score", "ai_confidence"
        ]
        st.dataframe(
            citizen_view[display_cols],
            use_container_width=True,
            hide_index=True,
        )

        st.subheader("🚦 Citizen Complaint Priority")
        priority_chart = citizen_view.copy()
        priority_chart["priority_score"] = priority_chart[
            "priority_score"
        ].fillna(0)
        st.plotly_chart(
            px.bar(
                priority_chart.head(20),
                x="complaint_id", y="priority_score",
                color="department", title="Highest-priority citizen reports",
                range_y=[0, 100],
            ),
            use_container_width=True,
        )

        st.subheader("🧾 Complaint Details and Photographs")
        complaint_options = citizen_view["complaint_id"].tolist()
        selected_id = st.selectbox(
            "Select complaint reference", complaint_options
        )
        selected = citizen_view[
            citizen_view["complaint_id"] == selected_id
        ].iloc[0]

        detail_left, detail_right = st.columns([1, 1])
        with detail_left:
            st.write(f"**Reference:** {selected['complaint_id']}")
            st.write(f"**Citizen:** {selected['citizen_name']}")
            st.write(f"**Reported issue:** {selected['complaint_type']}")
            st.write(f"**AI category:** {selected['ai_category']}")
            st.write(f"**Department:** {selected['department']}")
            st.write(f"**Address:** {selected['address']}")
            st.write(f"**Description:** {selected['description']}")
        with detail_right:
            st.metric(
                "Priority score",
                f"{selected['priority_score']:.0f}/100"
                if pd.notna(selected["priority_score"]) else "N/A",
            )
            st.metric(
                "AI similarity",
                f"{selected['ai_confidence'] * 100:.1f}%"
                if pd.notna(selected["ai_confidence"]) else "Unavailable",
            )
            raw_path = Path(str(selected["photo_path"]))
            candidates = [
                raw_path if raw_path.is_absolute() else BASE_DIR / raw_path,
                UPLOAD_DIR / raw_path.name,
            ]
            photo = next((p for p in candidates if p.exists()), None)
            if photo:
                st.image(str(photo), caption="Citizen-uploaded photograph",
                         use_container_width=True)
            else:
                st.warning("Photo file not found at the stored path.")

        # Citizen-submission map
        citizen_geo = citizen_view.dropna(
            subset=["latitude", "longitude"]
        ).copy()
        citizen_geo = citizen_geo[
            citizen_geo["latitude"].between(-90, 90)
            & citizen_geo["longitude"].between(-180, 180)
            & (citizen_geo["latitude"] != 0)
            & (citizen_geo["longitude"] != 0)
        ]
        if not citizen_geo.empty:
            st.subheader("📍 Citizen Complaint Map")
            st.plotly_chart(
                px.scatter_map(
                    citizen_geo, lat="latitude", lon="longitude",
                    color="department", hover_name="complaint_id",
                    hover_data=["ai_category", "address", "status",
                                "priority_score"],
                    map_style="open-street-map", zoom=10, height=500,
                ),
                use_container_width=True,
            )
    else:
        st.info("No citizen complaints match the selected filters.")

    st.download_button(
        "⬇️ Download Citizen Complaints CSV",
        data=citizen.to_csv(index=False).encode("utf-8"),
        file_name="CivicLens_Citizen_Complaints.csv",
        mime="text/csv",
    )

st.divider()

# ------------------------- GHMC Indian dataset -------------------
st.header("🇮🇳 Hyderabad GHMC Ward Dataset")
if wards.empty:
    st.info(
        "GHMC ward CSV not found. Run "
        "`streamlit run dashboard/indian_datasets.py` first to fetch it."
    )
else:
    wc1, wc2, wc3 = st.columns(3)
    wc1.metric("Ward records", f"{len(wards):,}")
    wc2.metric("Zones", str(wards["zone"].nunique()) if "zone" in wards else "N/A")
    wc3.metric("Circles", str(wards["circle"].nunique()) if "circle" in wards else "N/A")

    if "zone" in wards:
        zone_values = sorted(wards["zone"].dropna().astype(str).unique())
        selected_zone = st.multiselect(
            "Filter GHMC zone", zone_values, default=zone_values,
            key="ghmc_zone_filter"
        )
        ward_view = wards[wards["zone"].astype(str).isin(selected_zone)]
    else:
        ward_view = wards

    st.dataframe(ward_view, use_container_width=True, hide_index=True)

    lat_col = "lat" if "lat" in ward_view.columns else None
    lon_col = "long" if "long" in ward_view.columns else None
    if lat_col and lon_col:
        ward_map = ward_view.copy()
        ward_map[lat_col] = pd.to_numeric(ward_map[lat_col], errors="coerce")
        ward_map[lon_col] = pd.to_numeric(ward_map[lon_col], errors="coerce")
        ward_map = ward_map.dropna(subset=[lat_col, lon_col])
        if not ward_map.empty:
            st.subheader("GHMC Ward Reference Map")
            st.map(
                ward_map.rename(
                    columns={lat_col: "latitude", lon_col: "longitude"}
                )[["latitude", "longitude"]],
                zoom=9,
            )

    st.download_button(
        "⬇️ Download GHMC Ward CSV",
        data=wards.to_csv(index=False).encode("utf-8"),
        file_name="ghmc_ward_dataset.csv",
        mime="text/csv",
    )

# ------------------------------- Footer ---------------------------
st.divider()
st.markdown(
    """
    <div style="text-align:center;color:#718096;">
        <b>CivicLens</b> | Smart City Complaint & Resolution Analytics<br>
        Python · Streamlit · MySQL · Pandas · Plotly · Scikit-learn
    </div>
    """,
    unsafe_allow_html=True,
)
