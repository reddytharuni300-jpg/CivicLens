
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
    page_title="CivicLens | City Analytics",
    page_icon="📊",
    layout="wide"
)

st.title("📊 CivicLens – City Analytics")
st.caption(
    "Data-driven insights for smarter municipal governance"
)


# ==========================================
# 2. DATABASE CONNECTION
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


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
def load_data():

    query = text("""
        SELECT
            complaint_id,
            complaint_type,
            address,
            ai_category,
            status,
            department,
            priority_score,
            created_at,
            resolved_at
        FROM citizen_complaints
        ORDER BY created_at DESC
    """)

    engine = get_engine()

    with engine.connect() as connection:
        df = pd.read_sql(query, connection)

    return df


# ==========================================
# 4. LOAD DATA SAFELY
# ==========================================

try:
    df = load_data()

except Exception as e:

    st.error(
        "Unable to load complaint data. "
        "Check your MySQL connection and database table."
    )

    st.exception(e)
    st.stop()


if df.empty:

    st.info(
        "No complaints available yet. "
        "Submit complaints through the Citizen Portal "
        "to populate this dashboard."
    )

    st.stop()


# ==========================================
# 5. DATA CLEANING
# ==========================================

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

df["ai_category"] = df["ai_category"].fillna(
    df["complaint_type"]
).fillna("Other")

df["department"] = df["department"].fillna("Unassigned")

df["status"] = df["status"].fillna("Unknown")

df["address"] = df["address"].fillna("Unknown Area")

df["is_resolved"] = (
    df["status"].str.lower().isin(["resolved", "closed"])
)


# ==========================================
# 6. SIDEBAR FILTERS
# ==========================================

st.sidebar.header("Analytics Filters")

categories = ["All"] + sorted(
    df["ai_category"].dropna().unique().tolist()
)

selected_category = st.sidebar.selectbox(
    "Issue Category",
    categories
)

departments = ["All"] + sorted(
    df["department"].dropna().unique().tolist()
)

selected_department = st.sidebar.selectbox(
    "Department",
    departments
)

statuses = ["All"] + sorted(
    df["status"].dropna().unique().tolist()
)

selected_status = st.sidebar.selectbox(
    "Complaint Status",
    statuses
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


# ==========================================
# 7. KEY PERFORMANCE INDICATORS
# ==========================================

total_complaints = len(filtered_df)

resolved_complaints = int(
    filtered_df["is_resolved"].sum()
)

pending_complaints = (
    total_complaints - resolved_complaints
)

critical_complaints = int(
    (filtered_df["priority_score"] >= 80).sum()
)

resolution_rate = (
    resolved_complaints / total_complaints
) * 100 if total_complaints else 0


st.subheader("City Performance Overview")

col1, col2, col3, col4, col5 = st.columns(5)

col1.metric(
    "Total Complaints",
    total_complaints
)

col2.metric(
    "Resolved",
    resolved_complaints
)

col3.metric(
    "Pending",
    pending_complaints
)

col4.metric(
    "Critical Issues",
    critical_complaints
)

col5.metric(
    "Resolution Rate",
    f"{resolution_rate:.1f}%"
)


st.divider()


# ==========================================
# 8. CATEGORY-WISE ANALYSIS
# ==========================================

st.subheader("1. Civic Issues by Category")

category_counts = (
    filtered_df["ai_category"]
    .value_counts()
    .rename_axis("Category")
    .reset_index(name="Complaints")
)

st.bar_chart(
    category_counts.set_index("Category")
)


# ==========================================
# 9. DEPARTMENT-WISE ANALYSIS
# ==========================================

st.subheader("2. Department Performance")

department_counts = (
    filtered_df.groupby("department")
    .size()
    .reset_index(name="Total Complaints")
)

department_resolved = (
    filtered_df[filtered_df["is_resolved"]]
    .groupby("department")
    .size()
    .reset_index(name="Resolved")
)

department_analysis = department_counts.merge(
    department_resolved,
    on="department",
    how="left"
)

department_analysis["Resolved"] = (
    department_analysis["Resolved"].fillna(0)
)

department_analysis["Pending"] = (
    department_analysis["Total Complaints"]
    - department_analysis["Resolved"]
)

st.bar_chart(
    department_analysis.set_index("department")[
        ["Resolved", "Pending"]
    ]
)


# ==========================================
# 10. AREA-WISE CIVIC ISSUES
# ==========================================

st.subheader("3. Area-wise Complaint Analysis")

area_counts = (
    filtered_df.groupby("address")
    .size()
    .reset_index(name="Total Complaints")
    .sort_values(
        "Total Complaints",
        ascending=False
    )
)

st.dataframe(
    area_counts,
    use_container_width=True,
    hide_index=True
)


# ==========================================
# 11. MONTHLY COMPLAINT TRENDS
# ==========================================

st.subheader("4. Monthly Complaint Trends")

monthly_data = filtered_df.dropna(
    subset=["created_at"]
).copy()

if not monthly_data.empty:

    monthly_data["Month"] = (
        monthly_data["created_at"]
        .dt.to_period("M")
        .astype(str)
    )

    monthly_counts = (
        monthly_data.groupby("Month")
        .size()
        .reset_index(name="Complaints")
    )

    st.line_chart(
        monthly_counts.set_index("Month")
    )

else:
    st.info("No valid complaint dates available.")


# ==========================================
# 12. PRIORITY DISTRIBUTION
# ==========================================

st.subheader("5. Complaint Priority Distribution")

def classify_priority(score):

    if score >= 80:
        return "Critical"

    elif score >= 65:
        return "High"

    elif score >= 45:
        return "Medium"

    return "Low"


filtered_df["Priority Level"] = (
    filtered_df["priority_score"]
    .apply(classify_priority)
)

priority_counts = (
    filtered_df["Priority Level"]
    .value_counts()
    .reindex(
        ["Critical", "High", "Medium", "Low"],
        fill_value=0
    )
)

st.bar_chart(priority_counts)


# ==========================================
# 13. COMPLAINT DATA TABLE
# ==========================================

st.subheader("6. Complaint Records")

display_columns = [
    "complaint_id",
    "ai_category",
    "address",
    "department",
    "priority_score",
    "status",
    "created_at"
]

st.dataframe(
    filtered_df[display_columns],
    use_container_width=True,
    hide_index=True
)


# ==========================================
# 14. EXPORT REPORT
# ==========================================

st.subheader("7. Download Analytics Report")

csv_data = filtered_df.to_csv(
    index=False
).encode("utf-8")

st.download_button(
    label="Download Complaint Analytics CSV",
    data=csv_data,
    file_name="civiclens_analytics.csv",
    mime="text/csv"
)


# ==========================================
# 15. FOOTER
# ==========================================

st.divider()

st.caption(
    "CivicLens | Smart Civic Issue Detection "
    "& Resolution Analytics"
)
