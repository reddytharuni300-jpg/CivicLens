
import streamlit as st
import os
import re
import uuid
import secrets
import hashlib
import hmac
import time
import smtplib
import pandas as pd
import tempfile
from email.message import EmailMessage

from pathlib import Path
from datetime import datetime
from math import cos, radians
from dotenv import load_dotenv
from sqlalchemy import create_engine, URL, text, inspect
from streamlit_geolocation import streamlit_geolocation

from ai_analyzer import analyze_civic_image
from priority_engine import calculate_priority, calculate_distance
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from semantic_duplicate_detector import find_semantic_matches


# =====================================================
# 1. PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="CivicLens | Citizen Portal",
    page_icon="🏙️",
    layout="wide",
    initial_sidebar_state="expanded"
)

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(BASE_DIR / ".env", override=True)
# Load Streamlit Cloud secrets
try:
    for key, value in st.secrets.items():
        if isinstance(value, (str, int, float)):
            os.environ[key] = str(value)
except Exception:
    pass

DUPLICATE_RADIUS_METERS = 100
SEMANTIC_SIMILARITY_THRESHOLD = 0.72

OTP_EXPIRY_SECONDS = 300
MAX_OTP_ATTEMPTS = 5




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
        "DB_NAME"
    ]

    missing = [
        key for key in required
        if not os.getenv(key)
    ]

    if missing:
        raise ValueError(
            "Missing database settings: " + ", ".join(missing)
        )

    # Load CA certificate from Streamlit Secrets or local file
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

    url = URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME")
    )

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
# 3. DATABASE TABLE CREATION AND MIGRATION
# =====================================================

def create_table():

    engine = get_engine()

    query = text("""
        CREATE TABLE IF NOT EXISTS citizen_complaints (
            id INT AUTO_INCREMENT PRIMARY KEY,
            complaint_id VARCHAR(40) UNIQUE NOT NULL,
            citizen_name VARCHAR(100),
            citizen_mobile VARCHAR(16),
            complaint_type VARCHAR(100) NOT NULL,
            description TEXT NOT NULL,
            photo_path VARCHAR(500) NOT NULL,
            address VARCHAR(300),
            latitude DECIMAL(10,7),
            longitude DECIMAL(10,7),
            status VARCHAR(30) DEFAULT 'Submitted',
            ai_category VARCHAR(100),
            ai_severity VARCHAR(100),
            ai_confidence FLOAT,
            priority_score FLOAT DEFAULT 0,
            department VARCHAR(100),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    with engine.begin() as connection:
        connection.execute(query)

    existing_columns = {
        column["name"]
        for column in inspect(engine).get_columns(
            "citizen_complaints"
        )
    }

    migrations = {
        "citizen_mobile": "VARCHAR(16) NULL",
        "citizen_email": "VARCHAR(254) NULL",
        "ai_category": "VARCHAR(100) NULL",
        "ai_severity": "VARCHAR(100) NULL",
        "ai_confidence": "FLOAT NULL",
        "priority_score": "FLOAT DEFAULT 0",
        "department": "VARCHAR(100) NULL",
        "resolution_remarks": "TEXT NULL",
        "resolved_at": "DATETIME NULL",
        "updated_at": "DATETIME NULL"
    }

    for name, definition in migrations.items():

        if name not in existing_columns:

            with engine.begin() as connection:
                connection.execute(
                    text(
                        f"ALTER TABLE citizen_complaints "
                        f"ADD COLUMN {name} {definition}"
                    )
                )


# =====================================================
# 4. COMPLAINT RETRIEVAL
# =====================================================

def get_complaint(complaint_id):

    query = text("""
        SELECT
            complaint_id,
            citizen_name,
            citizen_mobile,
            citizen_email,
            complaint_type,
            description,
            address,
            latitude,
            longitude,
            status,
            ai_category,
            ai_severity,
            ai_confidence,
            priority_score,
            department,
            resolution_remarks,
            created_at,
            updated_at,
            resolved_at
        FROM citizen_complaints
        WHERE complaint_id = :complaint_id
        LIMIT 1
    """)

    with get_engine().connect() as connection:

        result = connection.execute(
            query,
            {"complaint_id": complaint_id}
        )

        row = result.mappings().first()

        return dict(row) if row else None


# =====================================================
# 5. COMPLAINT UPDATE HISTORY
# =====================================================

def get_complaint_history(complaint_id):

    engine = get_engine()

    if not inspect(engine).has_table("complaint_updates"):
        return None

    query = text("""
        SELECT
            old_status,
            new_status,
            assigned_department,
            remarks,
            updated_at
        FROM complaint_updates
        WHERE complaint_id = :complaint_id
        ORDER BY updated_at ASC
    """)

    with engine.connect() as connection:

        rows = connection.execute(
            query,
            {"complaint_id": complaint_id}
        ).mappings().all()

        return [dict(row) for row in rows]


# =====================================================
# 6. NEARBY DUPLICATE DETECTION
# =====================================================

def find_nearby_complaint_details(
    category,
    address,
    latitude,
    longitude
):

    if latitude is None or longitude is None:

        if not address or not address.strip():
            return []

        query = text("""
            SELECT
                complaint_id,
                status,
                address,
                latitude,
                longitude,
                description
            FROM citizen_complaints
            WHERE LOWER(TRIM(ai_category)) =
                  LOWER(TRIM(:category))
            AND LOWER(TRIM(address)) =
                LOWER(TRIM(:address))
            ORDER BY created_at DESC
        """)

        params = {
            "category": category,
            "address": address.strip()
        }

    else:

        lat_delta = DUPLICATE_RADIUS_METERS / 111000

        lon_scale = max(
            abs(cos(radians(latitude))),
            0.000001
        )

        lon_delta = DUPLICATE_RADIUS_METERS / (
            111000 * lon_scale
        )

        query = text("""
            SELECT
                complaint_id,
                status,
                address,
                latitude,
                longitude,
                description
            FROM citizen_complaints
            WHERE LOWER(TRIM(ai_category)) =
                  LOWER(TRIM(:category))
            AND (
                (
                    latitude BETWEEN :min_lat AND :max_lat
                    AND longitude BETWEEN :min_lon AND :max_lon
                )
                OR LOWER(TRIM(address)) =
                   LOWER(TRIM(:address))
            )
            ORDER BY created_at DESC
        """)

        params = {
            "category": category,
            "address": address or "",
            "min_lat": latitude - lat_delta,
            "max_lat": latitude + lat_delta,
            "min_lon": max(-180, longitude - lon_delta),
            "max_lon": min(180, longitude + lon_delta)
        }

    with get_engine().connect() as connection:

        records = connection.execute(
            query,
            params
        ).mappings().all()

    duplicates = []

    for record in records:

        existing_address = record["address"] or ""

        same_address = (
            bool(address)
            and existing_address.strip().lower()
            == address.strip().lower()
        )

        if same_address:

            duplicates.append({
                "complaint_id": record["complaint_id"],
                "status": record["status"],
                "address": existing_address,
                "description": record["description"],
                "distance": None,
                "match_reason": "Same normalized address",
                "similarity": None
            })

            continue

        existing_lat = record["latitude"]
        existing_lon = record["longitude"]

        if (
            latitude is not None
            and longitude is not None
            and existing_lat is not None
            and existing_lon is not None
        ):

            distance = calculate_distance(
                latitude,
                longitude,
                existing_lat,
                existing_lon
            )

            if distance <= DUPLICATE_RADIUS_METERS:

                duplicates.append({
                    "complaint_id": record["complaint_id"],
                    "status": record["status"],
                    "address": existing_address,
                    "description": record["description"],
                    "distance": round(distance, 1),
                    "match_reason": "Nearby GPS location",
                    "similarity": None
                })

    return duplicates


# =====================================================
# 7. GLOBAL SEMANTIC DUPLICATE DETECTION
# =====================================================

def check_semantic_duplicates(
    description,
    nearby_complaints=None
):

    if nearby_complaints is None:
        nearby_complaints = []

    query = text("""
        SELECT
            complaint_id,
            status,
            address,
            description
        FROM citizen_complaints
        WHERE description IS NOT NULL
          AND TRIM(description) != ''
        ORDER BY created_at DESC
    """)

    with get_engine().connect() as connection:

        records = connection.execute(
            query
        ).mappings().all()

    existing_complaints = [
        {
            "complaint_id": record["complaint_id"],
            "description": record["description"]
        }
        for record in records
    ]

    if not existing_complaints:
        return nearby_complaints

    matches = find_semantic_matches(
        new_description=description,
        existing_complaints=existing_complaints,
        threshold=SEMANTIC_SIMILARITY_THRESHOLD,
        top_k=len(existing_complaints)
    )

    combined = {
        item["complaint_id"]: item
        for item in nearby_complaints
    }

    record_lookup = {
        record["complaint_id"]: record
        for record in records
    }

    for match in matches:

        complaint_id = match["complaint_id"]
        similarity = match["similarity"]

        if complaint_id in combined:

            combined[complaint_id]["similarity"] = similarity

            if "Similar description" not in combined[
                complaint_id
            ]["match_reason"]:

                combined[complaint_id]["match_reason"] += (
                    " + Similar description"
                )

        else:

            record = record_lookup.get(complaint_id)

            if record is None:
                continue

            combined[complaint_id] = {
                "complaint_id": complaint_id,
                "status": record["status"],
                "address": record["address"],
                "description": record["description"],
                "distance": None,
                "match_reason": "Similar description",
                "similarity": similarity
            }

    results = list(combined.values())

    results.sort(
        key=lambda item: item.get("similarity") or 0,
        reverse=True
    )

    return results


# =====================================================
# 8. GENERAL HELPER FUNCTIONS
# =====================================================

def display_value(value, fallback="Not available"):

    if value is None:
        return fallback

    return str(value).strip() or fallback


def get_priority_label(score):

    try:
        score = float(score or 0)
    except (ValueError, TypeError):
        score = 0

    if score >= 80:
        return "Critical"
    elif score >= 65:
        return "High"
    elif score >= 45:
        return "Medium"

    return "Low"


def format_date(value):

    if value is None:
        return "Not available"

    try:
        return pd.to_datetime(value).strftime(
            "%d-%m-%Y %I:%M %p"
        )
    except Exception:
        return str(value)


def normalize_indian_mobile(mobile):

    mobile_digits = re.sub(r"\D", "", mobile or "")

    if (
        len(mobile_digits) == 12
        and mobile_digits.startswith("91")
    ):
        mobile_digits = mobile_digits[2:]

    if not re.fullmatch(r"[6-9]\d{9}", mobile_digits):
        return None

    return "+91" + mobile_digits


def status_icon(status):

    icons = {
        "Submitted": "🔵",
        "Assigned": "🟣",
        "In Progress": "🟠",
        "Resolved": "🟢",
        "Closed": "⚪",
        "Rejected": "🔴"
    }

    return icons.get(status, "🔵")


# =====================================================
# 9. OTP HELPER FUNCTIONS
# =====================================================

def generate_otp():

    return f"{secrets.randbelow(1000000):06d}"


def hash_otp(otp):

    return hashlib.sha256(
        otp.encode("utf-8")
    ).hexdigest()


def mask_email(email):

    if not email or "@" not in email:
        return "unavailable"

    local, domain = email.split("@", 1)
    visible = local[:1] if local else ""
    return f"{visible}***@{domain}"


def send_email_otp(recipient, otp, complaint_id):

    sender = os.getenv("GMAIL_EMAIL", "").strip()
    app_password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "")

    if not sender or not app_password:
        raise ValueError(
            "Gmail settings are missing. Add GMAIL_EMAIL and "
            "GMAIL_APP_PASSWORD to the project .env file."
        )

    message = EmailMessage()
    message["Subject"] = "Your CivicLens complaint verification code"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        f"Your CivicLens verification code is: {otp}\n\n"
        f"Complaint reference: {complaint_id}\n"
        "This code expires in 5 minutes and can be used only once.\n"
        "If you did not request this code, you can ignore this email."
    )

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(sender, app_password)
        smtp.send_message(message)


def clear_otp_session():

    keys = [
        "otp_complaint_id",
        "otp_hash",
        "otp_expires_at",
        "otp_attempts",
        "otp_pending_email",
        "verified_complaint_id"
    ]

    for key in keys:
        st.session_state.pop(key, None)


# =====================================================
# 10. SAVE COMPLAINT
# =====================================================

def save_complaint(payload):

    image_path = UPLOAD_DIR / payload["image_name"]

    priority_result = calculate_priority(
        engine=get_engine(),
        category=payload["ai_category"],
        address=payload["address"],
        latitude=payload["latitude"],
        longitude=payload["longitude"],
        severity=payload["ai_severity"]
    )

    priority_score = priority_result["score"]
    priority_level = priority_result["level"]
    duplicate_reports = priority_result["duplicate_reports"]

    image_path.write_bytes(payload["image_bytes"])

    insert_query = text("""
        INSERT INTO citizen_complaints (
            complaint_id,
            citizen_name,
            citizen_mobile,
            citizen_email,
            complaint_type,
            description,
            photo_path,
            address,
            latitude,
            longitude,
            status,
            ai_category,
            ai_severity,
            ai_confidence,
            priority_score,
            department,
            created_at
        )
        VALUES (
            :complaint_id,
            :citizen_name,
            :citizen_mobile,
            :citizen_email,
            :complaint_type,
            :description,
            :photo_path,
            :address,
            :latitude,
            :longitude,
            'Submitted',
            :ai_category,
            :ai_severity,
            :ai_confidence,
            :priority_score,
            :department,
            :created_at
        )
    """)

    try:

        with get_engine().begin() as connection:

            connection.execute(
                insert_query,
                {
                    "complaint_id": payload["complaint_id"],
                    "citizen_name": payload["citizen_name"],
                    "citizen_mobile": payload["citizen_mobile"],
                    "citizen_email": payload["citizen_email"],
                    "complaint_type": payload["complaint_type"],
                    "description": payload["description"],
                    "photo_path": str(
                        Path("uploads") / payload["image_name"]
                    ),
                    "address": payload["address"],
                    "latitude": payload["latitude"],
                    "longitude": payload["longitude"],
                    "ai_category": payload["ai_category"],
                    "ai_severity": payload["ai_severity"],
                    "ai_confidence": payload["ai_confidence"],
                    "priority_score": priority_score,
                    "department": payload["department"],
                    "created_at": datetime.now()
                }
            )

    except Exception:

        if image_path.exists():
            image_path.unlink()

        raise

    return {
        "complaint_id": payload["complaint_id"],
        "category": payload["ai_category"],
        "department": payload["department"],
        "confidence": payload["ai_confidence"],
        "score": priority_score,
        "level": priority_level,
        "duplicate_reports": duplicate_reports
    }


# =====================================================
# 11. CUSTOM PROFESSIONAL UI DESIGN
# =====================================================

st.markdown("""
<style>

/* Main application */

.stApp {
    background: #f4f7fc;
    color: #1e293b;
}

.block-container {
    max-width: 1250px;
    padding-top: 2rem;
    padding-bottom: 2rem;
}

/* Sidebar */

section[data-testid="stSidebar"] {
    background: #102d50;
}

section[data-testid="stSidebar"] * {
    color: #ffffff;
}

/* Headings */

h1, h2, h3 {
    color: #17365d !important;
    font-weight: 750 !important;
}

h1 {
    letter-spacing: -1px;
}

/* Hero header */

.hero {
    background: linear-gradient(120deg, #12345a, #2563a6);
    padding: 32px 36px;
    border-radius: 20px;
    color: white;
    margin-bottom: 25px;
    box-shadow: 0 8px 25px rgba(23, 54, 93, 0.12);
}

.hero h1 {
    color: white !important;
    font-size: 2.5rem;
    margin-bottom: 5px;
}

.hero p {
    color: #e4efff;
    font-size: 1.05rem;
    margin-bottom: 0;
}

/* Section cards */

.section-card {
    background: white;
    border: 1px solid #e2eaf4;
    border-radius: 15px;
    padding: 20px;
    margin: 12px 0;
}

/* Forms */

div[data-testid="stForm"] {
    background: #ffffff;
    border: 1px solid #e1e8f0;
    border-radius: 16px;
    padding: 22px;
    box-shadow: 0 3px 14px rgba(20, 50, 90, 0.04);
}

/* Input fields */

.stTextInput input,
.stTextArea textarea,
.stSelectbox div[data-baseweb="select"] {
    border-radius: 9px !important;
}

/* Buttons */

.stButton button,
.stFormSubmitButton button {
    border-radius: 9px;
    font-weight: 650;
    min-height: 43px;
    transition: all 0.2s ease;
}

.stButton button:hover,
.stFormSubmitButton button:hover {
    border-color: #2563a6;
    color: #1d4f91;
}

/* Tabs */

.stTabs [data-baseweb="tab-list"] {
    gap: 12px;
    border-bottom: 1px solid #dbe4ef;
}

.stTabs [data-baseweb="tab"] {
    padding: 12px 20px;
    font-weight: 650;
}

/* Metrics */

div[data-testid="stMetric"] {
    background: white;
    border: 1px solid #e2eaf4;
    border-radius: 13px;
    padding: 16px;
}

/* Alerts */

div[data-testid="stAlert"] {
    border-radius: 11px;
}

/* Images */

div[data-testid="stImage"] img {
    border-radius: 12px;
}

/* Footer */

.footer {
    text-align: center;
    padding: 25px 10px;
    margin-top: 35px;
    color: #718096;
    border-top: 1px solid #dce5ef;
    font-size: 0.9rem;
}

.footer strong {
    color: #17365d;
    font-size: 1.1rem;
}

/* Mobile */

@media (max-width: 768px) {
    .block-container {
        padding: 1rem;
    }

    .hero {
        padding: 22px;
    }

    .hero h1 {
        font-size: 2rem;
    }
}

</style>
""", unsafe_allow_html=True)


# =====================================================
# 12. HEADER
# =====================================================

st.markdown("""
<div class="hero">
    <h1>🏙️ CivicLens</h1>
    <p><b>Smart City. Better Living.</b></p>
    <p>
        AI-powered civic complaint management and resolution tracking.
        Report issues, monitor progress and help improve your city.
    </p>
</div>
""", unsafe_allow_html=True)

# Quick information cards

info1, info2, info3 = st.columns(3)

with info1:
    st.markdown(
        '<div class="section-card">📸 <b>Report Issues</b><br>'
        '<small>Upload photographs of civic problems.</small></div>',
        unsafe_allow_html=True
    )

with info2:
    st.markdown(
        '<div class="section-card">🤖 <b>AI-Powered Analysis</b><br>'
        '<small>Automatically classify and prioritize complaints.</small></div>',
        unsafe_allow_html=True
    )

with info3:
    st.markdown(
        '<div class="section-card">🔎 <b>Track Progress</b><br>'
        '<small>Securely monitor complaint updates.</small></div>',
        unsafe_allow_html=True
    )


# =====================================================
# 13. INITIALIZE DATABASE
# =====================================================

try:

    create_table()
    engine = get_engine()

except Exception as e:

    st.error(f"Database connection failed: {e}")
    st.stop()


# =====================================================
# 14. SESSION STATE
# =====================================================

if "pending_complaint" not in st.session_state:
    st.session_state.pending_complaint = None

if "submission_result" not in st.session_state:
    st.session_state.submission_result = None


# =====================================================
# 15. MAIN TABS
# =====================================================

submit_tab, track_tab = st.tabs([
    "📝  Submit Complaint",
    "🔎  Track Complaint"
])


# =====================================================
# TAB 1: SUBMIT COMPLAINT
# =====================================================

with submit_tab:

    st.markdown("## 📍 Report a Civic Issue")

    st.write(
        "Provide the issue details below. Our AI system will "
        "analyse the photograph and help prioritize the complaint."
    )

    # LOCATION DETECTION

    with st.container(border=True):

        st.markdown("### 📍 Your Current Location")

        gps_latitude = None
        gps_longitude = None

        try:

            location = streamlit_geolocation()

            if (
                location
                and location.get("latitude") is not None
                and location.get("longitude") is not None
            ):

                gps_latitude = float(location["latitude"])
                gps_longitude = float(location["longitude"])

                st.success(
                    "Your location has been detected successfully."
                )

                st.caption(
                    "You can use the detected location or enter "
                    "coordinates manually in the complaint form."
                )

            else:

                st.info(
                    "Allow location permission in your browser "
                    "or enter coordinates manually."
                )

        except Exception:

            st.warning(
                "GPS is currently unavailable. You can enter "
                "coordinates manually."
            )

    st.markdown("### 📝 Complaint Information")

    with st.form("citizen_complaint_form"):

        st.markdown("#### 1. Citizen Details")

        col1, col2 = st.columns(2)

        with col1:

            citizen_name = st.text_input(
                "Your Name (optional)",
                placeholder="Enter your name"
            )

        with col2:

            citizen_mobile_input = st.text_input(
                "Mobile Number *",
                placeholder="10-digit Indian mobile number"
            )

        citizen_email_input = st.text_input(
            "Email Address *",
            placeholder="Enter an email address for OTP verification"
        )

        st.divider()

        st.markdown("#### 2. Issue Details")

        complaint_type = st.selectbox(
            "Select Complaint Category",
            [
                "Pothole / Road Damage",
                "Garbage / Waste",
                "Water Leakage",
                "Waterlogging / Drainage",
                "Broken Streetlight",
                "Damaged Footpath",
                "Open Manhole",
                "Other"
            ]
        )

        description = st.text_area(
            "Describe the Problem *",
            placeholder=(
                "Explain what happened, how serious the issue is "
                "and any other useful details..."
            ),
            height=120
        )

        uploaded_file = st.file_uploader(
            "Upload Issue Photograph *",
            type=["jpg", "jpeg", "png"],
            help="Upload a clear photograph. Maximum size: 5 MB."
        )

        if uploaded_file is not None:

            st.image(
                uploaded_file.getvalue(),
                caption="Complaint photograph preview",
                use_container_width=True
            )

        st.divider()

        st.markdown("#### 3. Location Details")

        address = st.text_input(
            "Street / Area / Ward / City *",
            placeholder="Example: Kukatpally, Hyderabad"
        )

        col1, col2 = st.columns(2)

        with col1:

            latitude_input = st.text_input(
                "Latitude (optional)",
                value=(
                    f"{gps_latitude:.7f}"
                    if gps_latitude is not None
                    else ""
                )
            )

        with col2:

            longitude_input = st.text_input(
                "Longitude (optional)",
                value=(
                    f"{gps_longitude:.7f}"
                    if gps_longitude is not None
                    else ""
                )
            )

        st.caption(
            "Your GPS coordinates are used internally for "
            "location-based duplicate detection and prioritization."
        )

        st.divider()

        submitted = st.form_submit_button(
            "🚀 Submit Civic Complaint",
            use_container_width=True,
            type="primary"
        )

    # PROCESS SUBMISSION

    if submitted:

        st.session_state.pending_complaint = None
        st.session_state.submission_result = None

        if not description.strip():
            st.error("Please describe the civic issue.")
            st.stop()

        if not address.strip():
            st.error("Please enter the issue location.")
            st.stop()

        citizen_mobile = normalize_indian_mobile(
            citizen_mobile_input
        )

        if citizen_mobile is None:
            st.error(
                "Please enter a valid 10-digit Indian mobile number."
            )
            st.stop()

        citizen_email = citizen_email_input.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", citizen_email):
            st.error("Please enter a valid email address.")
            st.stop()

        if uploaded_file is None:
            st.error("Please upload a photograph.")
            st.stop()

        if uploaded_file.size > 5 * 1024 * 1024:
            st.error("Image must be smaller than 5 MB.")
            st.stop()

        try:

            latitude = (
                float(latitude_input)
                if latitude_input.strip()
                else None
            )

            longitude = (
                float(longitude_input)
                if longitude_input.strip()
                else None
            )

            if (latitude is None) != (longitude is None):
                raise ValueError("Enter both coordinates.")

            if latitude is not None:

                if not -90 <= latitude <= 90:
                    raise ValueError("Invalid latitude.")

                if not -180 <= longitude <= 180:
                    raise ValueError("Invalid longitude.")

        except ValueError as e:

            st.error(str(e))
            st.stop()

        extension = Path(uploaded_file.name).suffix.lower()

        if extension not in [".jpg", ".jpeg", ".png"]:
            st.error("Invalid image format.")
            st.stop()

        image_bytes = uploaded_file.getvalue()

        complaint_id = (
            "CIV-" + uuid.uuid4().hex[:10].upper()
        )

        image_name = complaint_id + extension

        # AI IMAGE ANALYSIS

        st.markdown("### 🤖 AI Image Analysis")

        ai_category = complaint_type
        ai_department = "Manual review"
        ai_confidence = None
        ai_severity = "Needs human review"

        try:

            with st.spinner(
                "AI is analysing your photograph..."
            ):

                ai_result = analyze_civic_image(image_bytes)

            ai_category = ai_result["category"]
            ai_department = ai_result["department"]
            ai_confidence = float(ai_result["confidence"])
            ai_severity = ai_result.get(
                "severity",
                "Needs human review"
            )

            st.success("AI image analysis completed!")

            col1, col2 = st.columns(2)

            with col1:
                st.metric("Detected Category", ai_category)

            with col2:
                st.metric("Suggested Department", ai_department)

            st.caption(
                f"AI similarity score: {ai_confidence * 100:.2f}%"
            )

        except Exception as e:

            st.warning(
                "AI analysis unavailable. Manual category will be used. "
                f"Details: {e}"
            )

        # PREPARE PAYLOAD

        payload = {
            "complaint_id": complaint_id,
            "citizen_name": citizen_name.strip() or None,
            "citizen_mobile": citizen_mobile,
            "citizen_email": citizen_email,
            "complaint_type": complaint_type,
            "description": description.strip(),
            "address": address.strip(),
            "latitude": latitude,
            "longitude": longitude,
            "image_bytes": image_bytes,
            "image_name": image_name,
            "ai_category": ai_category,
            "ai_department": ai_department,
            "ai_severity": ai_severity,
            "ai_confidence": ai_confidence,
            "department": ai_department
        }

        # DUPLICATE DETECTION

        try:

            with st.spinner(
                "Checking existing complaints by location..."
            ):

                duplicates = find_nearby_complaint_details(
                    category=ai_category,
                    address=address.strip(),
                    latitude=latitude,
                    longitude=longitude
                )

            try:

                with st.spinner(
                    "AI is comparing complaint descriptions..."
                ):

                    duplicates = check_semantic_duplicates(
                        description=description.strip(),
                        nearby_complaints=duplicates
                    )

            except Exception as semantic_error:

                st.warning(
                    "Global semantic analysis was unavailable. "
                    "Location-based checking will continue. "
                    f"Details: {semantic_error}"
                )

            if duplicates:

                st.session_state.pending_complaint = {
                    "payload": payload,
                    "duplicates": duplicates
                }

            else:

                with st.spinner("Submitting your complaint..."):

                    result = save_complaint(payload)

                st.session_state.submission_result = result

                st.rerun()

        except Exception as e:

            st.error(
                f"Complaint checking or submission failed: {e}"
            )

    # DUPLICATE WARNING

    pending = st.session_state.pending_complaint

    if pending:

        payload = pending["payload"]
        duplicates = pending["duplicates"]

        st.divider()

        st.warning(
            f"{len(duplicates)} possible duplicate complaint(s) found."
        )

        st.markdown("### 🔍 Existing Similar Complaints")

        st.write(
            f"AI Category: **{payload['ai_category']}**"
        )

        st.caption(
            f"Location search radius: {DUPLICATE_RADIUS_METERS} metres"
        )

        for item in duplicates:

            with st.container(border=True):

                st.write(
                    "**Existing Complaint ID:**",
                    item["complaint_id"]
                )

                st.write(
                    "**Current Status:**",
                    display_value(item["status"])
                )

                st.write(
                    "**Reported Address:**",
                    display_value(item["address"])
                )

                st.write(
                    "**Match Reason:**",
                    item["match_reason"]
                )

                if item["distance"] is not None:

                    st.write(
                        f"**Distance:** {item['distance']} metres"
                    )

                if item.get("similarity") is not None:

                    st.metric(
                        "Semantic Similarity",
                        f"{item['similarity']:.2f}%"
                    )

                    st.progress(
                        max(
                            0.0,
                            min(
                                1.0,
                                item["similarity"] / 100
                            )
                        )
                    )

        st.info(
            "These complaints may concern the same issue. "
            "Review them before continuing. You can still submit "
            "if this is a separate issue."
        )

        col1, col2 = st.columns(2)

        with col1:

            if st.button(
                "✅ Continue Anyway",
                use_container_width=True
            ):

                try:

                    with st.spinner("Submitting your complaint..."):

                        result = save_complaint(payload)

                    st.session_state.submission_result = result
                    st.session_state.pending_complaint = None

                    st.rerun()

                except Exception as e:

                    st.error(
                        f"Could not submit complaint: {e}"
                    )

        with col2:

            if st.button(
                "❌ Cancel Submission",
                use_container_width=True
            ):

                st.session_state.pending_complaint = None

                st.info(
                    "Submission cancelled. No new complaint was created."
                )

                st.rerun()

    # SUCCESS DISPLAY

    result = st.session_state.submission_result

    if result:

        st.divider()

        st.success("Your complaint has been submitted successfully!")

        st.balloons()

        with st.container(border=True):

            st.markdown("### 🎉 Complaint Registered")

            st.write("Your complaint reference number:")

            st.code(result["complaint_id"])

            st.info(
                "Save this reference number. You will need it "
                "to track your complaint."
            )

            col1, col2 = st.columns(2)

            with col1:
                st.metric("AI Category", result["category"])

            with col2:
                st.metric("Department", result["department"])

            if result["confidence"] is not None:

                st.metric(
                    "AI Similarity Score",
                    f"{result['confidence'] * 100:.2f}%"
                )

            st.markdown("### 🚦 Complaint Priority")

            col1, col2 = st.columns(2)

            with col1:

                st.metric(
                    "Priority Score",
                    f"{result['score']}/100"
                )

            with col2:

                st.metric(
                    "Priority Level",
                    result["level"]
                )

            st.progress(
                max(
                    0,
                    min(1, float(result["score"]) / 100)
                )
            )

            st.write(
                "Similar reports detected: "
                f"{result['duplicate_reports']}"
            )

            st.caption(
                "Priority is an initial rule-based estimate. "
                "Officials must verify urgency and safety."
            )


# =====================================================
# TAB 2: TRACK COMPLAINT WITH OTP
# =====================================================

with track_tab:

    st.markdown("## 🔎 Track Your Complaint")

    st.write(
        "Enter your complaint reference number to securely "
        "view its current status and department updates."
    )

    st.info(
        "Email verification is required before complaint details "
        "can be displayed. An OTP will be sent to the email address "
        "registered when the complaint was submitted."
    )

    # REQUEST OTP

    with st.container(border=True):

        st.markdown("### 1. Complaint Reference")

        with st.form("track_complaint_form"):

            tracking_id = st.text_input(
                "Complaint Reference Number",
                placeholder="Example: CIV-E37C5D4807"
            )

            track_button = st.form_submit_button(
                "📧 Send Email Verification OTP",
                use_container_width=True,
                type="primary"
            )

    if track_button:

        clear_otp_session()

        complaint_id = tracking_id.strip().upper()

        if not complaint_id:

            st.error(
                "Please enter your complaint reference number."
            )

        else:

            try:

                complaint = get_complaint(complaint_id)

                if complaint is None:

                    st.error(
                        "Complaint not found. Please check "
                        "your reference number."
                    )

                elif not complaint.get("citizen_email"):

                    st.error(
                        "This complaint has no registered email address. "
                        "Email OTP verification is unavailable."
                    )

                else:

                    otp = generate_otp()

                    # Send first. Do not create an active OTP session
                    # unless the email provider accepts the message.
                    with st.spinner("Sending verification email..."):
                        send_email_otp(
                            complaint["citizen_email"],
                            otp,
                            complaint_id
                        )

                    st.session_state.otp_complaint_id = complaint_id
                    st.session_state.otp_hash = hash_otp(otp)
                    st.session_state.otp_expires_at = (
                        time.time() + OTP_EXPIRY_SECONDS
                    )
                    st.session_state.otp_attempts = 0
                    st.session_state.otp_pending_email = mask_email(
                        complaint["citizen_email"]
                    )

                    st.success("Verification OTP sent successfully.")
                    st.info(
                        "Check the registered email inbox "
                        f"{st.session_state.otp_pending_email}. "
                        "Also check the spam folder."
                    )

            except Exception as e:

                clear_otp_session()
                st.error(
                    "Unable to send the verification email. "
                    "Check your Gmail settings and internet connection. "
                    f"Details: {e}"
                )

    # OTP FORM

    if st.session_state.get("otp_complaint_id"):

        st.divider()

        st.markdown("### 2. Verify Your Email Address")

        st.write(
            "Enter the six-digit OTP sent to your registered email address."
        )

        if time.time() > st.session_state.get(
            "otp_expires_at", 0
        ):

            st.error(
                "Your OTP has expired. Enter your complaint ID "
                "again to generate a new OTP."
            )

            clear_otp_session()

        else:

            with st.form("otp_verification_form"):

                entered_otp = st.text_input(
                    "Enter 6-digit OTP",
                    max_chars=6,
                    placeholder="Enter verification code"
                )

                verify_button = st.form_submit_button(
                    "✅ Verify OTP",
                    use_container_width=True,
                    type="primary"
                )

            if verify_button:

                if not re.fullmatch(r"\d{6}", entered_otp.strip()):

                    st.error(
                        "Please enter a valid 6-digit OTP."
                    )

                else:

                    st.session_state.otp_attempts += 1

                    entered_hash = hash_otp(
                        entered_otp.strip()
                    )

                    stored_hash = st.session_state.otp_hash

                    if time.time() > st.session_state.otp_expires_at:

                        st.error(
                            "OTP expired. Please request a new OTP."
                        )

                        clear_otp_session()

                    elif hmac.compare_digest(
                        entered_hash,
                        stored_hash
                    ):

                        verified_id = (
                            st.session_state.otp_complaint_id
                        )

                        verified_record = get_complaint(
                            verified_id
                        )

                        if verified_record is None:

                            clear_otp_session()

                            st.error(
                                "Complaint record could not be found."
                            )

                        else:

                            st.session_state.verified_complaint_id = (
                                verified_id
                            )

                            for key in [
                                "otp_complaint_id",
                                "otp_hash",
                                "otp_expires_at",
                                "otp_attempts",
                                "otp_pending_email"
                            ]:

                                st.session_state.pop(key, None)

                            st.success(
                                "Email address verified successfully!"
                            )

                    else:

                        remaining = (
                            MAX_OTP_ATTEMPTS
                            - st.session_state.otp_attempts
                        )

                        if remaining <= 0:

                            clear_otp_session()

                            st.error(
                                "Maximum OTP attempts reached. "
                                "Enter your complaint ID again "
                                "to restart verification."
                            )

                        else:

                            st.error(
                                f"Incorrect OTP. {remaining} "
                                "attempt(s) remaining."
                            )

    # VERIFIED COMPLAINT DETAILS

    verified_id = st.session_state.get(
        "verified_complaint_id"
    )

    if verified_id:

        try:

            complaint = get_complaint(verified_id)

            if complaint is None:

                st.warning("Complaint record not found.")

                st.session_state.pop(
                    "verified_complaint_id",
                    None
                )

            else:

                st.divider()

                st.success(
                    "Identity verification complete. "
                    "Your complaint details are now available."
                )

                # COMPLAINT DETAILS

                with st.container(border=True):

                    st.markdown("### 📋 Complaint Details")

                    st.write(
                        "**Reference Number:**",
                        complaint["complaint_id"]
                    )

                    st.write(
                        "**Citizen:**",
                        display_value(
                            complaint["citizen_name"],
                            "Anonymous Citizen"
                        )
                    )

                    st.write(
                        "**Issue:**",
                        display_value(complaint["complaint_type"])
                    )

                    st.write(
                        "**AI Category:**",
                        display_value(complaint["ai_category"])
                    )

                    st.write(
                        "**Location:**",
                        display_value(complaint["address"])
                    )

                    st.write(
                        "**Description:**",
                        display_value(complaint["description"])
                    )

                    st.write(
                        "**Submitted On:**",
                        format_date(complaint["created_at"])
                    )

                # STATUS

                st.markdown("### 🚦 Complaint Progress")

                current_status = display_value(
                    complaint["status"],
                    "Submitted"
                )

                st.subheader(
                    f"{status_icon(current_status)} {current_status}"
                )

                st.write(
                    "**Assigned Department:**",
                    display_value(
                        complaint["department"],
                        "Awaiting assignment"
                    )
                )

                st.write(
                    "**Last Updated:**",
                    format_date(complaint["updated_at"])
                )

                # STATUS TIMELINE

                status_sequence = [
                    "Submitted",
                    "Assigned",
                    "In Progress",
                    "Resolved"
                ]

                if current_status == "Rejected":
                    st.error("This complaint has been rejected.")

                elif current_status == "Closed":
                    st.info("This complaint has been closed.")

                else:

                    if current_status in status_sequence:

                        current_index = status_sequence.index(
                            current_status
                        )

                        for index, step in enumerate(status_sequence):

                            if index < current_index:
                                icon = "🟢"
                                label = "Completed"

                            elif index == current_index:
                                icon = "🔵"
                                label = "Current stage"

                            else:
                                icon = "⚪"
                                label = "Pending"

                            st.markdown(
                                f"{icon} **{step}** — {label}"
                            )

                        st.progress(
                            (current_index + 1) / len(status_sequence)
                        )

                    else:

                        st.info(
                            "Your complaint is being monitored "
                            "by the municipal administration."
                        )

                if current_status in ["Resolved", "Closed"]:

                    st.success(
                        "Your complaint has been marked as resolved."
                    )

                    st.write(
                        "**Resolved On:**",
                        format_date(complaint["resolved_at"])
                    )

                elif current_status == "Rejected":

                    st.error(
                        "Please check the department remarks below."
                    )

                else:

                    st.info(
                        "Your complaint is being monitored "
                        "by the municipal administration."
                    )

                # PRIORITY

                st.divider()

                st.markdown("### 🤖 AI Priority Assessment")

                priority_score = float(
                    complaint["priority_score"] or 0
                )

                col1, col2 = st.columns(2)

                with col1:

                    st.metric(
                        "Priority Score",
                        f"{priority_score:.0f}/100"
                    )

                with col2:

                    st.metric(
                        "Priority Level",
                        get_priority_label(priority_score)
                    )

                st.progress(
                    max(
                        0,
                        min(1, priority_score / 100)
                    )
                )

                # DEPARTMENT REMARKS

                st.divider()

                st.markdown("### 📝 Department Remarks")

                remarks = complaint["resolution_remarks"]

                if remarks and str(remarks).strip():

                    st.info(str(remarks))

                else:

                    st.caption(
                        "No department remarks have been added yet."
                    )

                # UPDATE HISTORY

                st.divider()

                st.markdown("### 🕒 Complaint Update History")

                history = get_complaint_history(
                    complaint["complaint_id"]
                )

                if history is None:

                    st.caption(
                        "Update history is not available."
                    )

                elif not history:

                    st.info(
                        "No administrator updates recorded yet."
                    )

                else:

                    for index, item in enumerate(history):

                        with st.container(border=True):

                            st.markdown(
                                f"**Update {index + 1}**"
                            )

                            st.write(
                                "Previous Status:",
                                display_value(item["old_status"])
                            )

                            st.write(
                                "New Status:",
                                display_value(item["new_status"])
                            )

                            st.write(
                                "Department:",
                                display_value(item["assigned_department"])
                            )

                            if item["remarks"]:

                                st.write(
                                    "Remarks:",
                                    item["remarks"]
                                )

                            st.caption(
                                format_date(item["updated_at"])
                            )

                # STOP VIEWING

                st.divider()

                if st.button(
                    "🔒 Stop Viewing Complaint",
                    use_container_width=True
                ):

                    clear_otp_session()

                    st.rerun()

        except Exception as e:

            st.error(
                f"Unable to display tracking information: {e}"
            )


# =====================================================
# 16. FOOTER
# =====================================================

st.markdown("""
<div class="footer">
    <strong>🏙️ CivicLens</strong><br>
    AI-Powered Smart City Complaint &amp; Resolution Analytics<br>
    Hyderabad, India<br>
    <small>Building cleaner, safer and smarter communities.</small>
</div>
""", unsafe_allow_html=True)
