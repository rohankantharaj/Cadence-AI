"""IBM Cloud IAM authentication and watsonx Orchestrate chat completions client."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

import requests

from src.analytics import audit_qa_log, is_non_answer
from src.config import IAM_TOKEN_URL, OrchestrateConfig, load_orchestrate_config
from src.i18n import agent_language_instruction


def _utc_timestamp() -> float:
    """Return current UTC epoch seconds without deprecated utcnow()."""
    return dt.datetime.now(dt.timezone.utc).timestamp()


def get_iam_token(
    config: OrchestrateConfig | None = None,
    session_state: Any | None = None,
    force_refresh: bool = False,
) -> str:
    """Return a cached IBM Cloud IAM Bearer token, refreshing 60s before expiry."""
    cfg = config or load_orchestrate_config()
    if not cfg.api_key:
        raise ValueError("IBM_CLOUD_API_KEY is not configured.")

    now = _utc_timestamp()
    if session_state is not None and not force_refresh:
        cached = session_state.get("iam_token")
        expiry = float(session_state.get("iam_token_expiry", 0) or 0)
        if cached and now < expiry:
            return str(cached)

    resp = requests.post(
        IAM_TOKEN_URL,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "grant_type": "urn:ibm:params:oauth:grant-type:apikey",
            "apikey": cfg.api_key,
        },
        timeout=30,
    )
    resp.raise_for_status()
    payload = resp.json()
    token = payload["access_token"]
    expires_in = int(payload.get("expires_in", 3600))

    if session_state is not None:
        session_state["iam_token"] = token
        session_state["iam_token_expiry"] = now + max(expires_in - 60, 30)

    return token


def check_connection(
    config: OrchestrateConfig | None = None,
    session_state: Any | None = None,
) -> tuple[bool, str]:
    """Verify credentials and test IBM Cloud IAM token acquisition."""
    cfg = config or load_orchestrate_config()
    missing = [
        name
        for name, val in [
            ("IBM_CLOUD_API_KEY", cfg.api_key),
            ("WATSONX_ORCHESTRATE_URL", cfg.service_url),
            ("AGENT_ID", cfg.agent_id),
        ]
        if not val
    ]
    if missing:
        return False, f"Missing environment variable(s): {', '.join(missing)}"

    try:
        get_iam_token(config=cfg, session_state=session_state, force_refresh=True)
        return True, "IBM Cloud IAM authenticated and watsonx Orchestrate endpoint configured."
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else "HTTP"
        return False, f"IAM authentication failed ({code}). Check IBM_CLOUD_API_KEY."
    except requests.RequestException as exc:
        return False, f"Network error reaching IBM Cloud IAM: {exc}"


def call_agent(
    user_message: str,
    history: list[dict[str, str]],
    config: OrchestrateConfig | None = None,
    session_state: Any | None = None,
) -> str:
    """Send a multi-turn message list to the deployed watsonx Orchestrate agent."""
    cfg = config or load_orchestrate_config()
    for val, label in [
        (cfg.api_key, "IBM_CLOUD_API_KEY"),
        (cfg.service_url, "WATSONX_ORCHESTRATE_URL"),
        (cfg.agent_id, "AGENT_ID"),
    ]:
        if not val:
            return f"⚠️ `{label}` is not set. Add it to your `.env` file."

    try:
        token = get_iam_token(config=cfg, session_state=session_state)
    except requests.HTTPError as exc:
        detail = exc.response.text if exc.response is not None else str(exc)
        code = exc.response.status_code if exc.response is not None else "HTTP"
        return f"⚠️ IAM auth failed ({code}): {detail}"
    except Exception as exc:
        return f"⚠️ IAM error: {exc}"

    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": user_message})

    for attempt in range(2):
        try:
            resp = requests.post(
                cfg.chat_endpoint,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json={"messages": messages, "stream": False},
                timeout=120,
            )
            if resp.status_code == 401 and attempt == 0:
                token = get_iam_token(
                    config=cfg, session_state=session_state, force_refresh=True
                )
                continue
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except requests.HTTPError as exc:
            if exc.response is not None:
                try:
                    detail: Any = exc.response.json()
                except Exception:
                    detail = exc.response.text
                return f"⚠️ API error {exc.response.status_code}: {detail}"
            return f"⚠️ API error: {exc}"
        except requests.Timeout:
            return "⚠️ Request timed out while waiting for watsonx Orchestrate. Please try again."
        except Exception as exc:
            return f"⚠️ Unexpected error: {exc}"

    return "⚠️ Authentication retry failed. Please check your IBM Cloud credentials."


def build_prep_plan_prompt(
    name: str,
    role: str,
    exp: str,
    skills: str,
    notes: str = "",
    jd_context: str = "",
    lang_code: str = "en",
) -> str:
    """Build a structured prompt for generating a personalised preparation roadmap."""
    lines = [
        "Candidate Brief:",
        f"- Name: {name}",
        f"- Target Role: {role}",
        f"- Experience Level: {exp}",
        f"- Key Skills: {skills}",
    ]
    if notes.strip():
        lines.append(f"- Focus Areas / Notes: {notes.strip()}")
    if jd_context.strip():
        lines.append(f"- Target Job Description / Resume Context:\n{jd_context.strip()[:2500]}")

    lines.extend(
        [
            "",
            "Create a comprehensive, personalised interview preparation plan.",
            "Use clear `##` Markdown section headings covering:",
            "1. ## Priority Technical Concepts & Architecture Topics",
            "2. ## Top 10 Likely Interview Questions & Model Answers",
            "3. ## Behavioural STAR Questions & Framing Guide",
            "4. ## 14-Day Structured Study Schedule",
            "5. ## Role-Specific Bar & Common Pitfalls",
            "Avoid raw HTML tags such as `<br>` inside Markdown tables; use concise semicolon-separated items instead.",
            "",
            agent_language_instruction(lang_code),
        ]
    )
    return "\n".join(lines)


def build_first_question_prompt(
    name: str,
    role: str,
    exp: str,
    skills: str,
    style: str,
    total_q: int,
    difficulty: str = "Standard",
    notes: str = "",
    jd_context: str = "",
    lang_code: str = "en",
) -> str:
    """Build the opening prompt for Question 1 of a live mock interview."""
    lines = [
        f"You are a senior {style} interviewer conducting a {difficulty} level interview.",
        f"Candidate: {name} | Target Role: {role} | Experience: {exp} | Skills: {skills}.",
    ]
    if notes.strip():
        lines.append(f"Focus areas: {notes.strip()}")
    if jd_context.strip():
        lines.append(f"Context from Job/Resume:\n{jd_context.strip()[:1500]}")

    lines.extend(
        [
            f"This interview consists of exactly {total_q} questions.",
            f"For Question 1 of {total_q}, open with a warm, natural greeting to {name} "
            "(e.g., 'Hi ...! Welcome, great to meet you today.') and invite them to briefly "
            "introduce themselves, their background, and a highlight relevant to the role before moving into main questions.",
            "Keep it conversational and human. Do NOT list future questions and do NOT include sample answers.",
            agent_language_instruction(lang_code),
        ]
    )
    return "\n".join(lines)


def build_next_question_prompt(
    name: str,
    current_q: int,
    total_q: int,
    answer: str,
    lang_code: str = "en",
) -> str:
    """Build the turn-by-turn follow-up prompt requesting brief feedback and the next question."""
    next_q = current_q + 1
    transition_hint = (
        "Thank them briefly for their introduction and transition smoothly into the core role-specific questions. "
        if current_q == 1
        else ""
    )
    non_ans_hint = (
        "Important: The candidate did not provide a substantive answer (gave a refusal/non-answer such as 'no' or 'I don't know'). "
        "State honestly that no substantive answer was provided — do NOT praise, sugarcoat, or fabricate strengths — and proceed directly to the next question.\n"
        if is_non_answer(answer)
        else "Be honest and objective in your evaluation; if key concepts are missing or incorrect, state so clearly.\n"
    )
    return (
        f"{name} answered Question {current_q}/{total_q}:\n{answer}\n\n"
        f"{transition_hint}"
        f"{non_ans_hint}"
        f"Respond using this exact 2-part format:\n"
        f"**Feedback:** (1-2 concise sentences evaluating the answer — what was strong or missing)\n"
        f"**Question {next_q} of {total_q}:** (Ask ONLY Question {next_q}; keep it sharp and clear.)\n\n"
        f"{agent_language_instruction(lang_code)}"
    )


def build_scorecard_prompt(
    name: str,
    role: str,
    exp: str,
    answered_count: int,
    total_q: int,
    qa_log: list[dict[str, str]],
    warnings_count: int,
    proctor_events: list[dict[str, Any]] | None = None,
    lang_code: str = "en",
    early_end: bool = False,
    video_metrics: dict[str, Any] | None = None,
    proctoring_active: bool | None = None,
    tab_warnings: int = 0,
    termination_reason: str = "",
) -> str:
    """Build the final scorecard evaluation prompt including transcript and proctoring notes."""
    transcript_lines = []
    for idx, entry in enumerate(qa_log, 1):
        q = entry.get("question", "").strip()
        a = entry.get("answer", "").strip() or "(No answer submitted)"
        transcript_lines.append(f"Q{idx}: {q}\nA{idx}: {a}")
    transcript = "\n\n".join(transcript_lines)

    audit = audit_qa_log(qa_log)
    audit_note = ""
    if audit["total"] > 0 and audit["failed"] > 0:
        if audit["substantive"] == 0:
            audit_note = (
                f"\nObjective Transcript Audit: {audit['failed']} of {audit['total']} responses were empty or non-substantive "
                "(e.g., 'no', 'I don't know', 'I have no idea'). You MUST score each failed response 0.0-1.0/10, "
                "assign an Overall Score <= 1.0/10, and issue 'No Hire — Strong Reject (Do Not Advance)'. "
                "NEVER recommend advancing to a 2nd round."
            )
        elif audit["failed"] >= max(1, audit["total"] // 2):
            audit_note = (
                f"\nObjective Transcript Audit: {audit['failed']} of {audit['total']} responses were empty or non-substantive "
                "(e.g., 'no', 'I don't know', 'I have no idea'). Score each failed response 0.0-1.0/10, "
                "do NOT let an intro/warm-up inflate the Overall Score (keep Overall Score <= 2.5/10), "
                "and issue 'No Hire — Do Not Advance'. NEVER recommend advancing to a 2nd round."
            )
        else:
            audit_note = (
                f"\nObjective Transcript Audit: {audit['failed']} of {audit['total']} responses were non-substantive/refusals; "
                "score those specific questions 0.0-1.0/10 and penalize the overall rating accordingly."
            )

    proctor_note = ""
    if proctoring_active is False:
        proctor_note = (
            "\nProctoring Note: Webcam was disabled (Practice Mode — NOT proctored). "
            "Do NOT claim 100% gaze integrity or clean camera proctoring."
        )
    elif warnings_count > 0:
        reasons = ""
        if proctor_events:
            summary_items = [f"{e.get('time', '')} ({e.get('reason', 'gaze')})" for e in proctor_events[:10]]
            reasons = f" Log: {', '.join(summary_items)}."
        proctor_note = (
            f"\nProctoring Note: {warnings_count} gaze/presence alert(s) were recorded.{reasons}"
        )
    elif proctoring_active is True:
        proctor_note = "\nProctoring Note: Active webcam proctoring recorded 0 gaze/presence alerts."

    tab_note = ""
    if termination_reason:
        tab_note = (
            f"\nTab-Switch Proctoring Termination: {termination_reason} "
            f"(Total tab/window switches recorded: {tab_warnings}). "
            "State this termination reason clearly at the top of the scorecard, apply a major integrity penalty "
            "to the Overall Score, and recommend Do Not Advance due to proctoring violation."
        )
    elif tab_warnings > 0:
        tab_note = (
            f"\nTab-Switch Proctoring Alert: Candidate switched tabs/left the fullscreen interview window "
            f"{tab_warnings} time(s) (limit: 3 warnings before termination). "
            "Penalize the Overall Score and Communication & Delivery evaluation accordingly and note this violation."
        )

    video_note = ""
    if video_metrics and video_metrics.get("samples", 0) > 0:
        counts = video_metrics.get("counts") or {}
        habit_parts = [
            f"{k.replace('_', ' ')} ({v}x)"
            for k, v in counts.items()
            if isinstance(v, int) and v > 0
        ]
        habits_str = (
            f" Observed habits: {', '.join(habit_parts)}."
            if habit_parts
            else " No distracting hand-to-face or expression habits observed."
        )
        video_note = (
            "\nVideo Presentation & Delivery Telemetry (client-side FaceMesh + Hands): "
            f"Eye Contact {video_metrics.get('eye_contact', 0)}%, "
            f"Posture Stability {video_metrics.get('posture', 0)}%, "
            f"Composure/Engagement {video_metrics.get('engagement', 0)}%, "
            f"Framing Presence {video_metrics.get('presence', 0)}%.{habits_str} "
            "Factor these non-verbal delivery observations explicitly into Communication & Delivery Notes."
        )

    if termination_reason:
        header = (
            f"The interview was TERMINATED early after {answered_count} of {total_q} questions. "
            f"Reason: {termination_reason}"
        )
    elif early_end:
        header = f"The interview concluded early after {answered_count} of {total_q} questions."
    else:
        header = f"Final question ({answered_count}/{total_q}) completed."

    return (
        f"{header}\n"
        f"Candidate: {name} | Role: {role} | Experience: {exp}.{proctor_note}{tab_note}{video_note}{audit_note}\n\n"
        f"Full Transcript:\n{transcript}\n\n"
        "Strict Grading Rubric (be candid, evidence-based, and never inflate scores):\n"
        "- 8.5-10.0: Strong Hire — Advance (deep accuracy, concrete architecture & trade-offs)\n"
        "- 7.0-8.4: Hire / Ready — Advance to Next Round\n"
        "- 5.0-6.9: Developing / Borderline — Hold (Do Not Advance Yet)\n"
        "- 3.0-4.9: Needs Coaching / Weak — No Hire (Do Not Advance)\n"
        "- 0.0-2.9: Unqualified / No Hire — Strong Reject (Do Not Advance)\n\n"
        "Provide a structured Candidate Evaluation Scorecard with these exact ## headings:\n"
        "## Overall Score (/10)\n"
        "(State a clear X.X/10 overall rating that strictly matches the average of question performance and the rubric above, plus the hire recommendation.)\n"
        "## Competency Breakdown\n"
        "(Include a Markdown table with exact column format `| Technical Depth | X.X/10 | Brief rationale |` for these 5 rows ONLY: Technical Depth, Problem Solving, System & Design, Communication, Role Readiness.)\n"
        "## Communication & Delivery Notes\n"
        "## Key Strengths\n"
        "## Areas to Improve\n"
        "## Question-by-Question Feedback\n"
        "(Include a `X/10` score on each question line, e.g. `Q1 (8/10): ...`; score refusals/non-answers 0/10-1/10)\n"
        "## Actionable Next Steps\n\n"
        f"{agent_language_instruction(lang_code)}"
    )


def parse_feedback_and_question(reply: str) -> tuple[str, str]:
    """Extract optional '**Feedback:** ...' and '**Question X of Y:** ...' from agent output."""
    if not reply:
        return "", ""

    fb_match = re.search(
        r"\*{0,2}Feedback:\*{0,2}\s*(.+?)(?=\n\s*\*{0,2}Question\s+\d+|\Z)",
        reply,
        flags=re.IGNORECASE | re.DOTALL,
    )
    q_match = re.search(
        r"(\*{0,2}Question\s+\d+(?:\s+of\s+\d+)?:\*{0,2}\s*.+)",
        reply,
        flags=re.IGNORECASE | re.DOTALL,
    )

    if fb_match and q_match:
        return fb_match.group(1).strip(), q_match.group(1).strip()
    return "", reply.strip()
