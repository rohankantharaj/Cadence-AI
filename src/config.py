"""Application configuration, environment loading, and static domain presets."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

# ============================================================================
# IBM watsonx Orchestrate & Granite Configuration
# ============================================================================
IAM_TOKEN_URL = "https://iam.cloud.ibm.com/identity/token"
WATSONX_REGION_URL = "https://api.au-syd.watson-orchestrate.cloud.ibm.com"
WATSONX_MODEL_ID = "ibm/granite-3-8b-instruct"


@dataclass(frozen=True)
class OrchestrateConfig:
    """Resolved IBM watsonx Orchestrate configuration."""

    api_key: str
    service_url: str
    agent_id: str
    model_id: str = WATSONX_MODEL_ID

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.service_url and self.agent_id)

    @property
    def chat_endpoint(self) -> str:
        return f"{self.service_url}/v1/orchestrate/{self.agent_id}/chat/completions"


def _read_setting(key: str) -> str:
    """Read configuration from environment variables first, then Streamlit secrets."""
    val = os.getenv(key, "").strip()
    if not val:
        try:
            import streamlit as st

            raw = st.secrets.get(key, "")
            if not raw:
                for section in st.secrets.values():
                    if isinstance(section, Mapping) and key in section:
                        raw = section.get(key, "")
                        if raw:
                            break
            val = str(raw or "").strip()
        except Exception:
            val = ""
    return val.rstrip("/") if key == "WATSONX_ORCHESTRATE_URL" else val


def load_orchestrate_config() -> OrchestrateConfig:
    """Load and return the active IBM watsonx Orchestrate credentials."""
    load_dotenv(override=True)
    return OrchestrateConfig(
        api_key=_read_setting("IBM_CLOUD_API_KEY"),
        service_url=_read_setting("WATSONX_ORCHESTRATE_URL"),
        agent_id=_read_setting("AGENT_ID"),
        model_id=_read_setting("WATSONX_MODEL_ID") or WATSONX_MODEL_ID,
    )

SCREEN_HOME = "home"
SCREEN_SETUP = "setup"
SCREEN_CAM_GATE = "cam_gate"
SCREEN_PREP = "prep"
SCREEN_INTERVIEW = "interview"
SCREEN_REPORT = "report"

ROLES: list[str] = [
    "Software Engineer",
    "Data Scientist",
    "Product Manager",
    "DevOps Engineer",
    "Machine Learning Engineer",
    "Frontend Developer",
    "Backend Engineer",
    "Cloud Architect",
    "AI / Solutions Architect",
]

EXPERIENCE_LEVELS: list[str] = [
    "Fresh Graduate (0 yrs)",
    "Junior (1-2 yrs)",
    "Mid-level (3-5 yrs)",
    "Senior (6-9 yrs)",
    "Staff / Principal (10+ yrs)",
]

INTERVIEW_STYLES: list[str] = ["Technical", "Behavioral", "Mixed"]

DIFFICULTIES: list[str] = ["Standard", "Challenging", "Staff / Principal Bar"]

VOICE_PERSONAS: dict[str, str] = {
    "Aria (Natural US Female)": "en-US-AriaNeural",
    "Guy (Warm US Male)": "en-US-GuyNeural",
    "Sonia (British Female)": "en-GB-SoniaNeural",
    "Jenny (Conversational US)": "en-US-JennyNeural",
}

FONT_SIZES: dict[str, str] = {
    "Small": "13px",
    "Medium": "15px",
    "Large": "17px",
    "XLarge": "20px",
}

SAMPLE_PERSONAS: list[dict[str, str]] = [
    {
        "label": "Backend / Cloud Engineer",
        "name": "Alex Rivera",
        "role": "Backend Engineer",
        "exp": "Mid-level (3-5 yrs)",
        "skills": "Python, FastAPI, PostgreSQL, Docker, Kubernetes, IBM Cloud, REST & gRPC",
        "notes": "Focus on distributed systems, database indexing, and API resilience.",
    },
    {
        "label": "ML / AI Engineer",
        "name": "Priya Nair",
        "role": "Machine Learning Engineer",
        "exp": "Senior (6-9 yrs)",
        "skills": "PyTorch, LLMs, RAG, watsonx, MLOps, Vector Databases, Python, Evaluation",
        "notes": "Targeting enterprise GenAI architecture and model evaluation trade-offs.",
    },
    {
        "label": "Product Manager",
        "name": "Jordan Chen",
        "role": "Product Manager",
        "exp": "Mid-level (3-5 yrs)",
        "skills": "Product Strategy, Roadmapping, B2B SaaS, Metrics & Experimentation, SQL",
        "notes": "Emphasis on structured product sense, stakeholder alignment, and STAR stories.",
    },
]
