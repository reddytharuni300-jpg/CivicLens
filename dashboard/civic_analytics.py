
import os
from pathlib import Path

import streamlit as st
import pandas as pd

from dotenv import load_dotenv
from sqlalchemy import create_engine, URL, text


# ==========================================
# 1. PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="CivicLens | Civic Analytics",
    page_icon="📊",
    layout="wide"
)

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


# ==========================================
# 2. DATABASE CONNECTION
# ==========================================

@st.cache_resource
def get_engine():

    database_url = URL.create(
        drivername="mysql+pymysql",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME")
    )

    return create_engine(
        database_url,
        pool_pre_ping=True
    )


# ==========================================
# 3. LOAD COMPLAINT DATA
# ==========================================

@st.cache_data(ttl=30)
def load_analytics_data():

    query = text("""
        SELECT
            complaint_id,
            complaint_type,
            ai_category,
            department,
            status,
            priority_score,
            address,
            latitude,
            longitude,
            created_at,
            resolved_at
        FROM citizen_complaints
        ORDER BY created_at DESC
    """)

    with get_engine().connect() as connection:
        df = pd.read_sql(query, connection)

    if not df.empty:

        df["created_at"] = pd.to_datetime(
            df["created_at"],
            errors="coerce"
        )

        df["resolved_at"] = pd.to_datetime(
            df["resolved_at"],
            errors="coerce"
        )

        df["priority_score"] = pd.to_numeric(
            df["priority_score"],
            errors="coerce"
        ).fillna(0)

        df["latitude"] = pd.to_numeric(
            df["latitude"],
            errors="coerce"
        )

        df["longitude"] = pd.to_numeric(
            df["longitude"],
            errors="coerce"
        )

    return df


# ==========================================
# 4. DASHBOARD HEADER
# ==========================================

st.title("📊 CivicLens - Civic Analytics")

st.write(
    "Analyze citizen complaints, identify problem areas, "
    "and monitor municipal department performance."
)

st.divider()


# ==========================================
# 5. FETCH DATA
# ==========================================

try:
    df = load_analytics_data()

except Exception as e:
    st.error(f"Unable to load analytics data: {e}")
    st.stop()


if df.empty:
    st.info(
        "No complaints available yet. Submit complaints "
        "through the Citizen Portal to generate analytics."
    )
    st.stop()


# ==========================================
# 6. FILTERS
# ==========================================

st.subheader("Filter Complaints")

col1, col2, col3 = st.columns(3)

with col1:

    categories = sorted(
        df["ai_category"].dropna().unique().tolist()
    )

    selected_category = st.selectbox(
        "Issue Category",
        ["All"] + categories
    )

with col2:

    departments = sorted(
        df["department"].dropna().unique().tolist()
    )

    selected_department = st.selectbox(
        "Department",
        ["All"] + departments
    )

with col3:

    statuses = sorted(
        df["status"].dropna().unique().tolist()
    )

    selected_status = st.selectbox(
        "Complaint Status",
        ["All"] + statuses
    )


filtered_df = df.copy()

if selected_category != "All":
    filtered_df = filtered_df[
        filtered_df["ai_category"] == selected_category
    ]

if selected_department != "All":
    filtered_df = filtered_df[
        filtered_df["department"] == selected_department
    ]

if selected_status != "All":
    filtered_df = filtered_df[
        filtered_df["status"] == selected_status
    ]


if filtered_df.empty:
    st.warning("No complaints match the selected filters.")
    st.stop()


st.divider()


# ==========================================
# 7. KEY PERFORMANCE INDICATORS
# ==========================================

st.subheader("Overall Performance")

total_complaints = len(filtered_df)

resolved = (
    filtered_df["status"].str.lower() == "resolved"
).sum()

pending = (
    filtered_df["status"].str.lower() == "pending"
).sum()

in_progress = (
    filtered_df["status"].str.lower() == "in progress"
).sum()

average_priority = round(
    filtered_df["priority_score"].mean(),
    1
)

col1, col2, col3, col4, col5 = st.columns(5)

col1.metric("Total Complaints", total_complaints)
col2.metric("Resolved", int(resolved))
col3.metric("Pending", int(pending))
col4.metric("In Progress", int(in_progress))
col5.metric("Average Priority", average_priority)


# ==========================================
# 8. CATEGORY ANALYTICS
# ==========================================

st.divider()
st.subheader("Issue Category Analysis")

category_counts = (
    filtered_df["ai_category"]
    .fillna("Unclassified")
    .value_counts()
)

col1, col2 = st.columns(2)

with col1:
    st.write("Complaints by Category")
    st.bar_chart(category_counts)

with col2:
    st.write("Category Distribution")
    st.dataframe(
        category_counts.rename("Complaints"),
        use_container_width=True
    )


# ==========================================
# 9. DEPARTMENT ANALYTICS
# ==========================================

st.divider()
st.subheader("Department Performance")

department_counts = (
    filtered_df["department"]
    .fillna("Unassigned")
    .value_counts()
)

col1, col2 = st.columns(2)

with col1:
    st.write("Department Workload")
    st.bar_chart(department_counts)

with col2:

    department_summary = (
        filtered_df
        .assign(
            department=filtered_df["department"].fillna(
                "Unassigned"
            )
        )
        .groupby("department")
        .agg(
            Total_Complaints=("complaint_id", "count"),
            Average_Priority=("priority_score", "mean")
        )
        .round(1)
        .sort_values(
            "Total_Complaints",
            ascending=False
        )
    )

    st.dataframe(
        department_summary,
        use_container_width=True
    )


# ==========================================
# 10. AREA-WISE ANALYTICS
# ==========================================

st.divider()
st.subheader("Area-wise Complaint Analysis")

location_counts = (
    filtered_df["address"]
    .fillna("Address not provided")
    .replace("", "Address not provided")
    .value_counts()
    .head(10)
)

st.write("Top 10 Reported Addresses")
st.bar_chart(location_counts)


# ==========================================
# 11. INTERACTIVE COMPLAINT MAP
# ==========================================

st.divider()
st.subheader("🗺️ Civic Complaint Hotspot Map")

st.write(
    "Visualize reported civic issues using the GPS "
    "coordinates submitted by citizens."
)

map_df = filtered_df[
    ["latitude", "longitude"]
].dropna().copy()

# Remove invalid geographic coordinates
map_df = map_df[
    map_df["latitude"].between(-90, 90)
    & map_df["longitude"].between(-180, 180)
]

if not map_df.empty:

    st.map(
        map_df,
        latitude="latitude",
        longitude="longitude",
        size=12
    )

    st.success(
        f"{len(map_df)} complaint locations displayed on the map."
    )

else:

    st.warning(
        "No valid GPS coordinates are available for the "
        "selected complaints. Submit complaints with GPS "
        "location enabled to populate this map."
    )


# ==========================================
# 12. PRIORITY ANALYTICS
# ==========================================

st.divider()
st.subheader("Complaint Priority Analysis")

priority_distribution = pd.cut(
    filtered_df["priority_score"],
    bins=[-1, 44, 64, 79, 100],
    labels=["Low", "Medium", "High", "Critical"]
).value_counts().reindex(
    ["Critical", "High", "Medium", "Low"],
    fill_value=0
)

st.bar_chart(priority_distribution)


# ==========================================
# 13. COMPLAINT TREND ANALYSIS
# ==========================================

st.divider()
st.subheader("Complaint Trends Over Time")

date_df = filtered_df.dropna(
    subset=["created_at"]
).copy()

if not date_df.empty:

    date_df["Date"] = date_df["created_at"].dt.date

    daily_complaints = (
        date_df.groupby("Date")
        .size()
        .rename("Complaints")
    )

    st.line_chart(daily_complaints)

else:
    st.info("No valid complaint dates available.")


# ==========================================
# 14. COMPLAINT RECORDS
# ==========================================

st.divider()
st.subheader("Complaint Records")

display_columns = [
    "complaint_id",
    "ai_category",
    "department",
    "status",
    "priority_score",
    "address",
    "created_at"
]

st.dataframe(
    filtered_df[display_columns],
    use_container_width=True,
    hide_index=True
)


# ==========================================
# 15. DOWNLOAD ANALYTICS
# ==========================================

csv_data = filtered_df.to_csv(
    index=False
).encode("utf-8")

st.download_button(
    label="Download Analytics CSV",
    data=csv_data,
    file_name="civiclens_analytics.csv",
    mime="text/csv"
)


# ==========================================
# 16. REFRESH DASHBOARD
# ==========================================

st.divider()

if st.button("🔄 Refresh Analytics"):

    load_analytics_data.clear()
    st.rerun()


st.caption(
    "CivicLens | Smart Civic Issue Detection "
    "& Resolution Analytics"
)
