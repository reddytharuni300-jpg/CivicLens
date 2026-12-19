import streamlit as st
import numpy as np

from sentence_transformers import SentenceTransformer


# ==========================================
# SEMANTIC DUPLICATE DETECTION
# ==========================================

MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"

DEFAULT_THRESHOLD = 0.72


# ==========================================
# LOAD AND CACHE AI MODEL
# ==========================================

@st.cache_resource(show_spinner="Loading semantic AI model...")
def load_semantic_model():
    """Load the multilingual sentence embedding model once."""
    return SentenceTransformer(MODEL_NAME)


# ==========================================
# CACHE INDIVIDUAL TEXT EMBEDDINGS
# ==========================================

@st.cache_data(show_spinner=False, max_entries=20000)
def get_text_embedding(description, model_name):
    """
    Generate and cache an embedding for an individual description.

    Previously processed descriptions are reused instead of
    being encoded repeatedly.
    """
    model = load_semantic_model()

    embedding = model.encode(
        [description],
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False
    )

    return embedding[0].astype(np.float32)


# ==========================================
# SIMILARITY EXPLANATION
# ==========================================

def explain_similarity(score):

    if score >= 0.85:
        return "Very strong description similarity"

    elif score >= 0.78:
        return "Strong description similarity"

    return "Potential description similarity"


# ==========================================
# FIND SEMANTIC MATCHES
# ==========================================

def find_semantic_matches(
    new_description,
    existing_complaints,
    threshold=DEFAULT_THRESHOLD,
    top_k=5
):
    """
    Find and rank complaints with similar descriptions.

    Uses cached embeddings and cosine similarity.
    Highest similarity matches appear first.
    """

    # Validate new complaint description
    if (
        not isinstance(new_description, str)
        or not new_description.strip()
    ):
        return []

    if not existing_complaints:
        return []

    # Validate threshold
    if not isinstance(threshold, (int, float)):
        raise ValueError("Threshold must be a number.")

    if not 0 <= threshold <= 1:
        raise ValueError("Threshold must be between 0 and 1.")

    # Validate top_k
    if not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be a positive integer.")

    # Clean complaint records
    valid_complaints = []

    for complaint in existing_complaints:

        if not isinstance(complaint, dict):
            continue

        description = complaint.get("description")

        if isinstance(description, str) and description.strip():

            valid_complaints.append({
                **complaint,
                "description": description.strip()
            })

    if not valid_complaints:
        return []

    # ======================================
    # GENERATE / RETRIEVE CACHED EMBEDDINGS
    # ======================================

    new_text = new_description.strip()

    new_embedding = get_text_embedding(
        new_text,
        MODEL_NAME
    )

    # Retrieve cached embeddings for existing descriptions.
    existing_embeddings = np.vstack([
        get_text_embedding(
            complaint["description"],
            MODEL_NAME
        )
        for complaint in valid_complaints
    ])

    # ======================================
    # CALCULATE COSINE SIMILARITY
    # ======================================

    # Embeddings are normalized, so dot product
    # directly gives cosine similarity.
    similarities = np.dot(
        existing_embeddings,
        new_embedding
    )

    # ======================================
    # BUILD MATCH RESULTS
    # ======================================

    matches = []

    for index, similarity in enumerate(similarities):

        score = float(similarity)

        if score >= threshold:

            complaint = valid_complaints[index]

            matches.append({
                "complaint_id": complaint.get("complaint_id"),
                "description": complaint["description"],

                "similarity": round(score * 100, 2),

                "similarity_score": round(score, 4),

                "match_reason": explain_similarity(score)
            })

    # ======================================
    # RANK STRONGEST MATCHES FIRST
    # ======================================

    matches.sort(
        key=lambda item: item["similarity_score"],
        reverse=True
    )

    # Assign ranking positions
    for rank, match in enumerate(matches, start=1):
        match["rank"] = rank

    return matches[:top_k]