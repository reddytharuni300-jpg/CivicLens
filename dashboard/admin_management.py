
import os
import math
from pathlib import Path

import pandas as pd
import streamlit as st
import tempfile

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, inspect, text


# =====================================================
# CIVICLENS ADMIN MANAGEMENT
# =====================================================

st.set_page_config(
    page_title="CivicLens | Admin Management",
    page_icon="🏛️",
    layout="wide"
)

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)
# Load Streamlit Cloud secrets
try:
    for key, value in st.secrets.items():
        if isinstance(value, (str, int, float)):
            os.environ[key] = str(value)
except Exception:
    pass

DUPLICATE_RADIUS_METERS = 100

DEPARTMENTS = [
    "Roads and Infrastructure",
    "Sanitation and Waste Management",
    "Water Supply",
    "Drainage and Sewerage",
    "Street Lighting",
    "Public Works",
    "Other"
]

STATUSES = [
    "Submitted",
    "Assigned",
    "In Progress",
    "Resolved",
    "Closed",
    "Rejected"
]


# =====================================================
# DATABASE CONNECTION - AIVEN CLOUD MYSQL
# LOCAL + STREAMLIT CLOUD SUPPORT
# =====================================================

@st.cache_resource
def get_engine():

    required = [
        "DB_USER",
        "DB_PASSWORD",
        "DB_HOST",
        "DB_NAME",
        "ADMIN_USERNAME",
        "ADMIN_PASSWORD"
    ]

    missing = [
        key for key in required
        if not os.getenv(key)
    ]

    if missing:
        raise ValueError(
            "Missing settings: " + ", ".join(missing)
        )

    # -----------------------------------------
    # LOAD AIVEN CA CERTIFICATE
    # -----------------------------------------

    ca_content = os.getenv("DB_SSL_CA_CONTENT")

    if ca_content:

        ca_path = (
            Path(tempfile.gettempdir())
            / "civiclens-aiven-ca.pem"
        )

        ca_path.write_text(
            ca_content.strip() + "\n",
            encoding="utf-8"
        )

    else:

        ca_path = Path(
            os.getenv("DB_SSL_CA", "ca.pem")
        )

        if not ca_path.is_absolute():
            ca_path = BASE_DIR / ca_path

    if not ca_path.exists():
        raise FileNotFoundError(
            f"Aiven CA certificate not found: {ca_path}"
        )

    # -----------------------------------------
    # DATABASE CONNECTION URL
    # -----------------------------------------

    url = URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME")
    )

    # -----------------------------------------
    # SSL CONNECTION
    # -----------------------------------------

    engine = create_engine(
        url,
        connect_args={
            "ssl": {
                "ca": str(ca_path)
            }
        },
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=5
    )

    return engine



# =====================================================
# DATABASE INITIALIZATION
# =====================================================

def initialize_database():

    engine = get_engine()
    inspector = inspect(engine)

    if not inspector.has_table("citizen_complaints"):
        raise RuntimeError(
            "citizen_complaints table does not exist."
        )

    existing_columns = {
        column["name"]
        for column in inspector.get_columns(
            "citizen_complaints"
        )
    }

    migrations = {
        "resolution_remarks": "TEXT NULL",
        "resolved_at": "DATETIME NULL",
        "updated_at": "DATETIME NULL"
    }

    for column, definition in migrations.items():

        if column not in existing_columns:

            with engine.begin() as connection:
                connection.execute(
                    text(
                        f"ALTER TABLE citizen_complaints "
                        f"ADD COLUMN {column} {definition}"
                    )
                )

    with engine.begin() as connection:

        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS complaint_updates (
                id INT AUTO_INCREMENT PRIMARY KEY,
                complaint_id VARCHAR(40) NOT NULL,
                old_status VARCHAR(50),
                new_status VARCHAR(50),
                assigned_department VARCHAR(100),
                remarks TEXT,
                updated_by VARCHAR(100),
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """))

        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS complaint_feedback (
                id INT AUTO_INCREMENT PRIMARY KEY,
                complaint_id VARCHAR(40) NOT NULL UNIQUE,
                rating INT NOT NULL,
                feedback TEXT,
                submitted_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT chk_feedback_rating
                    CHECK (rating BETWEEN 1 AND 5)
            )
        """))


# =====================================================
# DATA LOADING
# =====================================================

@st.cache_data(ttl=20)
def load_complaints():

    query = text("""
        SELECT
            complaint_id,
            citizen_name,
            complaint_type,
            description,
            photo_path,
            address,
            latitude,
            longitude,
            ai_category,
            ai_severity,
            ai_confidence,
            priority_score,
            department,
            status,
            resolution_remarks,
            created_at,
            resolved_at,
            updated_at
        FROM citizen_complaints
        ORDER BY created_at DESC
    """)

    with get_engine().connect() as connection:
        return pd.read_sql(query, connection)


@st.cache_data(ttl=20)
def load_feedback():

    query = text("""
        SELECT
            f.complaint_id,
            c.complaint_type,
            f.rating,
            f.feedback,
            f.submitted_at
        FROM complaint_feedback f
        LEFT JOIN citizen_complaints c
            ON f.complaint_id = c.complaint_id
        ORDER BY f.submitted_at DESC
    """)

    with get_engine().connect() as connection:
        return pd.read_sql(query, connection)


def load_history(complaint_id):

    query = text("""
        SELECT
            old_status,
            new_status,
            assigned_department,
            remarks,
            updated_by,
            updated_at
        FROM complaint_updates
        WHERE complaint_id = :complaint_id
        ORDER BY updated_at DESC
    """)

    with get_engine().connect() as connection:
        return pd.read_sql(
            query,
            connection,
            params={"complaint_id": complaint_id}
        )


# =====================================================
# UPDATE COMPLAINT
# =====================================================

def update_complaint(
    complaint_id,
    old_status,
    new_status,
    department,
    remarks,
    admin_name
):

    engine = get_engine()

    with engine.begin() as connection:

        result = connection.execute(
            text("""
                UPDATE citizen_complaints
                SET
                    status = :status,
                    department = :department,
                    resolution_remarks = :remarks,
                    updated_at = NOW(),
                    resolved_at = CASE
                        WHEN :status IN ('Resolved', 'Closed')
                        THEN COALESCE(resolved_at, NOW())
                        ELSE NULL
                    END
                WHERE complaint_id = :complaint_id
            """),
            {
                "status": new_status,
                "department": department,
                "remarks": remarks,
                "complaint_id": complaint_id
            }
        )

        if result.rowcount == 0:
            raise ValueError("Complaint not found.")

        connection.execute(
            text("""
                INSERT INTO complaint_updates (
                    complaint_id,
                    old_status,
                    new_status,
                    assigned_department,
                    remarks,
                    updated_by
                )
                VALUES (
                    :complaint_id,
                    :old_status,
                    :new_status,
                    :department,
                    :remarks,
                    :admin_name
                )
            """),
            {
                "complaint_id": complaint_id,
                "old_status": old_status,
                "new_status": new_status,
                "department": department,
                "remarks": remarks,
                "admin_name": admin_name
            }
        )


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def display_value(value, fallback="Not provided"):

    if value is None or pd.isna(value):
        return fallback

    value = str(value).strip()

    if not value or value.lower() in ["none", "nan"]:
        return fallback

    return value


def priority_label(score):

    if score >= 80:
        return "Critical"
    elif score >= 65:
        return "High"
    elif score >= 45:
        return "Medium"

    return "Low"


def normalize_address(address):

    if address is None or pd.isna(address):
        return ""

    return " ".join(
        str(address).lower().strip().split()
    )


def calculate_distance(lat1, lon1, lat2, lon2):

    earth_radius = 6371000

    lat1 = math.radians(float(lat1))
    lon1 = math.radians(float(lon1))
    lat2 = math.radians(float(lat2))
    lon2 = math.radians(float(lon2))

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    return 2 * earth_radius * math.asin(
        math.sqrt(a)
    )


# =====================================================
# DUPLICATE COMPLAINT DETECTION
# =====================================================

def find_duplicate_groups(data):

    if data.empty:
        return []

    records = data.reset_index(drop=True).copy()

    records["latitude"] = pd.to_numeric(
        records["latitude"],
        errors="coerce"
    )

    records["longitude"] = pd.to_numeric(
        records["longitude"],
        errors="coerce"
    )

    records["normalized_address"] = (
        records["address"].apply(normalize_address)
    )

    records["normalized_category"] = (
        records["ai_category"]
        .fillna("Other")
        .astype(str)
        .str.strip()
        .str.lower()
    )

    parent = list(range(len(records)))

    def find(index):

        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]

        return index

    def union(first, second):

        root_first = find(first)
        root_second = find(second)

        if root_first != root_second:
            parent[root_second] = root_first

    for _, category_group in records.groupby(
        "normalized_category",
        dropna=False
    ):

        indices = category_group.index.tolist()

        for position, first_index in enumerate(indices):

            first = records.loc[first_index]

            for second_index in indices[position + 1:]:

                second = records.loc[second_index]

                same_address = (
                    bool(first["normalized_address"])
                    and first["normalized_address"]
                    == second["normalized_address"]
                )

                distance_match = False

                gps_available = (
                    pd.notna(first["latitude"])
                    and pd.notna(first["longitude"])
                    and pd.notna(second["latitude"])
                    and pd.notna(second["longitude"])
                )

                if gps_available:

                    distance = calculate_distance(
                        first["latitude"],
                        first["longitude"],
                        second["latitude"],
                        second["longitude"]
                    )

                    distance_match = (
                        distance <= DUPLICATE_RADIUS_METERS
                    )

                if same_address or distance_match:
                    union(first_index, second_index)

    groups = {}

    for index in range(len(records)):

        root = find(index)

        groups.setdefault(root, []).append(index)

    return [
        records.loc[members].copy()
        for members in groups.values()
        if len(members) >= 2
    ]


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
section[data-testid="stSidebar"] {
    background-color: #edf2f8;
}
</style>
""", unsafe_allow_html=True)


# =====================================================
# HEADER AND LOGIN
# =====================================================

st.title("🏛️ CivicLens Admin Management")

st.markdown(
    "### Municipal Complaint Assignment & Resolution Portal"
)

st.caption(
    "Manage complaints, monitor AI priorities, "
    "analyze department performance and review feedback."
)

if "admin_authenticated" not in st.session_state:
    st.session_state.admin_authenticated = False

if not st.session_state.admin_authenticated:

    st.subheader("🔐 Administrator Login")

    with st.form("admin_login_form"):

        admin_name = st.text_input(
            "Administrator Username",
            key="login_admin_username"
        )

        password = st.text_input(
            "Administrator Password",
            type="password",
            key="login_admin_password"
        )

        login_button = st.form_submit_button(
            "Login",
            use_container_width=True
        )

    if login_button:

        if (
    admin_name.strip() == os.getenv("ADMIN_USERNAME")
    and password
    and password == os.getenv("ADMIN_PASSWORD")
):

            st.session_state.admin_authenticated = True
            st.session_state.admin_name = admin_name.strip()
            st.rerun()

        else:
            st.error("Invalid administrator username or password.")

    st.stop()


# =====================================================
# DATABASE SETUP
# =====================================================

try:

    initialize_database()

    complaints = load_complaints()
    feedback_data = load_feedback()

except Exception as error:

    st.error(f"Database error: {error}")
    st.stop()


# =====================================================
# ADMIN HEADER
# =====================================================

header_col1, header_col2 = st.columns([4, 1])

with header_col1:

    st.success(
        f"Logged in as: {st.session_state.admin_name}"
    )

with header_col2:

    if st.button(
        "Logout",
        use_container_width=True,
        key="admin_logout_button"
    ):

        st.session_state.admin_authenticated = False
        st.session_state.pop("admin_name", None)
        st.rerun()


if st.button(
    "🔄 Refresh Dashboard",
    key="refresh_admin_dashboard"
):

    load_complaints.clear()
    load_feedback.clear()
    st.rerun()


st.divider()


# =====================================================
# PREPARE DATA
# =====================================================

if not complaints.empty:

    complaints["priority_score"] = pd.to_numeric(
        complaints["priority_score"],
        errors="coerce"
    ).fillna(0)

    complaints["created_at"] = pd.to_datetime(
        complaints["created_at"],
        errors="coerce"
    )

    complaints["resolved_at"] = pd.to_datetime(
        complaints["resolved_at"],
        errors="coerce"
    )

    complaints["status"] = (
        complaints["status"]
        .fillna("Submitted")
        .astype(str)
        .str.strip()
    )

    complaints["department"] = (
        complaints["department"]
        .fillna("Unassigned")
        .astype(str)
        .str.strip()
    )

    complaints["ai_category"] = (
        complaints["ai_category"]
        .fillna("Other")
        .astype(str)
        .str.strip()
    )

    complaints["priority_level"] = (
        complaints["priority_score"].apply(priority_label)
    )


# =====================================================
# OVERVIEW KPIs
# =====================================================

st.header("📊 Complaint Management Overview")

total = len(complaints)

if total:

    status_lower = complaints["status"].str.lower()

    resolved = status_lower.isin(
        ["resolved", "closed"]
    ).sum()

    pending = status_lower.isin(
        ["submitted", "pending"]
    ).sum()

    in_progress = status_lower.isin(
        ["in progress", "processing", "assigned"]
    ).sum()

    resolution_rate = (
        resolved / total * 100
        if total else 0
    )

    average_priority = complaints["priority_score"].mean()

    critical = (
        complaints["priority_score"] >= 80
    ).sum()

    high = complaints["priority_score"].between(
        65, 79.99
    ).sum()

else:

    resolved = pending = in_progress = 0
    resolution_rate = 0
    average_priority = 0
    critical = high = 0


m1, m2, m3, m4 = st.columns(4)

m1.metric("Total Complaints", f"{total:,}")
m2.metric("Pending", int(pending))
m3.metric("In Progress", int(in_progress))
m4.metric("Resolved / Closed", int(resolved))

m5, m6, m7 = st.columns(3)

m5.metric("Resolution Rate", f"{resolution_rate:.1f}%")
m6.metric("Critical Complaints", int(critical))
m7.metric("Average Priority", f"{average_priority:.1f}/100")

if total:
    st.progress(
        min(resolution_rate / 100, 1.0),
        text=f"Overall resolution rate: {resolution_rate:.1f}%"
    )


# =====================================================
# PRIORITY ANALYTICS
# =====================================================

st.divider()
st.header("🚦 AI Priority Analytics")

if total:

    priority_counts = (
        complaints["priority_level"]
        .value_counts()
        .reindex(
            ["Critical", "High", "Medium", "Low"],
            fill_value=0
        )
    )

    priority_col1, priority_col2 = st.columns(2)

    with priority_col1:
        st.subheader("Priority Distribution")
        st.bar_chart(priority_counts)

    with priority_col2:

        st.subheader("Highest Priority Complaints")

        urgent = complaints.sort_values(
            "priority_score",
            ascending=False
        ).head(10)

        st.dataframe(
            urgent[
                [
                    "complaint_id",
                    "ai_category",
                    "priority_score",
                    "status",
                    "department"
                ]
            ],
            use_container_width=True,
            hide_index=True
        )

else:
    st.info("No complaint records available.")


# =====================================================
# COMPLAINT TREND ANALYSIS
# =====================================================

st.divider()
st.header("📈 Complaint Trends")

if total:

    trend_data = complaints.dropna(
        subset=["created_at"]
    ).copy()

    if not trend_data.empty:

        trend_data["Month"] = (
            trend_data["created_at"].dt.to_period("M").astype(str)
        )

        monthly_counts = (
            trend_data.groupby("Month")
            .size()
            .sort_index()
        )

        st.subheader("Monthly Complaint Submissions")
        st.line_chart(monthly_counts)

    else:

        st.info("No valid submission dates available.")

else:

    st.info("No complaints available for trend analysis.")


# =====================================================
# DEPARTMENT ANALYTICS
# =====================================================

st.divider()
st.header("🏢 Department Workload & Performance")

if total:

    department_counts = (
        complaints["department"]
        .value_counts()
    )

    department_col1, department_col2 = st.columns(2)

    with department_col1:

        st.subheader("Department Workload")
        st.bar_chart(department_counts)

    with department_col2:

        st.subheader("Department vs Status")

        department_status = pd.crosstab(
            complaints["department"],
            complaints["status"]
        )

        st.dataframe(
            department_status,
            use_container_width=True
        )

    department_summary = (
        complaints.groupby("department")
        .agg(
            Total_Complaints=("complaint_id", "count"),
            Average_Priority=("priority_score", "mean")
        )
        .reset_index()
    )

    resolved_by_department = (
        complaints.assign(
            is_resolved=complaints["status"].str.lower().isin(
                ["resolved", "closed"]
            )
        )
        .groupby("department")["is_resolved"]
        .sum()
        .reset_index(name="Resolved_Complaints")
    )

    department_summary = department_summary.merge(
        resolved_by_department,
        on="department",
        how="left"
    )

    department_summary["Resolution_Rate_Percent"] = (
        department_summary["Resolved_Complaints"]
        / department_summary["Total_Complaints"]
        * 100
    ).round(2)

    department_summary["Average_Priority"] = (
        department_summary["Average_Priority"].round(2)
    )

    st.subheader("Department Performance Summary")

    st.dataframe(
        department_summary,
        use_container_width=True,
        hide_index=True
    )

else:

    st.info("No department data available.")


# =====================================================
# DUPLICATE COMPLAINT ANALYTICS
# =====================================================

st.divider()
st.header("🧩 Possible Duplicate Complaint Analytics")

try:

    duplicate_groups = find_duplicate_groups(complaints)

    duplicate_ids = set()

    duplicate_rows = []

    for group_number, group in enumerate(
        duplicate_groups,
        start=1
    ):

        duplicate_ids.update(
            group["complaint_id"].astype(str).tolist()
        )

        for _, record in group.iterrows():

            duplicate_rows.append({
                "Duplicate Group": group_number,
                "Complaint ID": record["complaint_id"],
                "AI Category": record["ai_category"],
                "Status": record["status"],
                "Department": record["department"],
                "Address": record["address"],
                "Priority Score": record["priority_score"],
                "Submitted At": record["created_at"]
            })

    duplicate_total = len(duplicate_ids)

    d1, d2, d3 = st.columns(3)

    d1.metric("Duplicate Groups", len(duplicate_groups))
    d2.metric("Complaints in Groups", duplicate_total)
    d3.metric(
        "Possible Extra Reports",
        max(0, duplicate_total - len(duplicate_groups))
    )

    if duplicate_groups:

        st.caption(
            "Groups are based on matching AI category and "
            "matching normalized address or GPS coordinates "
            f"within {DUPLICATE_RADIUS_METERS} metres."
        )

        duplicate_export = pd.DataFrame(duplicate_rows)

        st.dataframe(
            duplicate_export,
            use_container_width=True,
            hide_index=True
        )

        st.download_button(
            "⬇️ Download Duplicate Analytics",
            data=duplicate_export.to_csv(
                index=False
            ).encode("utf-8"),
            file_name="CivicLens_Duplicate_Analytics.csv",
            mime="text/csv",
            key="download_duplicate_analytics"
        )

    else:

        st.success(
            "No possible duplicate complaint groups detected."
        )

except Exception as error:

    st.error(
        f"Unable to generate duplicate analytics: {error}"
    )


# =====================================================
# COMPLAINT SEARCH AND FILTERS
# =====================================================

st.divider()
st.header("🔎 Search & Manage Complaints")

if complaints.empty:

    st.info("No citizen complaints available yet.")
    st.stop()


search_text = st.text_input(
    "Search by Complaint ID, Citizen, Description or Address",
    placeholder="Enter a complaint reference or keyword...",
    key="admin_global_search"
)

filter_col1, filter_col2, filter_col3 = st.columns(3)

with filter_col1:

    status_options = sorted(
        complaints["status"].dropna().unique().tolist()
    )

    selected_statuses = st.multiselect(
        "Filter by Status",
        status_options,
        default=status_options,
        key="admin_status_filter"
    )

with filter_col2:

    department_options = sorted(
        complaints["department"].dropna().unique().tolist()
    )

    selected_departments = st.multiselect(
        "Filter by Department",
        department_options,
        default=department_options,
        key="admin_department_filter"
    )

with filter_col3:

    priority_options = [
        "Critical",
        "High",
        "Medium",
        "Low"
    ]

    selected_priorities = st.multiselect(
        "Filter by Priority",
        priority_options,
        default=priority_options,
        key="admin_priority_filter"
    )


filtered = complaints[
    complaints["status"].isin(selected_statuses)
    & complaints["department"].isin(selected_departments)
    & complaints["priority_level"].isin(selected_priorities)
].copy()


if search_text.strip():

    search = search_text.strip().lower()

    searchable_columns = [
        "complaint_id",
        "citizen_name",
        "description",
        "address",
        "complaint_type",
        "ai_category"
    ]

    mask = pd.Series(
        False,
        index=filtered.index
    )

    for column in searchable_columns:

        mask |= (
            filtered[column]
            .fillna("")
            .astype(str)
            .str.lower()
            .str.contains(search, regex=False)
        )

    filtered = filtered[mask]


filtered = filtered.sort_values(
    "priority_score",
    ascending=False
)

st.write(
    f"**{len(filtered):,} complaints** match the selected filters."
)

table_columns = [
    "complaint_id",
    "citizen_name",
    "complaint_type",
    "ai_category",
    "department",
    "status",
    "priority_score",
    "priority_level",
    "address",
    "created_at"
]

table_data = filtered[table_columns].copy()

table_data["citizen_name"] = table_data[
    "citizen_name"
].apply(
    lambda value: display_value(
        value,
        "Anonymous Citizen"
    )
)

st.dataframe(
    table_data,
    use_container_width=True,
    hide_index=True
)

st.download_button(
    "⬇️ Download Filtered Complaint Records",
    data=table_data.to_csv(
        index=False
    ).encode("utf-8"),
    file_name="CivicLens_Filtered_Complaints.csv",
    mime="text/csv",
    key="download_filtered_admin_complaints"
)


# =====================================================
# INDIVIDUAL COMPLAINT MANAGEMENT
# =====================================================

st.divider()
st.header("🛠️ Manage Individual Complaint")

complaint_ids = (
    complaints["complaint_id"]
    .dropna()
    .astype(str)
    .tolist()
)

if not complaint_ids:

    st.warning("No valid complaint references found.")
    st.stop()


selected_id = st.selectbox(
    "Select Complaint Reference",
    complaint_ids,
    key="admin_selected_complaint"
)

selected = complaints[
    complaints["complaint_id"].astype(str) == selected_id
].iloc[0]


# =====================================================
# COMPLAINT DETAILS
# =====================================================

left, right = st.columns(2)

with left:

    st.subheader("📋 Complaint Details")

    st.write("**Reference:**", selected_id)

    st.write(
        "**Citizen:**",
        display_value(
            selected["citizen_name"],
            "Anonymous Citizen"
        )
    )

    st.write(
        "**Issue:**",
        display_value(selected["complaint_type"])
    )

    st.write(
        "**AI Category:**",
        display_value(selected["ai_category"])
    )

    st.write(
        "**Location:**",
        display_value(selected["address"])
    )

    st.write(
        "**Description:**",
        display_value(selected["description"])
    )

    if pd.notna(selected["created_at"]):

        st.write(
            "**Submitted On:**",
            selected["created_at"].strftime(
                "%d-%m-%Y %I:%M %p"
            )
        )


with right:

    st.subheader("🤖 AI Priority")

    score = float(selected["priority_score"])

    st.metric(
        "Priority Score",
        f"{score:.0f}/100"
    )

    st.write(
        "**Priority Level:**",
        priority_label(score)
    )

    st.write(
        "**AI Severity:**",
        display_value(selected["ai_severity"])
    )

    confidence = selected["ai_confidence"]

    if pd.notna(confidence):

        confidence = float(confidence)

        if 0 <= confidence <= 1:
            confidence *= 100

        st.write(
            f"**AI Confidence / Similarity:** {confidence:.2f}%"
        )

    st.write(
        "**Current Department:**",
        display_value(selected["department"])
    )

    st.write(
        "**Current Status:**",
        display_value(selected["status"])
    )


# =====================================================
# COMPLAINT PHOTO
# =====================================================

st.subheader("📷 Submitted Complaint Photograph")

photo_path = selected["photo_path"]

if pd.notna(photo_path) and str(photo_path).strip():

    raw_path = Path(str(photo_path))

    candidates = [
        raw_path if raw_path.is_absolute()
        else BASE_DIR / raw_path,
        BASE_DIR / "uploads" / raw_path.name
    ]

    photo_file = next(
        (
            path for path in candidates
            if path.exists()
        ),
        None
    )

    if photo_file:

        st.image(
            str(photo_file),
            caption="Citizen-submitted photograph",
            width=500
        )

    else:

        st.warning("Photograph file not found.")

else:

    st.info("No photograph was submitted.")


# =====================================================
# UPDATE COMPLAINT FORM
# =====================================================

st.divider()
st.header("📝 Update Complaint")

current_department = display_value(
    selected["department"],
    "Unassigned"
)

departments = DEPARTMENTS.copy()

if current_department not in departments:
    departments.insert(0, current_department)

current_status = display_value(
    selected["status"],
    "Submitted"
)

statuses = STATUSES.copy()

if current_status not in statuses:
    statuses.insert(0, current_status)

existing_remarks = selected["resolution_remarks"]

if pd.isna(existing_remarks):
    existing_remarks = ""

with st.form("complaint_update_form"):

    assigned_department = st.selectbox(
        "Assign Department",
        departments,
        index=departments.index(current_department)
    )

    new_status = st.selectbox(
        "Update Complaint Status",
        statuses,
        index=statuses.index(current_status)
    )

    remarks = st.text_area(
        "Resolution / Action Remarks",
        value=str(existing_remarks),
        placeholder="Describe the action taken or resolution details.",
        height=130
    )

    update_button = st.form_submit_button(
        "💾 Save Complaint Update",
        use_container_width=True
    )


if update_button:

    if (
        new_status in ["Resolved", "Closed"]
        and not remarks.strip()
    ):

        st.error(
            "Enter resolution remarks before resolving or closing."
        )

    else:

        try:

            update_complaint(
                complaint_id=selected_id,
                old_status=current_status,
                new_status=new_status,
                department=assigned_department,
                remarks=remarks.strip(),
                admin_name=st.session_state.admin_name
            )

            load_complaints.clear()
            load_feedback.clear()

            st.success(
                f"Complaint {selected_id} updated successfully!"
            )

            st.rerun()

        except Exception as error:

            st.error(
                f"Unable to update complaint: {error}"
            )


# =====================================================
# COMPLAINT UPDATE HISTORY
# =====================================================

st.divider()
st.header("🕒 Complaint Update History")

try:

    history = load_history(selected_id)

    if history.empty:

        st.info("No administrator updates recorded yet.")

    else:

        st.dataframe(
            history,
            use_container_width=True,
            hide_index=True
        )

except Exception as error:

    st.error(
        f"Unable to load history: {error}"
    )


# =====================================================
# CITIZEN FEEDBACK
# =====================================================

st.divider()
st.header("⭐ Citizen Feedback & Satisfaction")

if feedback_data.empty:

    st.info(
        "No citizen feedback has been submitted yet."
    )

else:

    feedback_data["rating"] = pd.to_numeric(
        feedback_data["rating"],
        errors="coerce"
    )

    valid_feedback = feedback_data.dropna(
        subset=["rating"]
    ).copy()

    if not valid_feedback.empty:

        feedback_count = len(valid_feedback)

        average_rating = valid_feedback["rating"].mean()

        rating_col1, rating_col2, rating_col3 = (
            st.columns(3)
        )

        rating_col1.metric(
            "Total Feedback Responses",
            feedback_count
        )

        rating_col2.metric(
            "Average Citizen Rating",
            f"{average_rating:.1f}/5 ⭐"
        )

        satisfaction = (
            valid_feedback["rating"] >= 4
        ).mean() * 100

        rating_col3.metric(
            "Positive Ratings",
            f"{satisfaction:.1f}%"
        )

        st.subheader("📊 Rating Distribution")

        rating_distribution = (
            valid_feedback["rating"]
            .value_counts()
            .reindex(
                [5, 4, 3, 2, 1],
                fill_value=0
            )
            .sort_index(ascending=False)
        )

        st.bar_chart(rating_distribution)

        st.subheader("💬 Citizen Comments")

        for _, feedback in valid_feedback.iterrows():

            rating = int(feedback["rating"])
            stars = "⭐" * rating

            with st.container(border=True):

                st.write(
                    f"**Complaint:** {feedback['complaint_id']}"
                )

                st.write(
                    "**Issue:**",
                    display_value(feedback["complaint_type"])
                )

                st.write(
                    f"**Rating:** {stars} ({rating}/5)"
                )

                st.write(
                    "**Feedback:**",
                    display_value(
                        feedback["feedback"],
                        "No comment provided"
                    )
                )

                submitted_at = pd.to_datetime(
                    feedback["submitted_at"],
                    errors="coerce"
                )

                if pd.notna(submitted_at):

                    st.caption(
                        "Submitted: "
                        + submitted_at.strftime(
                            "%d-%m-%Y %I:%M %p"
                        )
                    )

        st.download_button(
            "⬇️ Download Citizen Feedback",
            data=valid_feedback.to_csv(
                index=False
            ).encode("utf-8"),
            file_name="CivicLens_Citizen_Feedback.csv",
            mime="text/csv",
            key="download_citizen_feedback"
        )

    else:

        st.info("No valid feedback ratings available.")


# =====================================================
# FOOTER
# =====================================================

st.divider()

st.markdown("""
<div style="text-align:center;color:#718096;padding:20px;">
    <b>CivicLens</b><br>
    Smart City Complaint & Resolution Analytics<br>
    Advanced Municipal Administration Portal
</div>
""", unsafe_allow_html=True)
