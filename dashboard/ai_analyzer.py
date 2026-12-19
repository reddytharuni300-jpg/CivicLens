
import streamlit as st
import torch

from PIL import Image, UnidentifiedImageError
from io import BytesIO
from transformers import pipeline


# =====================================================
# 1. CIVIC ISSUE LABELS
# =====================================================

CIVIC_LABELS = [
    "a photograph showing a pothole in a damaged road",
    "a photograph showing cracked and damaged road infrastructure",
    "a photograph showing garbage dumped on a public street",
    "a photograph showing an overflowing municipal garbage bin",
    "a photograph showing waterlogging on an urban road",
    "a photograph showing severe urban street flooding",
    "a photograph showing a broken or damaged streetlight",
    "a photograph showing a broken pedestrian footpath",
    "a photograph showing an uncovered or open manhole",
    "a photograph showing water leaking from a public pipeline",
    "a photograph showing a blocked roadside drainage system",
    "a photograph showing damaged public infrastructure"
]


# =====================================================
# 2. CATEGORY AND DEPARTMENT MAPPING
# =====================================================

CATEGORY_MAPPING = {
    CIVIC_LABELS[0]: ("Pothole / Road Damage", "Roads"),
    CIVIC_LABELS[1]: ("Pothole / Road Damage", "Roads"),
    CIVIC_LABELS[2]: ("Garbage / Waste", "Sanitation"),
    CIVIC_LABELS[3]: ("Garbage / Waste", "Sanitation"),
    CIVIC_LABELS[4]: ("Waterlogging / Drainage", "Drainage"),
    CIVIC_LABELS[5]: ("Waterlogging / Drainage", "Drainage"),
    CIVIC_LABELS[6]: ("Broken Streetlight", "Electrical"),
    CIVIC_LABELS[7]: ("Damaged Footpath", "Roads"),
    CIVIC_LABELS[8]: ("Open Manhole", "Drainage"),
    CIVIC_LABELS[9]: ("Water Leakage", "Water Supply"),
    CIVIC_LABELS[10]: ("Waterlogging / Drainage", "Drainage"),
    CIVIC_LABELS[11]: ("Other", "General Administration")
}


# =====================================================
# 3. MODEL CONFIGURATION
# =====================================================

MODEL_NAME = "openai/clip-vit-base-patch32"

# CLIP scores are relative similarity scores, not calibrated
# probabilities or guarantees of classification correctness.

MIN_CONFIDENCE = 0.30
MIN_CONFIDENCE_MARGIN = 0.05


# =====================================================
# 4. LOAD AI MODEL
# =====================================================

@st.cache_resource(show_spinner=False)
def load_ai_model():

    try:

        device = 0 if torch.cuda.is_available() else -1

        classifier = pipeline(
            task="zero-shot-image-classification",
            model=MODEL_NAME,
            device=device
        )

        return classifier

    except Exception as error:

        raise RuntimeError(
            "Unable to load the CLIP AI model. "
            "Check your internet connection and dependencies. "
            f"Details: {error}"
        )


# =====================================================
# 5. IMAGE VALIDATION
# =====================================================

def prepare_image(image_bytes):

    if not image_bytes:
        raise ValueError("Uploaded image is empty.")

    try:

        image = Image.open(BytesIO(image_bytes))

        image.verify()

        image = Image.open(
            BytesIO(image_bytes)
        ).convert("RGB")

        if image.width < 50 or image.height < 50:

            raise ValueError(
                "Image resolution is too small. "
                "Please upload a clearer photograph."
            )

        if image.width > 6000 or image.height > 6000:

            raise ValueError(
                "Image dimensions are too large. "
                "Please upload a smaller photograph."
            )

        return image

    except (UnidentifiedImageError, OSError):

        raise ValueError(
            "Invalid image file. Please upload a valid JPG or PNG."
        )


# =====================================================
# 6. CONFIDENCE ANALYSIS
# =====================================================

def evaluate_confidence(predictions):

    if not predictions:
        return {
            "confidence_level": "Unknown",
            "needs_review": True,
            "review_reason": "No predictions returned."
        }

    best_score = float(predictions[0]["score"])

    second_score = (
        float(predictions[1]["score"])
        if len(predictions) > 1
        else 0.0
    )

    margin = best_score - second_score

    if best_score < MIN_CONFIDENCE:

        return {
            "confidence_level": "Low",
            "needs_review": True,
            "review_reason": (
                "The model similarity score is low. "
                "Manual category verification is recommended."
            ),
            "confidence_margin": round(margin, 4)
        }

    if margin < MIN_CONFIDENCE_MARGIN:

        return {
            "confidence_level": "Moderate",
            "needs_review": True,
            "review_reason": (
                "Multiple categories have similar model scores. "
                "An administrator should verify the prediction."
            ),
            "confidence_margin": round(margin, 4)
        }

    return {
        "confidence_level": "Higher relative confidence",
        "needs_review": False,
        "review_reason": (
            "The leading category is clearly ahead of the "
            "next prediction, but administrator verification "
            "is still recommended."
        ),
        "confidence_margin": round(margin, 4)
    }


# =====================================================
# 7. PRELIMINARY SEVERITY ESTIMATION
# =====================================================

def estimate_severity(category):

    # These are preliminary category-based triage levels.
    # They are NOT measurements of actual physical damage.

    severity_mapping = {
        "Open Manhole": "High - Immediate Inspection Recommended",
        "Waterlogging / Drainage": "High - Inspection Recommended",
        "Pothole / Road Damage": "Moderate - Inspection Required",
        "Water Leakage": "Moderate - Inspection Required",
        "Broken Streetlight": "Moderate - Inspection Required",
        "Garbage / Waste": "Moderate - Inspection Required",
        "Damaged Footpath": "Moderate - Inspection Required",
        "Other": "Unassessed - Human Review Required"
    }

    return severity_mapping.get(
        category,
        "Unassessed - Human Review Required"
    )


# =====================================================
# 8. ANALYSE CIVIC IMAGE
# =====================================================

def analyze_civic_image(image_bytes):

    # Validate image
    image = prepare_image(image_bytes)

    # Load model
    classifier = load_ai_model()

    try:

        predictions = classifier(
            image,
            candidate_labels=CIVIC_LABELS
        )

    except Exception as error:

        raise RuntimeError(
            f"AI image analysis failed: {error}"
        )

    if not predictions:

        raise ValueError(
            "The AI model returned no predictions."
        )

    # Sort predictions
    predictions = sorted(
        predictions,
        key=lambda item: float(item["score"]),
        reverse=True
    )

    best_prediction = predictions[0]

    predicted_label = best_prediction["label"]
    confidence = float(best_prediction["score"])

    if predicted_label not in CATEGORY_MAPPING:

        raise ValueError(
            "Unknown category returned by the AI model."
        )

    # Category and department
    category, department = CATEGORY_MAPPING[predicted_label]

    # Confidence analysis
    confidence_result = evaluate_confidence(predictions)

    # Preliminary category-based severity
    severity = estimate_severity(category)

    # Top three predictions
    top_predictions = []

    for prediction in predictions[:3]:

        label = prediction["label"]

        if label not in CATEGORY_MAPPING:
            continue

        predicted_category, predicted_department = (
            CATEGORY_MAPPING[label]
        )

        top_predictions.append({
            "label": label,
            "score": round(
                float(prediction["score"]), 4
            ),
            "category": predicted_category,
            "department": predicted_department
        })

    # Final result
    return {

        "category": category,

        "department": department,

        "confidence": round(confidence, 4),

        "confidence_level": confidence_result[
            "confidence_level"
        ],

        "severity": severity,

        "severity_estimate": severity,

        "predicted_label": predicted_label,

        "all_predictions": top_predictions,

        "needs_review": confidence_result[
            "needs_review"
        ],

        "review_reason": confidence_result[
            "review_reason"
        ],

        "confidence_margin": confidence_result.get(
            "confidence_margin", 0.0
        ),

        "model_name": MODEL_NAME,

        "image_width": image.width,

        "image_height": image.height,

        "human_verification_required": True
    }
