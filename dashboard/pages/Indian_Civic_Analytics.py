
from pathlib import Path

import pandas as pd
import streamlit as st


# =====================================================
# CIVICLENS - ADVANCED INDIAN CIVIC ANALYTICS
# =====================================================

st.set_page_config(
    page_title="CivicLens | Indian Civic Analytics",
    page_icon="🇮🇳",
    layout="wide"
)

BASE_DIR = Path(__file__).resolve().parent.parent.parent

DATASET_PATH = (
    BASE_DIR / "datasets" / "civic_complaints_india.csv"
)


# =====================================================
# PAGE DESIGN
# =====================================================

st.markdown("""
<style>
.stApp {
    background-color: #f4f7fb;
}
h1 {
    color: #17365d;
    font-weight: 800;
}
h2, h3 {
    color: #24476b;
}
div[data-testid="stMetric"] {
    background: white;
    padding: 14px;
    border-radius: 12px;
    border: 1px solid #e2e8f0;
}
</style>
""", unsafe_allow_html=True)


# =====================================================
# DATASET LOADING
# =====================================================

@st.cache_data
def load_dataset(file_path, modified_time):

    for encoding in ["utf-8", "utf-8-sig", "latin1"]:

        try:
            return pd.read_csv(
                file_path,
                encoding=encoding,
                sep=None,
                engine="python",
                on_bad_lines="skip"
            )

        except UnicodeDecodeError:
            continue

    raise ValueError("Unable to decode the CSV file.")


def find_column(columns, keywords):

    for column in columns:

        normalized = (
            str(column)
            .lower()
            .replace("_", " ")
            .strip()
        )

        if any(keyword in normalized for keyword in keywords):
            return column

    return None


def clean_series(series):

    return (
        series.fillna("Unknown")
        .astype(str)
        .str.strip()
        .replace("", "Unknown")
    )


def priority_group(value):

    try:
        score = float(value)
    except (ValueError, TypeError):
        return "Unknown"

    if score >= 80:
        return "Critical"
    elif score >= 65:
        return "High"
    elif score >= 45:
        return "Medium"
    elif score >= 0:
        return "Low"

    return "Unknown"


# =====================================================
# HEADER
# =====================================================

st.title("🇮🇳 Indian Civic Analytics")

st.markdown(
    "### Advanced Historical Civic Complaint Intelligence"
)

st.caption(
    "Analyze historical civic complaints, identify recurring "
    "problems and explore complaint trends across locations."
)

st.divider()


# =====================================================
# LOAD DATASET
# =====================================================

if not DATASET_PATH.exists():

    st.error("Indian civic dataset not found.")

    st.info(
        f"Expected location: {DATASET_PATH}"
    )

    st.stop()


try:

    df = load_dataset(
        str(DATASET_PATH),
        DATASET_PATH.stat().st_mtime
    )

except Exception as error:

    st.error(f"Dataset loading failed: {error}")
    st.stop()


if df.empty:

    st.warning("The dataset contains no records.")
    st.stop()


df.columns = [
    str(column).strip()
    for column in df.columns
]

st.success("Historical Indian civic dataset loaded successfully.")


# =====================================================
# AUTOMATIC COLUMN DETECTION
# =====================================================

columns = list(df.columns)

category_col = find_column(
    columns,
    ["complaint type", "category", "issue type", "complaint category"]
)

status_col = find_column(
    columns,
    ["status", "complaint status"]
)

ward_col = find_column(
    columns,
    ["ward", "zone", "locality", "area", "location"]
)

date_col = find_column(
    columns,
    ["created date", "complaint date", "created at", "date"]
)

department_col = find_column(
    columns,
    ["department", "assigned department"]
)

priority_col = find_column(
    columns,
    ["priority score", "priority"]
)

latitude_col = find_column(
    columns,
    ["latitude", "lat"]
)

longitude_col = find_column(
    columns,
    ["longitude", "long", "lng"]
)


# =====================================================
# PREPARE ANALYTICS DATA
# =====================================================

analytics_df = df.copy()

if date_col:

    analytics_df["_analysis_date"] = pd.to_datetime(
        analytics_df[date_col],
        errors="coerce",
        dayfirst=True
    )

else:

    analytics_df["_analysis_date"] = pd.NaT


if priority_col:

    analytics_df["_priority_score"] = pd.to_numeric(
        analytics_df[priority_col],
        errors="coerce"
    )

    analytics_df["_priority_level"] = (
        analytics_df["_priority_score"]
        .apply(priority_group)
    )


# =====================================================
# SIDEBAR FILTERS
# =====================================================

st.sidebar.header("🔎 Analytics Filters")

filtered_df = analytics_df.copy()

if category_col:

    category_options = sorted(
        clean_series(analytics_df[category_col]).unique()
    )

    selected_categories = st.sidebar.multiselect(
        "Complaint Category",
        category_options,
        default=category_options,
        key="analytics_categories"
    )

    filtered_df = filtered_df[
        clean_series(filtered_df[category_col]).isin(
            selected_categories
        )
    ]


if status_col:

    status_options = sorted(
        clean_series(analytics_df[status_col]).unique()
    )

    selected_statuses = st.sidebar.multiselect(
        "Complaint Status",
        status_options,
        default=status_options,
        key="analytics_statuses"
    )

    filtered_df = filtered_df[
        clean_series(filtered_df[status_col]).isin(
            selected_statuses
        )
    ]


if department_col:

    department_options = sorted(
        clean_series(analytics_df[department_col]).unique()
    )

    selected_departments = st.sidebar.multiselect(
        "Department",
        department_options,
        default=department_options,
        key="analytics_departments"
    )

    filtered_df = filtered_df[
        clean_series(filtered_df[department_col]).isin(
            selected_departments
        )
    ]


if ward_col:

    location_options = sorted(
        clean_series(analytics_df[ward_col]).unique()
    )

    selected_locations = st.sidebar.multiselect(
        "Location / Ward",
        location_options,
        default=location_options,
        key="analytics_locations"
    )

    filtered_df = filtered_df[
        clean_series(filtered_df[ward_col]).isin(
            selected_locations
        )
    ]


if date_col and analytics_df["_analysis_date"].notna().any():

    available_years = sorted(
        analytics_df["_analysis_date"]
        .dropna()
        .dt.year
        .unique()
        .tolist()
    )

    selected_years = st.sidebar.multiselect(
        "Year",
        available_years,
        default=available_years,
        key="analytics_years"
    )

    filtered_df = filtered_df[
        filtered_df["_analysis_date"].dt.year.isin(
            selected_years
        )
    ]


st.sidebar.divider()

if st.sidebar.button(
    "🔄 Reset All Filters",
    use_container_width=True
):
    st.session_state.clear()
    st.rerun()


# =====================================================
# OVERVIEW
# =====================================================

st.header("📊 Civic Complaint Overview")

total = len(filtered_df)

missing_values = filtered_df.drop(
    columns=["_analysis_date"],
    errors="ignore"
).isna().sum().sum()

duplicate_records = filtered_df.drop(
    columns=["_analysis_date"],
    errors="ignore"
).duplicated().sum()

resolved = 0
pending = 0
in_progress = 0

if status_col:

    status_values = clean_series(
        filtered_df[status_col]
    ).str.lower()

    resolved = status_values.isin(
        ["resolved", "closed", "completed"]
    ).sum()

    pending = status_values.isin(
        ["submitted", "pending", "open"]
    ).sum()

    in_progress = status_values.isin(
        ["in progress", "processing", "assigned"]
    ).sum()


m1, m2, m3, m4 = st.columns(4)

m1.metric("Total Complaints", f"{total:,}")
m2.metric("Resolved", f"{resolved:,}")
m3.metric("Pending", f"{pending:,}")
m4.metric("In Progress", f"{in_progress:,}")

m5, m6 = st.columns(2)

m5.metric("Missing Values", f"{missing_values:,}")
m6.metric("Duplicate Records", f"{duplicate_records:,}")

st.divider()


# =====================================================
# CATEGORY ANALYSIS
# =====================================================

st.header("📌 Complaint Category Analysis")

if category_col:

    category_counts = (
        clean_series(filtered_df[category_col])
        .value_counts()
        .head(15)
    )

    st.bar_chart(category_counts)

    category_table = category_counts.reset_index()
    category_table.columns = ["Category", "Complaints"]

    st.dataframe(
        category_table,
        use_container_width=True,
        hide_index=True
    )

else:

    st.info("Complaint category column not detected.")


# =====================================================
# STATUS ANALYSIS
# =====================================================

st.divider()

st.header("📋 Complaint Status Analysis")

if status_col:

    status_counts = (
        clean_series(filtered_df[status_col])
        .value_counts()
    )

    st.bar_chart(status_counts)

else:

    st.info("Status column not detected.")


# =====================================================
# PRIORITY ANALYSIS
# =====================================================

st.divider()

st.header("🚦 Complaint Priority Analysis")

if priority_col:

    priority_counts = (
        filtered_df["_priority_level"]
        .value_counts()
        .reindex(
            ["Critical", "High", "Medium", "Low", "Unknown"],
            fill_value=0
        )
    )

    st.bar_chart(priority_counts)

    critical_count = int(
        (filtered_df["_priority_level"] == "Critical").sum()
    )

    high_count = int(
        (filtered_df["_priority_level"] == "High").sum()
    )

    p1, p2 = st.columns(2)

    p1.metric("Critical Priority", critical_count)
    p2.metric("High Priority", high_count)

else:

    st.info(
        "No numeric priority score column detected. "
        "Priority analytics are unavailable."
    )


# =====================================================
# DEPARTMENT ANALYSIS
# =====================================================

st.divider()

st.header("🏢 Department Performance Analysis")

if department_col:

    department_counts = (
        clean_series(filtered_df[department_col])
        .value_counts()
    )

    st.bar_chart(department_counts)

    if status_col:

        department_status = pd.crosstab(
            clean_series(filtered_df[department_col]),
            clean_series(filtered_df[status_col])
        )

        st.subheader("Department vs Complaint Status")

        st.dataframe(
            department_status,
            use_container_width=True
        )

else:

    st.info("Department column not detected.")


# =====================================================
# LOCATION ANALYSIS
# =====================================================

st.divider()

st.header("📍 Location / Ward Analysis")

if ward_col:

    location_counts = (
        clean_series(filtered_df[ward_col])
        .value_counts()
        .head(15)
    )

    st.bar_chart(location_counts)

else:

    st.info("No ward or location column detected.")


# =====================================================
# YEARLY AND MONTHLY TRENDS
# =====================================================

st.divider()

st.header("📈 Historical Complaint Trends")

valid_dates = filtered_df["_analysis_date"].dropna()

if not valid_dates.empty:

    yearly_counts = (
        valid_dates.dt.year
        .value_counts()
        .sort_index()
    )

    st.subheader("Yearly Complaint Trend")
    st.bar_chart(yearly_counts)

    monthly_counts = (
        valid_dates.dt.to_period("M")
        .value_counts()
        .sort_index()
    )

    monthly_counts.index = (
        monthly_counts.index.astype(str)
    )

    st.subheader("Monthly Complaint Trend")
    st.line_chart(monthly_counts)

else:

    st.info("No valid complaint dates available for trend analysis.")


# =====================================================
# GEOGRAPHIC ANALYSIS
# =====================================================

st.divider()

st.header("🗺️ Geographic Complaint Distribution")

if latitude_col and longitude_col:

    locations = pd.DataFrame({
        "latitude": pd.to_numeric(
            filtered_df[latitude_col],
            errors="coerce"
        ),
        "longitude": pd.to_numeric(
            filtered_df[longitude_col],
            errors="coerce"
        )
    }).dropna()

    locations = locations[
        locations["latitude"].between(-90, 90)
        & locations["longitude"].between(-180, 180)
    ]

    st.metric(
        "Valid Geographic Records",
        f"{len(locations):,}"
    )

    if not locations.empty:
        st.map(locations)

    else:
        st.warning("No valid geographic coordinates available.")

else:

    st.info(
        "Latitude and longitude columns were not detected."
    )


# =====================================================
# DETAILED FILTERED RECORDS
# =====================================================

st.divider()

st.header("🔎 Explore Historical Complaints")

st.write(
    f"Showing **{len(filtered_df):,}** matching records."
)

display_df = filtered_df.drop(
    columns=["_analysis_date", "_priority_score", "_priority_level"],
    errors="ignore"
)

st.dataframe(
    display_df.head(1000),
    use_container_width=True,
    hide_index=True
)


# =====================================================
# DOWNLOAD REPORTS
# =====================================================

st.divider()

st.header("📥 Download Analytics Reports")

download_col1, download_col2 = st.columns(2)

with download_col1:

    st.download_button(
        "⬇️ Download Filtered Complaints",
        data=display_df.to_csv(
            index=False
        ).encode("utf-8"),
        file_name="CivicLens_Filtered_Complaints.csv",
        mime="text/csv",
        use_container_width=True,
        key="download_filtered_complaints"
    )


with download_col2:

    summary_data = pd.DataFrame({
        "Metric": [
            "Total Complaints",
            "Resolved",
            "Pending",
            "In Progress",
            "Missing Values",
            "Duplicate Records"
        ],
        "Value": [
            total,
            resolved,
            pending,
            in_progress,
            missing_values,
            duplicate_records
        ]
    })

    st.download_button(
        "⬇️ Download Analytics Summary",
        data=summary_data.to_csv(
            index=False
        ).encode("utf-8"),
        file_name="CivicLens_Analytics_Summary.csv",
        mime="text/csv",
        use_container_width=True,
        key="download_analytics_summary"
    )


# =====================================================
# DATASET STRUCTURE
# =====================================================

with st.expander("📂 View Dataset Structure"):

    structure = pd.DataFrame({
        "Column": df.columns,
        "Data Type": df.dtypes.astype(str).values,
        "Missing Values": df.isna().sum().values
    })

    st.dataframe(
        structure,
        use_container_width=True,
        hide_index=True
    )


# =====================================================
# FOOTER
# =====================================================

st.divider()

st.markdown("""
<div style="text-align:center;color:#718096;padding:20px;">
    <b>CivicLens</b><br>
    Smart City Complaint & Resolution Analytics<br>
    Advanced Indian Historical Civic Dataset Module
</div>
""", unsafe_allow_html=True)
