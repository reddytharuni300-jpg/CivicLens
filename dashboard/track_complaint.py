
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, text


# =====================================================
# CIVICLENS - CITIZEN TRACKING & FEEDBACK
# =====================================================

st.set_page_config(
    page_title="CivicLens | Track Complaint",
    page_icon="🔍",
    layout="centered"
)

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)


# =====================================================
# DATABASE CONNECTION
# =====================================================

@st.cache_resource
def get_engine():

    required = ["DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME"]

    missing = [key for key in required if not os.getenv(key)]

    if missing:
        raise ValueError(
            "Missing database settings: " + ", ".join(missing)
        )

    url = URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME")
    )

    return create_engine(url, pool_pre_ping=True)


# =====================================================
# FETCH COMPLAINT
# =====================================================

def get_complaint(complaint_id):

    query = text("""
        SELECT
            complaint_id,
            complaint_type,
            status,
            ai_category,
            ai_severity,
            ai_confidence,
            priority_score,
            department,
            created_at,
            updated_at,
            resolved_at,
            resolution_remarks
        FROM citizen_complaints
        WHERE complaint_id = :complaint_id
        LIMIT 1
    """)

    with get_engine().connect() as connection:

        result = connection.execute(
            query,
            {"complaint_id": complaint_id}
        ).mappings().first()

    return dict(result) if result else None


# =====================================================
# FETCH COMPLAINT HISTORY
# =====================================================

def get_complaint_history(complaint_id):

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

        result = connection.execute(
            query,
            {"complaint_id": complaint_id}
        ).mappings().all()

    return [dict(row) for row in result]


# =====================================================
# CHECK EXISTING FEEDBACK
# =====================================================

def get_existing_feedback(complaint_id):

    query = text("""
        SELECT rating, feedback, submitted_at
        FROM complaint_feedback
        WHERE complaint_id = :complaint_id
        LIMIT 1
    """)

    with get_engine().connect() as connection:

        result = connection.execute(
            query,
            {"complaint_id": complaint_id}
        ).mappings().first()

    return dict(result) if result else None


# =====================================================
# SUBMIT FEEDBACK
# =====================================================

def submit_feedback(complaint_id, rating, feedback):

    with get_engine().begin() as connection:

        # Verify complaint is still resolved
        complaint = connection.execute(
            text("""
                SELECT status
                FROM citizen_complaints
                WHERE complaint_id = :complaint_id
                FOR UPDATE
            """),
            {"complaint_id": complaint_id}
        ).mappings().first()

        if not complaint:
            raise ValueError("Complaint not found.")

        if str(complaint["status"]).strip().lower() not in [
            "resolved", "closed"
        ]:
            raise ValueError(
                "Feedback is available only for resolved complaints."
            )

        # Unique complaint_id prevents duplicate submissions
        connection.execute(
            text("""
                INSERT INTO complaint_feedback (
                    complaint_id,
                    rating,
                    feedback
                )
                VALUES (
                    :complaint_id,
                    :rating,
                    :feedback
                )
            """),
            {
                "complaint_id": complaint_id,
                "rating": rating,
                "feedback": feedback
            }
        )


# =====================================================
# DATE FORMAT
# =====================================================

def format_date(value):

    if value is None:
        return "Not available"

    return value.strftime("%d-%m-%Y %I:%M %p")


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
    padding: 16px;
    border-radius: 12px;
    border: 1px solid #e2e8f0;
}
</style>
""", unsafe_allow_html=True)


# =====================================================
# HEADER
# =====================================================

st.title("🏙️ CivicLens")
st.subheader("🔍 Track Your Complaint")

st.write(
    "Enter your complaint reference number "
    "to check its latest status and submit feedback."
)

st.info(
    "Your complaint reference number was generated "
    "when you submitted your complaint."
)


# =====================================================
# TRACKING FORM
# =====================================================

with st.form("tracking_form"):

    complaint_id = st.text_input(
        "Complaint Reference Number",
        placeholder="Example: CIV-ABC1234567"
    )

    track_button = st.form_submit_button(
        "🔍 Track Complaint",
        use_container_width=True
    )


# =====================================================
# FETCH COMPLAINT
# =====================================================

if track_button:

    if not complaint_id.strip():

        st.warning("Please enter your complaint reference number.")

    else:

        complaint_id = complaint_id.strip().upper()

        try:

            with st.spinner("Searching for your complaint..."):

                complaint = get_complaint(complaint_id)

                if complaint:

                    history = get_complaint_history(complaint_id)

                    existing_feedback = get_existing_feedback(
                        complaint_id
                    )

                    st.session_state["tracked_complaint"] = complaint
                    st.session_state["complaint_history"] = history
                    st.session_state["existing_feedback"] = existing_feedback

                else:

                    st.session_state.pop("tracked_complaint", None)
                    st.session_state.pop("complaint_history", None)
                    st.session_state.pop("existing_feedback", None)

                    st.error(
                        "Complaint not found. Please check your reference number."
                    )

        except Exception as error:

            st.error(f"Unable to retrieve complaint: {error}")


# =====================================================
# DISPLAY COMPLAINT
# =====================================================

if "tracked_complaint" in st.session_state:

    complaint = st.session_state["tracked_complaint"]
    history = st.session_state.get("complaint_history", [])
    existing_feedback = st.session_state.get("existing_feedback")

    complaint_id = complaint["complaint_id"]

    st.success("Complaint record found!")

    st.divider()

    # -------------------------------------------------
    # COMPLAINT DETAILS
    # -------------------------------------------------

    st.markdown("## 📋 Complaint Details")

    st.code(complaint_id)

    col1, col2 = st.columns(2)

    with col1:

        st.metric(
            "Complaint Category",
            complaint["complaint_type"] or "Unknown"
        )

    with col2:

        st.metric(
            "AI Category",
            complaint["ai_category"] or "Pending analysis"
        )

    st.write(
        "**Assigned Department:**",
        complaint["department"] or "Not assigned"
    )

    st.write(
        "**Submitted On:**",
        format_date(complaint["created_at"])
    )

    st.divider()

    # -------------------------------------------------
    # STATUS
    # -------------------------------------------------

    status = str(
        complaint["status"] or "Submitted"
    ).strip()

    status_normalized = status.lower()

    st.markdown("## 🚦 Current Complaint Status")

    if status_normalized in ["resolved", "closed"]:

        st.success("✅ Complaint Resolved")
        st.progress(1.0)

        st.write("Your complaint has been marked as resolved.")

    elif status_normalized in [
        "in progress", "processing", "assigned"
    ]:

        st.info("🔧 Complaint In Progress")
        st.progress(0.65)

        st.write("Your complaint is being processed.")

    elif status_normalized in ["rejected", "invalid"]:

        st.error("❌ Complaint Rejected")

    else:

        st.warning("⏳ Complaint Submitted / Pending")
        st.progress(0.25)

        st.write("Your complaint is awaiting further action.")

    st.write(f"**Database Status:** {status}")

    st.write(
        "**Last Updated:**",
        format_date(complaint["updated_at"])
    )

    if complaint["resolved_at"]:

        st.write(
            "**Resolved On:**",
            format_date(complaint["resolved_at"])
        )

    st.divider()

    # -------------------------------------------------
    # NOTIFICATIONS
    # -------------------------------------------------

    st.markdown("## 🔔 Complaint Notifications")

    if history:

        st.caption(
            f"{len(history)} administrative update(s) recorded."
        )

        for update in history:

            st.info(
                f"""
                **🔔 Complaint Update**

                **Status:** {update["new_status"] or "Updated"}

                **Department:** {update["assigned_department"] or "Not assigned"}

                **Remarks:** {update["remarks"] or "No additional remarks."}

                **Updated:** {format_date(update["updated_at"])}
                """
            )

    else:

        st.info("No administrative updates yet.")

    if complaint["resolution_remarks"]:

        st.markdown("### 📝 Resolution Remarks")

        st.success(complaint["resolution_remarks"])

    st.divider()

    # -------------------------------------------------
    # AI ANALYSIS
    # -------------------------------------------------

    st.markdown("## 🤖 AI Complaint Analysis")

    col1, col2 = st.columns(2)

    priority_score = complaint["priority_score"]

    with col1:

        st.metric(
            "Priority Score",
            f"{float(priority_score):.0f}/100"
            if priority_score is not None else "Unavailable"
        )

    with col2:

        st.metric(
            "AI Severity",
            complaint["ai_severity"] or "Needs review"
        )

    confidence = complaint["ai_confidence"]

    if confidence is not None:

        st.metric(
            "AI Similarity Score",
            f"{float(confidence) * 100:.2f}%"
        )

    st.caption(
        "AI scores are automated estimates and require "
        "municipal verification."
    )

    st.divider()

    # -------------------------------------------------
    # PROGRESS TIMELINE
    # -------------------------------------------------

    st.markdown("## 📍 Complaint Progress")

    st.success(
        f"1. Complaint submitted — {format_date(complaint['created_at'])}"
    )

    if history:

        for update in reversed(history):

            st.info(
                f"{update['new_status'] or 'Updated'} — "
                f"{format_date(update['updated_at'])}"
            )

    else:

        st.warning("Awaiting administrative action.")

    if status_normalized in ["resolved", "closed"]:

        st.success("✅ Complaint successfully resolved!")

    # -------------------------------------------------
    # NEW: CITIZEN FEEDBACK
    # -------------------------------------------------

    st.divider()

    st.markdown("## ⭐ Citizen Feedback & Rating")

    if status_normalized not in ["resolved", "closed"]:

        st.info(
            "You can submit your feedback after your complaint "
            "has been resolved."
        )

    elif existing_feedback:

        st.success("Thank you! Your feedback has already been submitted.")

        st.write(
            "**Your Rating:**",
            "⭐" * int(existing_feedback["rating"])
        )

        st.write(
            "**Your Feedback:**",
            existing_feedback["feedback"] or "No comment provided."
        )

        st.caption(
            f"Submitted: {format_date(existing_feedback['submitted_at'])}"
        )

    else:

        st.write(
            "Your feedback helps improve municipal services."
        )

        with st.form("citizen_feedback_form"):

            rating = st.select_slider(
                "How satisfied are you with the resolution?",
                options=[1, 2, 3, 4, 5],
                value=5,
                format_func=lambda value: (
                    f"{value} ⭐ - " + {
                        1: "Very Poor",
                        2: "Poor",
                        3: "Average",
                        4: "Good",
                        5: "Excellent"
                    }[value]
                )
            )

            feedback_text = st.text_area(
                "Write your feedback",
                placeholder="Share your experience with the resolution...",
                max_chars=1000
            )

            feedback_button = st.form_submit_button(
                "⭐ Submit Feedback",
                use_container_width=True
            )

        if feedback_button:

            try:

                submit_feedback(
                    complaint_id=complaint_id,
                    rating=int(rating),
                    feedback=feedback_text.strip()
                )

                st.session_state["existing_feedback"] = {
                    "rating": int(rating),
                    "feedback": feedback_text.strip(),
                    "submitted_at": None
                }

                st.success(
                    "Thank you! Your feedback has been submitted successfully."
                )

                st.rerun()

            except Exception as error:

                if "Duplicate entry" in str(error):
                    st.warning(
                        "Feedback has already been submitted for this complaint."
                    )
                    st.session_state["existing_feedback"] = (
                        get_existing_feedback(complaint_id)
                    )
                    st.rerun()

                else:
                    st.error(f"Unable to submit feedback: {error}")


# =====================================================
# FOOTER
# =====================================================

st.divider()

st.markdown("""
<div style="text-align:center;color:#718096;">
    <b>CivicLens</b><br>
    Smart City Complaint & Resolution Analytics<br>
    Citizen Support Portal
</div>
""", unsafe_allow_html=True)
