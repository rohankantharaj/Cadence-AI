"""Interview Trainer Agent — Streamlit application powered by IBM watsonx Orchestrate."""

from __future__ import annotations

import datetime as dt
import html
import math
import random
import re
import time
from typing import Any

import streamlit as st

from src.analytics import build_candidate_analytics
from src.auth import (
    DEMO_ACCOUNTS,
    authenticate_user,
    get_user_history,
    record_user_session,
    register_user,
)
from src.components import (
    mount_a11y_sync,
    mount_camera_gate,
    mount_interview_guard,
    mount_live_speech,
    mount_proctor_cam,
)
from src.config import (
    DIFFICULTIES,
    EXPERIENCE_LEVELS,
    FONT_SIZES,
    INTERVIEW_STYLES,
    ROLES,
    SAMPLE_PERSONAS,
    SCREEN_CAM_GATE,
    SCREEN_HOME,
    SCREEN_INTERVIEW,
    SCREEN_PREP,
    SCREEN_REPORT,
    SCREEN_SETUP,
    VOICE_PERSONAS,
    load_orchestrate_config,
)
from src.i18n import LANGUAGES, RTL_LANGUAGES, t
from src.orchestrate_client import (
    build_first_question_prompt,
    build_next_question_prompt,
    build_prep_plan_prompt,
    build_scorecard_prompt,
    call_agent,
    check_connection,
    parse_feedback_and_question,
)
from src.pdf_report import build_markdown_report, build_pdf_report
from src.ui_styles import load_carbon_css
from src.voice import synthesize_speech, transcribe_audio_bytes

st.set_page_config(
    page_title="CADENCE AI — Autonomous Interview Agent | IBM watsonx Orchestrate",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(load_carbon_css(), unsafe_allow_html=True)

ORCH_CFG = load_orchestrate_config()


def _init_session_state() -> None:
    """Initialise all expected session_state keys safely."""
    defaults: dict[str, Any] = {
        "screen": SCREEN_HOME,
        "c_name": "",
        "c_role": ROLES[0],
        "c_exp": EXPERIENCE_LEVELS[2],
        "c_skills": "",
        "c_notes": "",
        "c_jd": "",
        "c_mode": "prep",
        "c_style": INTERVIEW_STYLES[2],
        "c_difficulty": DIFFICULTIES[0],
        "c_q_count": 5,
        "c_use_cam": True,
        "c_voice": list(VOICE_PERSONAS.keys())[0],
        "setup_notice": "",
        "pp_result": "",
        "pp_history": [],
        "pp_followups": [],
        "iv_active": False,
        "iv_completing": False,
        "iv_current_q": 0,
        "iv_qa_log": [],
        "iv_history": [],
        "iv_scorecard": "",
        "iv_last_audio": None,
        "iv_mute": False,
        "iv_cam_ok": False,
        "iv_mic_ok": False,
        "iv_warnings": 0,
        "iv_proctor_events": [],
        "iv_video_metrics": {},
        "iv_last_gaze_ts": 0,
        "iv_last_stats_ts": 0,
        "iv_last_submit_ts": 0,
        "iv_session_id": "",
        "iv_tab_warnings": 0,
        "iv_tab_events": [],
        "iv_terminated_reason": "",
        "iv_last_guard_ts": 0,
        "iv_audio_turn_id": 0,
        "iv_replay_nonce": 0,
        "iv_audio_draft": "",
        "iv_last_audio_digest": None,
        "iv_pending_answer": "",
        "iv_pending_q": 0,
        "conn_check_msg": None,
        "conn_check_ok": None,
        # Candidate account authentication
        "auth_user": None,
        "auth_notice": "",
        "auth_error": "",
        "last_logged_digest": "",
        # Accessibility preferences
        "a11y_dark": False,
        "a11y_hc": False,
        "a11y_font": "Medium",
        "a11y_lang": "en",
        # IAM token cache
        "iam_token": None,
        "iam_token_expiry": 0,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


_init_session_state()
ss = st.session_state
lang = ss["a11y_lang"]


def _go(screen: str) -> None:
    ss["screen"] = screen
    st.rerun()


def _nav_to(screen: str, **updates: Any) -> None:
    """Callback-safe navigation helper (no st.rerun inside on_click)."""
    ss.update(updates)
    ss["screen"] = screen


def _reset_session_cb() -> None:
    """Callback-safe full session reset preserving IAM cache and a11y prefs."""
    keep_keys = (
        "iam_token",
        "iam_token_expiry",
        "auth_user",
        "a11y_dark",
        "a11y_hc",
        "a11y_font",
        "a11y_lang",
    )
    preserved = {k: ss[k] for k in keep_keys if k in ss}
    ss.clear()
    ss.update(preserved)
    _init_session_state()


def _reset_session() -> None:
    _reset_session_cb()
    st.rerun()


def _reset_interview_state() -> None:
    for key in (
        "iv_active",
        "iv_completing",
        "iv_current_q",
        "iv_qa_log",
        "iv_history",
        "iv_scorecard",
        "iv_last_audio",
        "iv_cam_ok",
        "iv_mic_ok",
        "iv_warnings",
        "iv_proctor_events",
        "iv_video_metrics",
        "iv_last_gaze_ts",
        "iv_last_stats_ts",
        "iv_last_submit_ts",
        "iv_session_id",
        "iv_tab_warnings",
        "iv_tab_events",
        "iv_terminated_reason",
        "iv_last_guard_ts",
        "iv_audio_turn_id",
        "iv_replay_nonce",
        "iv_audio_draft",
        "iv_last_audio_digest",
        "iv_pending_answer",
        "iv_pending_q",
    ):
        ss.pop(key, None)
    _init_session_state()


def _is_proctoring_active() -> bool:
    """Return True only when webcam proctoring was enabled and captured frames."""
    vm = ss.get("iv_video_metrics")
    return bool(ss.get("iv_cam_ok")) and isinstance(vm, dict) and int(vm.get("samples", 0)) > 0


def _combined_proctor_events() -> list[dict[str, Any]]:
    """Combine camera proctoring events and tab-switch violation events."""
    cam_events = list(ss.get("iv_proctor_events") or [])
    tab_events = list(ss.get("iv_tab_events") or [])
    return cam_events + tab_events


def _render_exports(
    key_prefix: str,
    mode: str,
    content: str,
    qa_log: list[dict[str, str]] | None = None,
    followups: list[dict[str, str]] | None = None,
) -> None:
    """Render side-by-side PDF and Markdown download buttons."""
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    proctoring_on = _is_proctoring_active() if mode != "Prep Plan" else False
    tab_warns = ss.get("iv_tab_warnings", 0) if mode != "Prep Plan" else 0
    term_reason = ss.get("iv_terminated_reason", "") if mode != "Prep Plan" else ""
    all_events = _combined_proctor_events() if mode != "Prep Plan" else []
    c_pdf, c_md = st.columns(2, gap="small")
    with c_pdf:
        try:
            pdf_bytes = build_pdf_report(
                name=ss["c_name"],
                role=ss["c_role"],
                exp=ss["c_exp"],
                skills=ss["c_skills"],
                mode=mode,
                content=content,
                qa_log=qa_log,
                proctor_warnings=ss.get("iv_warnings", 0),
                proctor_events=all_events,
                followups=followups,
                video_metrics=ss.get("iv_video_metrics") if mode != "Prep Plan" else None,
                proctoring_active=proctoring_on,
                tab_warnings=tab_warns,
                termination_reason=term_reason,
            )
            st.download_button(
                "Download PDF",
                data=pdf_bytes,
                file_name=f"interview_report_{stamp}.pdf",
                mime="application/pdf",
                use_container_width=True,
                key=f"{key_prefix}_pdf",
            )
        except Exception as exc:
            st.warning(f"PDF export unavailable: {exc}")
    with c_md:
        md_text = build_markdown_report(
            name=ss["c_name"],
            role=ss["c_role"],
            exp=ss["c_exp"],
            skills=ss["c_skills"],
            mode=mode,
            content=content,
            qa_log=qa_log,
            followups=followups,
            proctor_warnings=ss.get("iv_warnings", 0),
            proctor_events=all_events,
            proctoring_active=proctoring_on,
            tab_warnings=tab_warns,
            termination_reason=term_reason,
        )
        st.download_button(
            "Download Markdown (.md)",
            data=md_text.encode("utf-8"),
            file_name=f"interview_report_{stamp}.md",
            mime="text/markdown",
            use_container_width=True,
            key=f"{key_prefix}_md",
        )


def _active_voice_id() -> str:
    """Return the neural voice ID selected for the AI interviewer."""
    return VOICE_PERSONAS.get(ss.get("c_voice", ""), "en-US-AriaNeural")


def _sync_setup_fields(
    name: str,
    role: str,
    exp: str,
    skills: str,
    notes: str = "",
    jd: str = "",
) -> None:
    """Update both canonical c_* state and Streamlit inp_* widget keys so form fields refresh."""
    ss["c_name"] = name
    ss["c_role"] = role
    ss["c_exp"] = exp
    ss["c_skills"] = skills
    ss["c_notes"] = notes
    ss["c_jd"] = jd

    ss["inp_name"] = name
    if role in ROLES:
        ss["inp_role_sel"] = role
        ss["inp_role_custom"] = ""
    else:
        ss["inp_role_sel"] = "(Custom role)"
        ss["inp_role_custom"] = role
    ss["inp_exp"] = exp if exp in EXPERIENCE_LEVELS else EXPERIENCE_LEVELS[2]
    ss["inp_skills"] = skills
    ss["inp_notes"] = notes
    ss["inp_jd"] = jd


def _load_persona_cb(persona: dict[str, str]) -> None:
    """Populate Setup fields from a sample persona preset."""
    _sync_setup_fields(
        name=persona["name"],
        role=persona["role"],
        exp=persona["exp"],
        skills=persona["skills"],
        notes=persona["notes"],
    )
    ss["setup_notice"] = f"Loaded preset: {persona['label']} ({persona['name']})"


def _load_dummy_cb() -> None:
    """Populate Setup fields with an arbitrary demo candidate profile for quick testing."""
    dummies = [
        {
            "name": "Maya Lin",
            "role": "Software Engineer",
            "exp": "Mid-level (3-5 yrs)",
            "skills": "Python, TypeScript, React, FastAPI, PostgreSQL, Redis, Docker, AWS",
            "notes": "Focus on API latency optimization, caching strategies, and clean code structure.",
            "jd": "Building high-throughput developer APIs and React dashboards; requires strong SQL indexing and distributed caching experience.",
        },
        {
            "name": "Devon Brooks",
            "role": "AI / Solutions Architect",
            "exp": "Senior (6-9 yrs)",
            "skills": "IBM watsonx, Python, RAG, Vector DBs, Kubernetes, Microservices, REST & gRPC",
            "notes": "Emphasise enterprise GenAI governance, latency budgets, and fault tolerance.",
            "jd": "Architecting multi-agent enterprise AI workflows on IBM Cloud with strict observability and security guardrails.",
        },
        {
            "name": "Elena Rostova",
            "role": "Data Scientist",
            "exp": "Junior (1-2 yrs)",
            "skills": "Python, SQL, Pandas, Scikit-Learn, PyTorch, A/B Testing, Data Visualization",
            "notes": "Focus on feature engineering, evaluation metrics, and experiment design.",
            "jd": "Developing churn prediction models and running statistical A/B tests across customer onboarding funnels.",
        },
    ]
    current_name = ss.get("c_name", "")
    candidates = [d for d in dummies if d["name"] != current_name] or dummies
    chosen = random.choice(candidates)
    _sync_setup_fields(**chosen)
    ss["setup_notice"] = f"Filled demo profile: {chosen['name']} ({chosen['role']})"


def _begin_interview(cam_ok: bool, mic_ok: bool = True, rerun: bool = True) -> None:
    """Request Question 1 from watsonx Orchestrate and enter the live interview stage."""
    ss["iv_cam_ok"] = cam_ok
    ss["iv_mic_ok"] = mic_ok
    prompt = build_first_question_prompt(
        name=ss["c_name"],
        role=ss["c_role"],
        exp=ss["c_exp"],
        skills=ss["c_skills"],
        style=ss["c_style"],
        total_q=ss["c_q_count"],
        difficulty=ss["c_difficulty"],
        notes=ss.get("c_notes", ""),
        jd_context=ss.get("c_jd", ""),
        lang_code=lang,
    )
    with st.spinner("Connecting to IBM watsonx Orchestrate for Question 1..."):
        q1 = call_agent(prompt, [], config=ORCH_CFG, session_state=ss)

    ss["iv_history"] = [
        {"role": "user", "content": prompt},
        {"role": "assistant", "content": q1},
    ]
    ss["iv_qa_log"] = [{"question": q1, "answer": "", "feedback": ""}]
    ss["iv_active"] = True
    ss["iv_session_id"] = f"iv_{int(time.time() * 1000)}"
    ss["iv_tab_warnings"] = 0
    ss["iv_tab_events"] = []
    ss["iv_terminated_reason"] = ""
    ss["iv_last_guard_ts"] = 0
    ss["iv_current_q"] = 1
    ss["iv_audio_turn_id"] = 1
    ss["iv_replay_nonce"] = 0
    ss["iv_last_audio"] = synthesize_speech(q1, lang_code=lang, voice_name=_active_voice_id())
    if rerun:
        _go(SCREEN_INTERVIEW)
    else:
        ss["screen"] = SCREEN_INTERVIEW


def _process_pending_interview_answer() -> None:
    """Complete a queued candidate answer atomically after watsonx Orchestrate responds."""
    clean_answer = str(ss.get("iv_pending_answer") or "").strip()
    if not clean_answer:
        return

    qa = ss["iv_qa_log"]
    cur = ss["iv_current_q"]
    tot = ss["c_q_count"]

    def _clear_drafts() -> None:
        ss["iv_pending_answer"] = ""
        ss["iv_pending_q"] = 0
        ss["iv_audio_draft"] = ""
        ss["pending_clear_mic_draft"] = True
        ss["iv_last_audio_digest"] = None

    def _build_qa_for_scorecard() -> list[dict[str, str]]:
        updated = [dict(item) for item in qa]
        if updated and updated[-1].get("answer") == clean_answer and len(updated) == cur:
            return updated
        if updated and updated[-1].get("answer", "") == "":
            updated[-1]["answer"] = clean_answer
        else:
            updated.append({"question": "", "answer": clean_answer, "feedback": ""})
        return updated

    if cur >= tot:
        qa_for_scorecard = _build_qa_for_scorecard()
        with st.spinner("Evaluating full interview & generating scorecard..."):
            sc_prompt = build_scorecard_prompt(
                name=ss["c_name"],
                role=ss["c_role"],
                exp=ss["c_exp"],
                answered_count=len(qa_for_scorecard),
                total_q=tot,
                qa_log=qa_for_scorecard,
                warnings_count=ss.get("iv_warnings", 0),
                proctor_events=ss.get("iv_proctor_events", []),
                lang_code=lang,
                early_end=False,
                video_metrics=ss.get("iv_video_metrics"),
                proctoring_active=_is_proctoring_active(),
                tab_warnings=ss.get("iv_tab_warnings", 0),
                termination_reason=ss.get("iv_terminated_reason", ""),
            )
            scorecard = call_agent(
                sc_prompt, ss["iv_history"], config=ORCH_CFG, session_state=ss
            )
        ss["iv_qa_log"] = qa_for_scorecard
        ss["iv_history"] += [
            {"role": "user", "content": sc_prompt},
            {"role": "assistant", "content": scorecard},
        ]
        ss["iv_scorecard"] = scorecard
        ss["iv_active"] = False
        ss["iv_current_q"] = tot
        ss["iv_completing"] = True
        _clear_drafts()
        _record_completed_session("Live Interview", scorecard, qa_log=qa_for_scorecard)
        st.rerun()
    else:
        next_q = cur + 1
        with st.spinner(f"Evaluating answer & loading Question {next_q} of {tot}..."):
            nq_prompt = build_next_question_prompt(
                name=ss["c_name"],
                current_q=cur,
                total_q=tot,
                answer=clean_answer,
                lang_code=lang,
            )
            reply = call_agent(
                nq_prompt, ss["iv_history"], config=ORCH_CFG, session_state=ss
            )
        feedback, next_question = parse_feedback_and_question(reply)
        if not (qa and qa[-1].get("answer") == clean_answer and len(qa) == cur):
            if qa and qa[-1]["answer"] == "":
                qa[-1]["answer"] = clean_answer
            else:
                qa.append({"question": "", "answer": clean_answer, "feedback": ""})
        ss["iv_history"] += [
            {"role": "user", "content": nq_prompt},
            {"role": "assistant", "content": reply},
        ]
        qa[-1]["feedback"] = feedback
        qa.append({"question": next_question, "answer": "", "feedback": ""})
        ss["iv_current_q"] = next_q
        ss["iv_audio_turn_id"] = ss.get("iv_audio_turn_id", 1) + 1
        ss["iv_replay_nonce"] = 0
        _clear_drafts()
        ss["iv_last_audio"] = synthesize_speech(
            reply, lang_code=lang, voice_name=_active_voice_id()
        )
        st.rerun()


def _finalize_interview_early(termination_reason: str = "") -> None:
    """Conclude the interview early (manual end or tab-switch termination) and generate scorecard."""
    qa = ss["iv_qa_log"]
    answered_cnt = sum(1 for item in qa if item.get("answer"))
    ss["iv_terminated_reason"] = termination_reason
    spinner_msg = (
        "Interview ended due to tab-switch violations. Generating evaluation scorecard..."
        if termination_reason
        else "Generating evaluation scorecard..."
    )
    with st.spinner(spinner_msg):
        early_prompt = build_scorecard_prompt(
            name=ss["c_name"],
            role=ss["c_role"],
            exp=ss["c_exp"],
            answered_count=answered_cnt,
            total_q=ss["c_q_count"],
            qa_log=qa,
            warnings_count=ss.get("iv_warnings", 0),
            proctor_events=ss.get("iv_proctor_events", []),
            lang_code=lang,
            early_end=True,
            video_metrics=ss.get("iv_video_metrics"),
            proctoring_active=_is_proctoring_active(),
            tab_warnings=ss.get("iv_tab_warnings", 0),
            termination_reason=termination_reason,
        )
        scorecard = call_agent(
            early_prompt,
            ss["iv_history"],
            config=ORCH_CFG,
            session_state=ss,
        )
    ss["iv_scorecard"] = scorecard
    ss["iv_active"] = False
    ss["iv_completing"] = False
    _record_completed_session("Live Interview", scorecard, qa_log=qa)
    ss["screen"] = SCREEN_REPORT


def _submit_interview_answer(answer: str) -> None:
    """Queue candidate answer so interrupted reruns can safely resume and advance state."""
    clean_answer = answer.strip()
    if not clean_answer:
        return
    ss["iv_pending_answer"] = clean_answer
    ss["iv_pending_q"] = ss["iv_current_q"]
    _process_pending_interview_answer()


def _apply_user_profile(user: dict[str, Any]) -> None:
    """Sync signed-in user profile fields into candidate session state and setup widgets."""
    ss["auth_user"] = user
    _sync_setup_fields(
        name=str(user.get("name") or ss.get("c_name", "")),
        role=str(user.get("role") or ss.get("c_role", ROLES[0])),
        exp=str(user.get("exp") or ss.get("c_exp", EXPERIENCE_LEVELS[2])),
        skills=str(user.get("skills") or ss.get("c_skills", "")),
        notes=ss.get("c_notes", ""),
        jd=ss.get("c_jd", ""),
    )


def _record_completed_session(mode: str, content: str, qa_log: list[dict[str, str]] | None = None) -> None:
    """Record completed Prep Plan or Interview scorecard into the signed-in user's history."""
    user = ss.get("auth_user")
    if not user or not user.get("email"):
        return
    digest = f"{mode}:{len(content)}:{hash(content[:120])}"
    if ss.get("last_logged_digest") == digest:
        return
    analytics = build_candidate_analytics(
        role=ss.get("c_role", ""),
        exp=ss.get("c_exp", ""),
        skills=ss.get("c_skills", ""),
        mode=mode,
        content=content,
        qa_log=qa_log,
        proctor_warnings=ss.get("iv_warnings", 0),
        video_metrics=ss.get("iv_video_metrics") if mode != "Prep Plan" else None,
        proctoring_active=_is_proctoring_active() if mode != "Prep Plan" else False,
        tab_warnings=ss.get("iv_tab_warnings", 0) if mode != "Prep Plan" else 0,
        termination_reason=ss.get("iv_terminated_reason", "") if mode != "Prep Plan" else "",
    )
    record_user_session(
        email=user["email"],
        mode=mode,
        role=ss.get("c_role", ""),
        score=analytics.overall_score,
        summary=f"{analytics.tier_label} ({analytics.overall_score:.1f}/10)",
    )
    ss["last_logged_digest"] = digest


def _render_navbar() -> None:
    """Render sticky CADENCE AI Carbon shell header with step progression."""
    screen = ss["screen"]
    badge_cls = "ok" if ORCH_CFG.is_configured else "warn"
    badge_lbl = "● watsonx Orchestrate Ready" if ORCH_CFG.is_configured else "● Config Required"

    if ss["c_mode"] == "prep":
        steps = [
            (SCREEN_HOME, "01", "Home"),
            (SCREEN_SETUP, "02", "Setup"),
            (SCREEN_PREP, "03", "Prep Plan"),
        ]
    else:
        steps = [
            (SCREEN_HOME, "01", "Home"),
            (SCREEN_SETUP, "02", "Setup"),
            (SCREEN_CAM_GATE, "03", "Camera"),
            (SCREEN_INTERVIEW, "04", "Interview"),
            (SCREEN_REPORT, "05", "Scorecard"),
        ]

    order_all = [
        SCREEN_HOME,
        SCREEN_SETUP,
        SCREEN_CAM_GATE,
        SCREEN_PREP,
        SCREEN_INTERVIEW,
        SCREEN_REPORT,
    ]
    cur_idx = order_all.index(screen) if screen in order_all else 0

    step_html_parts: list[str] = []
    for idx, (sc_id, num, label) in enumerate(steps):
        step_idx = order_all.index(sc_id) if sc_id in order_all else 99
        cls = "done" if step_idx < cur_idx else ("active" if step_idx == cur_idx else "")
        step_html_parts.append(
            f'<span class="cn-step {cls}"><span class="cn-step-num">{num}</span>{label}</span>'
        )
        if idx < len(steps) - 1:
            step_html_parts.append('<span class="cn-sep">/</span>')

    logo_svg = (
        '<svg class="cn-logo-svg" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<rect width="32" height="32" rx="7" fill="#0F62FE"/>'
        '<circle cx="16" cy="16" r="9.5" stroke="#A6C8FF" stroke-width="1.6" stroke-dasharray="4 2.5"/>'
        '<path d="M19.8 12.2A5.5 5.5 0 1 0 19.8 19.8" stroke="#FFFFFF" stroke-width="2.4" stroke-linecap="round"/>'
        '<circle cx="21.5" cy="16" r="2.2" fill="#3DDBD9"/>'
        "</svg>"
    )

    st.markdown(
        f"""<div class="carbon-nav">
  <div class="cn-brand" title="Go to Home">
    {logo_svg}
    <span class="cn-brand-name">CADENCE <span style="color:#78A9FF">AI</span></span>
    <span class="cn-brand-badge">watsonx</span>
    <span class="cn-brand-sub">| Interview Agent</span>
  </div>
  <div class="cn-steps">{"".join(step_html_parts)}</div>
  <div class="cn-right"><span class="cn-status {badge_cls}">{badge_lbl}</span></div>
</div>""",
        unsafe_allow_html=True,
    )
    with st.container(key="nav_brand_home"):
        st.button(
            "CADENCE AI Home",
            key="nav_brand_home_btn",
            help="Return to Home",
            on_click=_nav_to,
            args=(SCREEN_HOME,),
            kwargs={"iv_active": False},
        )


def _render_nav_user_menu() -> None:
    """Render Instagram-style top navbar account dropdown showing @username when signed in."""
    auth_user = ss.get("auth_user")
    if auth_user:
        handle = str(
            auth_user.get("username")
            or str(auth_user.get("email", "")).split("@")[0]
            or auth_user.get("name", "user")
        ).strip()
        pill_label = f"● @{handle}"
    else:
        pill_label = "👤 Sign In"

    with st.container(key="nav_user_pill"):
        with st.popover(pill_label, help="Account Login & Profile"):
            if ss.get("auth_notice"):
                st.success(ss["auth_notice"])
                ss["auth_notice"] = ""
            if ss.get("auth_error"):
                st.error(ss["auth_error"])
                ss["auth_error"] = ""

            if auth_user:
                handle = str(auth_user.get("username") or str(auth_user.get("email", "")).split("@")[0])
                st.markdown(
                    f"**{auth_user.get('name', 'Candidate')}**  \n"
                    f"`@{handle}` · {auth_user.get('email', '')}"
                )
                st.caption(
                    f"Role: {auth_user.get('role') or ss['c_role']} · "
                    f"Exp: {auth_user.get('exp') or ss['c_exp']}"
                )
                history = get_user_history(auth_user.get("email", ""))
                if history:
                    st.markdown("**Recent Sessions**")
                    for item in history[:3]:
                        sc_str = f" · **{item['score']}/10**" if item.get("score") is not None else ""
                        st.caption(f"• {item.get('mode', '')} ({item.get('role', '')}){sc_str}")
                else:
                    st.caption("No completed sessions logged yet.")

                c_a, c_b = st.columns(2, gap="small")
                with c_a:
                    st.button(
                        "Setup →",
                        key="login_go_setup",
                        type="primary",
                        use_container_width=True,
                        on_click=_nav_to,
                        args=(SCREEN_SETUP,),
                    )
                with c_b:
                    if st.button("Sign Out", key="btn_signout", use_container_width=True):
                        ss["auth_user"] = None
                        ss["auth_notice"] = "Signed out."
                        st.rerun()
            else:
                st.markdown("**Sign In to CADENCE AI**")
                with st.form(key="nav_login_form"):
                    login_id = st.text_input(
                        "Email or Username",
                        placeholder="rohan or demo@cadence.ai",
                    )
                    login_pw = st.text_input(
                        "Password",
                        type="password",
                        placeholder="Enter password",
                    )
                    submit_login = st.form_submit_button(
                        "Sign In",
                        type="primary",
                        use_container_width=True,
                    )
                if submit_login:
                    ok, user_obj, msg = authenticate_user(login_id, login_pw)
                    if ok and user_obj:
                        _apply_user_profile(user_obj)
                        ss["auth_notice"] = msg
                        st.rerun()
                    else:
                        ss["auth_error"] = msg
                        st.rerun()

                st.caption("Quick Demo Login (`Cadence2026!` / `Interview!26`):")
                d1, d2 = st.columns(2, gap="small")
                for idx, (col, demo) in enumerate(zip((d1, d2), DEMO_ACCOUNTS)):
                    with col:
                        if st.button(
                            f"@{demo['email'].split('@')[0]}",
                            key=f"demo_login_{idx}",
                            use_container_width=True,
                        ):
                            ok, user_obj, msg = authenticate_user(demo["email"], demo["password"])
                            if ok and user_obj:
                                _apply_user_profile(user_obj)
                                ss["auth_notice"] = msg
                                st.rerun()

                with st.expander("Create New Account", expanded=False):
                    with st.form(key="nav_register_form"):
                        reg_name = st.text_input("Full Name", placeholder="Jordan Chen")
                        reg_email = st.text_input("Email", placeholder="jordan@example.com")
                        reg_pw = st.text_input("Password (6+ chars)", type="password")
                        reg_role = st.selectbox("Default Role", options=ROLES, index=0)
                        reg_exp = st.selectbox("Experience", options=EXPERIENCE_LEVELS, index=2)
                        reg_skills = st.text_input("Skills", placeholder="Python, SQL, Docker")
                        submit_reg = st.form_submit_button("Register & Sign In", use_container_width=True)
                    if submit_reg:
                        ok, user_obj, msg = register_user(
                            name=reg_name,
                            email=reg_email,
                            password=reg_pw,
                            role=reg_role,
                            exp=reg_exp,
                            skills=reg_skills,
                        )
                        if ok and user_obj:
                            _apply_user_profile(user_obj)
                            ss["auth_notice"] = msg
                            st.rerun()
                        else:
                            ss["auth_error"] = msg
                            st.rerun()


def _render_accessibility_bar() -> None:
    """Render compact top-right Display & Accessibility popover (Dark Mode, Contrast, Font, Language)."""
    with st.container(key="a11y_pill"):
        with st.popover("⚙ Display", help=t("accessibility", lang)):
            c1, c2 = st.columns(2, gap="small")
            with c1:
                new_dark = st.toggle(t("dark_mode", lang), value=ss["a11y_dark"], key="tog_dark")
                if new_dark != ss["a11y_dark"]:
                    ss["a11y_dark"] = new_dark
                    st.rerun()
            with c2:
                new_hc = st.toggle(t("high_contrast", lang), value=ss["a11y_hc"], key="tog_hc")
                if new_hc != ss["a11y_hc"]:
                    ss["a11y_hc"] = new_hc
                    st.rerun()
            font_opts = list(FONT_SIZES.keys())
            new_font = st.select_slider(
                t("font_size", lang),
                options=font_opts,
                value=ss["a11y_font"],
                key="sl_font",
            )
            if new_font != ss["a11y_font"]:
                ss["a11y_font"] = new_font
                st.rerun()
            lang_labels = list(LANGUAGES.keys())
            current_label = next(
                (label for label, code in LANGUAGES.items() if code == lang),
                "English",
            )
            chosen_label = st.selectbox(
                t("language", lang),
                options=lang_labels,
                index=lang_labels.index(current_label),
                key="sel_lang",
            )
            chosen_code = LANGUAGES[chosen_label]
            if chosen_code != lang:
                ss["a11y_lang"] = chosen_code
                st.rerun()


def _build_donut_svg(score: float, accent_hex: str, size: int = 128) -> str:
    """Build a crisp inline SVG radial donut gauge for Streamlit UI."""
    r = 46
    c = 2 * math.pi * r
    pct = max(0.02, min(1.0, score / 10.0))
    dash = c * pct
    gap = c - dash
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="60" cy="60" r="46" fill="none" stroke="rgba(148,163,184,0.22)" stroke-width="11"/>'
        f'<circle cx="60" cy="60" r="46" fill="none" stroke="{accent_hex}" stroke-width="11" '
        f'stroke-dasharray="{dash:.1f} {gap:.1f}" stroke-linecap="round" transform="rotate(-90 60 60)"/>'
        f'<text x="60" y="59" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="23" font-weight="700" fill="currentColor">{score:.1f}</text>'
        '<text x="60" y="75" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="10" fill="#8D8D8D">/ 10</text>'
        "</svg>"
    )


def _render_analytics_panel(
    mode: str,
    content: str,
    qa_log: list[dict[str, str]] | None = None,
    analytics: Any | None = None,
) -> None:
    """Render dark Telemetry Scorecard matching the Hero preview card with real candidate ratings."""
    if analytics is None:
        analytics = build_candidate_analytics(
            role=ss.get("c_role", ""),
            exp=ss.get("c_exp", ""),
            skills=ss.get("c_skills", ""),
            mode=mode,
            content=content,
            qa_log=qa_log,
            proctor_warnings=ss.get("iv_warnings", 0),
            video_metrics=ss.get("iv_video_metrics") if mode != "Prep Plan" else None,
            proctoring_active=_is_proctoring_active() if mode != "Prep Plan" else False,
            tab_warnings=ss.get("iv_tab_warnings", 0) if mode != "Prep Plan" else 0,
            termination_reason=ss.get("iv_terminated_reason", "") if mode != "Prep Plan" else "",
        )
    donut_svg = _build_donut_svg(analytics.overall_score, "#3DDBD9", size=144)

    if analytics.overall_score >= 8.0:
        badge_cls = ""
    elif analytics.overall_score >= 6.5:
        badge_cls = "blue"
    elif analytics.overall_score >= 5.0:
        badge_cls = "amber"
    else:
        badge_cls = "red"

    bars_html: list[str] = []
    for m in analytics.competencies:
        pct = min(100.0, max(3.0, m.score * 10.0))
        lbl_safe = html.escape(m.label)
        bars_html.append(
            f'<div>'
            f'<div class="tc-bar-meta"><span>{lbl_safe}</span>'
            f'<span class="mono">{m.score:.1f}</span></div>'
            f'<div class="tc-track"><div class="tc-fill" style="width:{pct:.1f}%;"></div></div>'
            f"</div>"
        )

    if mode != "Prep Plan":
        if analytics.proctoring_active:
            gaze_lbl = f"{analytics.integrity_pct:.0f}%"
            gaze_width = f"{analytics.integrity_pct:.0f}%"
        else:
            gaze_lbl = "Camera Off (Not Proctored)"
            gaze_width = "0%"
        bars_html.append(
            f'<div>'
            f'<div class="tc-bar-meta"><span>Gaze Integrity</span>'
            f'<span class="mono">{gaze_lbl}</span></div>'
            f'<div class="tc-track"><div class="tc-fill" style="width:{gaze_width};"></div></div>'
            f"</div>"
        )

    kicker = (
        "LIVE AGENT TELEMETRY // READINESS SCORECARD"
        if mode == "Prep Plan"
        else "LIVE AGENT TELEMETRY // CANDIDATE SCORECARD"
    )
    tags = (
        ["NEURAL ROADMAP", "14-DAY PLAN", "VECTOR PDF", "WATSONX AGENT"]
        if mode == "Prep Plan"
        else [
            "NEURAL TTS",
            "LIVE AUDIO + STT",
            "MEDIAPIPE MESH" if analytics.proctoring_active else "PRACTICE MODE",
            "WATSONX AGENT",
        ]
    )
    tags_html = "".join(f'<span class="tc-tag">{t_lbl}</span>' for t_lbl in tags)

    st.markdown(
        f"""<div class="telemetry-card">
  <div class="tc-head">
    <span class="tc-kicker">{kicker}</span>
    <span class="tc-badge {badge_cls}">{html.escape(analytics.tier_label)}</span>
  </div>
  <div class="tc-body">
    <div style="display:flex;justify-content:center;color:#FFFFFF;">{donut_svg}</div>
    <div class="tc-bars">{"".join(bars_html)}</div>
  </div>
  <div class="tc-foot">{tags_html}</div>
</div>""",
        unsafe_allow_html=True,
    )


def _render_home() -> None:
    hero_donut = _build_donut_svg(8.6, "#3DDBD9", size=104)
    st.markdown(
        f"""<div class="brand-hero">
  <div class="bh-grid">
    <div>
      <div class="bh-status-pill"><span class="bh-pulse"></span>CADENCE AI AGENT v2.4  //  IBM WATSONX ORCHESTRATE</div>
      <div class="bh-title">Autonomous Interview <span class="bh-title-accent">Intelligence &amp; Coaching</span></div>
      <div class="bh-sub">
        Your personal AI interview partner. Generate role-calibrated study roadmaps,
        rehearse with real-time neural voice &amp; local webcam presentation coaching, and export
        executive PDF scorecards with multi-axis competency graphs.
      </div>
      <div class="bh-stats">
        <div class="bh-stat"><div class="bh-stat-num">5-Axis</div><div class="bh-stat-lbl">Competency Radar</div></div>
        <div class="bh-stat"><div class="bh-stat-num">10 Langs</div><div class="bh-stat-lbl">Multilingual + RTL</div></div>
        <div class="bh-stat"><div class="bh-stat-num">Zero-Upload</div><div class="bh-stat-lbl">Edge Gaze Proctor</div></div>
        <div class="bh-stat"><div class="bh-stat-num">Vector PDF</div><div class="bh-stat-lbl">Rated Dossiers</div></div>
      </div>
    </div>
    <div class="bh-preview">
      <div class="bhp-head">
        <span class="bhp-title">LIVE AGENT TELEMETRY // SAMPLE SCORECARD</span>
        <span class="bhp-badge">STRONG HIRE</span>
      </div>
      <div class="bhp-body">
        <div style="color:#FFFFFF;flex-shrink:0;">{hero_donut}</div>
        <div class="bhp-bars">
          <div class="bhp-bar-row"><div class="bhp-bar-meta"><span>Technical Depth</span><span>8.8</span></div><div class="bhp-track"><div class="bhp-fill" style="width:88%"></div></div></div>
          <div class="bhp-bar-row"><div class="bhp-bar-meta"><span>System Design</span><span>8.4</span></div><div class="bhp-track"><div class="bhp-fill" style="width:84%"></div></div></div>
          <div class="bhp-bar-row"><div class="bhp-bar-meta"><span>Communication</span><span>8.9</span></div><div class="bhp-track"><div class="bhp-fill" style="width:89%"></div></div></div>
          <div class="bhp-bar-row"><div class="bhp-bar-meta"><span>Gaze Integrity</span><span>100%</span></div><div class="bhp-track"><div class="bhp-fill" style="width:100%"></div></div></div>
        </div>
      </div>
      <div class="bhp-foot">
        <span class="bhp-tag">NEURAL TTS</span>
        <span class="bhp-tag">LIVE STT</span>
        <span class="bhp-tag">MEDIAPIPE MESH</span>
        <span class="bhp-tag">WATSONX AGENT</span>
      </div>
    </div>
  </div>
</div>
<div class="cap-grid">
  <div class="cap-tile"><div class="cap-kicker">01 // ROADMAP ENGINE</div><div class="cap-name">Adaptive Prep Plans</div><div class="cap-desc">Role &amp; JD-aligned concepts, model answers, STAR drills, and 14-day schedules.</div></div>
  <div class="cap-tile teal"><div class="cap-kicker">02 // VOICE LOOP</div><div class="cap-name">Neural AI Interviewer</div><div class="cap-desc">Natural neural speech questions paired with live dictation and mic recording.</div></div>
  <div class="cap-tile"><div class="cap-kicker">03 // EDGE VISION</div><div class="cap-name">Video Delivery Coach</div><div class="cap-desc">Local MediaPipe FaceMesh tracks eye contact, posture &amp; gaze — zero video leaves.</div></div>
  <div class="cap-tile teal"><div class="cap-kicker">04 // ANALYTICS PDF</div><div class="cap-name">Rated Graph Dossiers</div><div class="cap-desc">Donut gauges, 5-axis radar charts, trajectory plots, and structured Carbon tables.</div></div>
</div>""",
        unsafe_allow_html=True,
    )

    if ss.get("auth_user"):
        u = ss["auth_user"]
        handle = u.get("username") or u.get("email", "").split("@")[0]
        st.success(f"Signed in as **{u['name']}** (`@{handle}`) — profile & history synced.")

    st.markdown(
        f"""<div class="launchpad-head">
  <div>
    <div class="lh-eyebrow">TRAINING STUDIO // SELECT YOUR WORKFLOW</div>
    <div class="sec-title" style="margin:0;">{t("choose_mode", lang)}</div>
    <div class="sec-sub" style="margin:0.15rem 0 0;">{t("choose_mode_sub", lang)}</div>
  </div>
</div>""",
        unsafe_allow_html=True,
    )

    prep_sel = ss["c_mode"] == "prep"
    iv_sel = ss["c_mode"] == "interview"

    col_prep, col_iv = st.columns(2, gap="large")
    with col_prep:
        st.markdown(
            f"""<div class="mode-studio-card {'selected' if prep_sel else ''}">
  <div class="msc-banner">
    <div>
      <div class="msc-kicker">MODE 01 // ROADMAP &amp; STUDY</div>
      <div class="msc-title">{t('prep_plan_mode', lang)}</div>
    </div>
    <span class="msc-pill">{'ACTIVE' if prep_sel else 'AVAILABLE'}</span>
  </div>
  <div class="msc-body">
    <div class="msc-desc">
      Build a comprehensive study roadmap calibrated to your target role, skills, and job description — complete with interactive AI follow-up coaching.
    </div>
    <div class="msc-features">
      <div class="msc-feat"><span class="msc-check">✓</span> Top 10 model answers</div>
      <div class="msc-feat"><span class="msc-check">✓</span> 14-day study schedule</div>
      <div class="msc-feat"><span class="msc-check">✓</span> STAR behavioral drills</div>
      <div class="msc-feat"><span class="msc-check">✓</span> Graph PDF + MD dossier</div>
    </div>
  </div>
</div>""",
            unsafe_allow_html=True,
        )
        if st.button(
            "✓ Active Mode: Prep Plan" if prep_sel else "Select Prep Plan Mode",
            key="btn_mode_prep",
            type="primary" if prep_sel else "secondary",
            use_container_width=True,
        ):
            ss["c_mode"] = "prep"
            st.rerun()

    with col_iv:
        st.markdown(
            f"""<div class="mode-studio-card {'selected' if iv_sel else ''}">
  <div class="msc-banner">
    <div>
      <div class="msc-kicker">MODE 02 // SIMULATED ASSESSMENT</div>
      <div class="msc-title">{t('mock_iv_mode', lang)}</div>
    </div>
    <span class="msc-pill">{'ACTIVE' if iv_sel else 'AVAILABLE'}</span>
  </div>
  <div class="msc-body">
    <div class="msc-desc">
      Rehearse a conversational AI interview starting with a warm introduction, neural spoken prompts, mic recording, and live video delivery analysis.
    </div>
    <div class="msc-features">
      <div class="msc-feat"><span class="msc-check">✓</span> Neural AI voice + warm intro</div>
      <div class="msc-feat"><span class="msc-check">✓</span> Cam + mic pre-flight check</div>
      <div class="msc-feat"><span class="msc-check">✓</span> Eye contact &amp; posture HUD</div>
      <div class="msc-feat"><span class="msc-check">✓</span> Live Telemetry Scorecard</div>
    </div>
  </div>
</div>""",
            unsafe_allow_html=True,
        )
        if st.button(
            "✓ Active Mode: Live Mock Interview" if iv_sel else "Select Live Mock Interview",
            key="btn_mode_iv",
            type="primary" if iv_sel else "secondary",
            use_container_width=True,
        ):
            ss["c_mode"] = "interview"
            st.rerun()

    active_mode_lbl = t("prep_plan_mode", lang) if prep_sel else t("mock_iv_mode", lang)
    st.markdown(
        f"""<div class="launch-dock">
  <div>
    <div class="ld-title">Ready to launch: {html.escape(active_mode_lbl)}</div>
    <div class="ld-sub">Configure candidate profile, target role, or load a 1-click demo session on the next step.</div>
  </div>
</div>""",
        unsafe_allow_html=True,
    )

    act_col, check_col, _ = st.columns([2.2, 2.0, 3.8], gap="small")
    with act_col:
        st.button(
            t("continue", lang),
            key="home_continue",
            type="primary",
            use_container_width=True,
            on_click=_nav_to,
            args=(SCREEN_SETUP,),
        )
    with check_col:
        if st.button("Verify watsonx Connection", key="home_conn_test", use_container_width=True):
            with st.spinner("Testing IBM Cloud IAM handshake..."):
                ok, msg = check_connection(config=ORCH_CFG, session_state=ss)
            ss["conn_check_ok"] = ok
            ss["conn_check_msg"] = msg

    if ss.get("conn_check_msg"):
        if ss.get("conn_check_ok"):
            st.success(ss["conn_check_msg"])
        else:
            st.error(ss["conn_check_msg"])

    st.markdown(
        """<div class="pipeline-strip">
  <div class="arch-step"><div class="cap-kicker">STEP 01 // CONTEXT</div><div class="cap-desc">Role, experience, skills, and optional JD calibrate the watsonx Orchestrate persona.</div></div>
  <div class="arch-step"><div class="cap-kicker">STEP 02 // MULTIMODAL LOOP</div><div class="cap-desc">Neural TTS voice + mic capture + client-side MediaPipe FaceMesh run seamlessly.</div></div>
  <div class="arch-step"><div class="cap-kicker">STEP 03 // RATED DOSSIER</div><div class="cap-desc">Live Telemetry Scorecard + downloadable Carbon PDF with radar &amp; trajectory graphs.</div></div>
</div>""",
        unsafe_allow_html=True,
    )


def _on_setup_submit() -> None:
    """Validate Setup inputs in an on_click callback before screen rendering."""
    name = str(ss.get("inp_name", "")).strip()
    role_sel = ss.get("inp_role_sel", ROLES[0])
    role = (
        str(ss.get("inp_role_custom", "")).strip()
        if role_sel == "(Custom role)"
        else str(role_sel).strip()
    )
    skills = str(ss.get("inp_skills", "")).strip()
    missing = [
        lbl
        for lbl, val in [
            (t("full_name", lang), name),
            (t("target_role", lang), role),
            (t("key_skills", lang), skills),
        ]
        if not val
    ]
    if missing:
        ss["setup_error"] = f"Please complete required field(s): {', '.join(missing)}"
        return

    ss["setup_error"] = ""
    ss.update(
        {
            "c_name": name,
            "c_role": role,
            "c_exp": ss.get("inp_exp", ss["c_exp"]),
            "c_skills": skills,
            "c_notes": str(ss.get("inp_notes", "")).strip(),
            "c_jd": str(ss.get("inp_jd", "")).strip(),
            "c_style": ss.get("inp_style", ss["c_style"]),
            "c_difficulty": ss.get("inp_diff", ss["c_difficulty"]),
            "c_q_count": int(ss.get("inp_qcount", ss["c_q_count"])),
            "c_use_cam": bool(ss.get("inp_use_cam", ss.get("c_use_cam", True))),
            "c_voice": str(ss.get("inp_voice", ss.get("c_voice", list(VOICE_PERSONAS.keys())[0]))),
        }
    )
    if ss["c_mode"] == "prep":
        ss["pending_action"] = "run_prep"
    elif ss["c_use_cam"]:
        _reset_interview_state()
        ss["screen"] = SCREEN_CAM_GATE
    else:
        _reset_interview_state()
        ss["pending_action"] = "start_iv_nocam"


def _render_setup() -> None:
    nav_back, nav_title = st.columns([1.2, 8.8], gap="small")
    with nav_back:
        st.button(
            t("back", lang),
            key="setup_back",
            use_container_width=True,
            on_click=_nav_to,
            args=(SCREEN_HOME,),
        )
    with nav_title:
        mode_name = t("prep_plan_mode", lang) if ss["c_mode"] == "prep" else t("mock_iv_mode", lang)
        st.markdown(
            f'<div class="sec-title">{t("setup_title", lang)} — {mode_name}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(f'<div class="sec-sub">{t("setup_sub", lang)}</div>', unsafe_allow_html=True)

    if ss.get("setup_notice"):
        st.success(ss["setup_notice"])
        ss["setup_notice"] = ""

    st.caption("Quick-Start Presets & Demo Autofill (fills all fields below for an instant test session):")
    p_cols = st.columns(len(SAMPLE_PERSONAS) + 1, gap="small")
    for idx, persona in enumerate(SAMPLE_PERSONAS):
        with p_cols[idx]:
            st.button(
                f"Load: {persona['label']}",
                key=f"preset_{idx}",
                use_container_width=True,
                on_click=_load_persona_cb,
                args=(persona,),
            )
    with p_cols[-1]:
        st.button(
            "🎲 Fill Demo Profile",
            key="preset_dummy",
            type="secondary",
            use_container_width=True,
            on_click=_load_dummy_cb,
        )

    role_opts = ["(Custom role)"] + ROLES
    saved_role = ss["c_role"]
    ss.setdefault("inp_name", ss["c_name"])
    ss.setdefault("inp_role_sel", saved_role if saved_role in role_opts else "(Custom role)")
    ss.setdefault("inp_role_custom", "" if saved_role in ROLES else saved_role)
    ss.setdefault(
        "inp_exp",
        ss["c_exp"] if ss["c_exp"] in EXPERIENCE_LEVELS else EXPERIENCE_LEVELS[2],
    )
    ss.setdefault("inp_skills", ss["c_skills"])
    ss.setdefault("inp_notes", ss["c_notes"])
    ss.setdefault("inp_jd", ss.get("c_jd", ""))

    with st.container(border=True):
        st.markdown("**Candidate Profile**")
        f1, f2 = st.columns(2, gap="large")
        with f1:
            c_name = st.text_input(
                t("full_name", lang),
                placeholder="e.g. Alex Rivera",
                key="inp_name",
            )
            selected_role = st.selectbox(
                t("target_role", lang),
                options=role_opts,
                key="inp_role_sel",
            )
            if selected_role == "(Custom role)":
                c_role = st.text_input(
                    "Custom Target Role",
                    placeholder="e.g. Platform Reliability Engineer",
                    key="inp_role_custom",
                )
            else:
                c_role = selected_role

            c_exp = st.selectbox(
                t("experience", lang),
                options=EXPERIENCE_LEVELS,
                key="inp_exp",
            )

        with f2:
            c_skills = st.text_area(
                t("key_skills", lang),
                placeholder="e.g. Python, FastAPI, Kubernetes, IBM Cloud, SQL",
                height=110,
                key="inp_skills",
            )
            c_notes = st.text_area(
                t("notes", lang),
                placeholder="e.g. Emphasise system design trade-offs and cloud security.",
                height=80,
                key="inp_notes",
            )

        with st.expander(t("jd_context", lang), expanded=bool(ss.get("inp_jd"))):
            c_jd = st.text_area(
                "Paste target job description or key resume bullets",
                placeholder="Paste relevant requirements or project highlights so watsonx Orchestrate tailors questions directly to them...",
                height=120,
                label_visibility="collapsed",
                key="inp_jd",
            )

    if ss["c_mode"] == "interview":
        with st.container(border=True):
            st.markdown("**Interview Configuration**")
            ic1, ic2, ic3 = st.columns([2, 2, 2], gap="large")
            with ic1:
                c_style = st.radio(
                    t("iv_style", lang),
                    options=INTERVIEW_STYLES,
                    index=(
                        INTERVIEW_STYLES.index(ss["c_style"])
                        if ss["c_style"] in INTERVIEW_STYLES
                        else 2
                    ),
                    horizontal=True,
                    key="inp_style",
                )
            with ic2:
                c_difficulty = st.selectbox(
                    t("iv_difficulty", lang),
                    options=DIFFICULTIES,
                    index=(
                        DIFFICULTIES.index(ss["c_difficulty"])
                        if ss["c_difficulty"] in DIFFICULTIES
                        else 0
                    ),
                    key="inp_diff",
                )
            with ic3:
                c_q_count = st.slider(
                    t("num_questions", lang),
                    min_value=3,
                    max_value=7,
                    value=ss["c_q_count"],
                    key="inp_qcount",
                )
            v_col1, v_col2, v_col3 = st.columns([2, 2.2, 1.4], gap="large")
            with v_col1:
                c_use_cam = st.toggle(
                    t("enable_cam", lang),
                    value=ss.get("c_use_cam", True),
                    key="inp_use_cam",
                )
            with v_col2:
                voice_opts = list(VOICE_PERSONAS.keys())
                cur_voice = ss.get("c_voice", voice_opts[0])
                v_idx = voice_opts.index(cur_voice) if cur_voice in voice_opts else 0
                selected_voice = st.selectbox(
                    "AI Interviewer Voice (Neural)",
                    options=voice_opts,
                    index=v_idx,
                    key="inp_voice",
                )
                ss["c_voice"] = selected_voice
            with v_col3:
                st.markdown("<div style='height:1.55rem'></div>", unsafe_allow_html=True)
                if st.button("🔊 Preview Voice", key="btn_preview_voice", use_container_width=True):
                    sample_mp3 = synthesize_speech(
                        "Hi there! Welcome to your CADENCE AI interview. Let's start with a quick introduction.",
                        lang_code=lang,
                        voice_name=VOICE_PERSONAS.get(selected_voice, "en-US-AriaNeural"),
                    )
                    if sample_mp3:
                        st.audio(sample_mp3, format="audio/mp3", autoplay=True)
                    else:
                        st.warning("Voice preview unavailable offline.")
    else:
        c_style = ss["c_style"]
        c_difficulty = ss["c_difficulty"]
        c_q_count = ss["c_q_count"]
        c_use_cam = ss.get("c_use_cam", True)

    btn_go, btn_reset, _ = st.columns([2.4, 1.8, 3.8], gap="small")
    with btn_go:
        if ss["c_mode"] == "prep":
            action_label = t("start_gen", lang)
        else:
            action_label = t("start_iv", lang) if c_use_cam else t("start_iv_nocam", lang)
        st.button(
            action_label,
            key="setup_go",
            type="primary",
            use_container_width=True,
            on_click=_on_setup_submit,
        )
    with btn_reset:
        st.button(
            t("reset", lang),
            key="setup_reset",
            use_container_width=True,
            on_click=_reset_session_cb,
        )

    if ss.get("setup_error"):
        st.error(ss["setup_error"])


def _render_cam_gate() -> None:
    back_c, head_c = st.columns([1.2, 8.8], gap="small")
    with back_c:
        if st.button(t("back", lang), key="cam_back", use_container_width=True):
            _go(SCREEN_SETUP)
    with head_c:
        st.markdown('<div class="sec-title">Camera &amp; Microphone Pre-Flight Check</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="sec-sub">Verify your webcam, microphone audio level, and browser speech support — all video stays in your browser.</div>',
            unsafe_allow_html=True,
        )

    cam_col, rules_col = st.columns([5.8, 4.2], gap="large")

    with cam_col:
        with st.container(border=True):
            cam_res = mount_camera_gate()
            confirmed = getattr(cam_res, "confirmed", None) if cam_res else None
            if confirmed:
                if isinstance(confirmed, dict):
                    _begin_interview(
                        cam_ok=bool(confirmed.get("cam_ok", True)),
                        mic_ok=bool(confirmed.get("mic_ok", True)),
                    )
                else:
                    _begin_interview(cam_ok=True, mic_ok=True)

        st.markdown("<div style='height:0.45rem'></div>", unsafe_allow_html=True)
        if st.button("Skip Pre-Flight & Enter Room", key="cam_skip_btn", use_container_width=True):
            _begin_interview(cam_ok=False, mic_ok=False)

    with rules_col:
        with st.container(border=True):
            st.markdown(
                """<div style="font-family:'IBM Plex Sans',system-ui,sans-serif;">
  <div style="display:flex;align-items:center;justify-content:space-between;gap:0.5rem;margin-bottom:0.55rem;">
    <span style="font-family:'IBM Plex Mono',monospace;font-size:0.7rem;font-weight:700;letter-spacing:0.06em;color:var(--ibm-blue);text-transform:uppercase;">Proctoring Policy</span>
    <span style="font-family:'IBM Plex Mono',monospace;font-size:0.68rem;font-weight:700;padding:2px 8px;border-radius:999px;background:var(--warn-bg);color:var(--warn-fg);border:1px solid var(--warn-border);">MONITORED SESSION</span>
  </div>
  <h3 style="margin:0 0 0.45rem;font-size:1.05rem;font-weight:700;color:var(--text-primary);">Interview Rules &amp; Regulations</h3>
  <p style="margin:0 0 0.85rem;font-size:0.84rem;color:var(--text-secondary);line-height:1.5;">Please review these integrity rules before entering the live interview room:</p>
  <div style="display:flex;flex-direction:column;gap:0.62rem;">
    <div style="padding:0.62rem 0.75rem;border-radius:6px;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);border-left:3px solid var(--ibm-blue);">
      <div style="font-size:0.83rem;font-weight:700;color:var(--text-primary);margin-bottom:0.18rem;">1. Forced Fullscreen Mode</div>
      <div style="font-size:0.79rem;color:var(--text-secondary);line-height:1.45;">The interview runs in mandatory fullscreen mode. Exiting fullscreen pauses access until you re-enter fullscreen.</div>
    </div>
    <div style="padding:0.62rem 0.75rem;border-radius:6px;background:var(--warn-bg);border:1px solid var(--warn-border);border-left:3px solid var(--ibm-red);">
      <div style="font-size:0.83rem;font-weight:700;color:var(--warn-fg);margin-bottom:0.18rem;">2. No Tab or Window Switching (3-Warning Limit)</div>
      <div style="font-size:0.79rem;color:var(--text-primary);line-height:1.48;">Switching tabs or leaving the interview window is prohibited and <strong>will negatively affect your final score</strong>:<br>&bull; <strong>1st &amp; 2nd switch:</strong> Formal warning + score penalty.<br>&bull; <strong>3rd switch:</strong> <strong>Final Warning</strong> issued.<br>&bull; <strong>4th switch:</strong> Interview is <strong>ended immediately</strong> and the violation reason is logged on your Scorecard.</div>
    </div>
    <div style="padding:0.62rem 0.75rem;border-radius:6px;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);border-left:3px solid var(--ibm-teal);">
      <div style="font-size:0.83rem;font-weight:700;color:var(--text-primary);margin-bottom:0.18rem;">3. Live Camera &amp; Gaze Proctoring</div>
      <div style="font-size:0.79rem;color:var(--text-secondary);line-height:1.45;">Your session is monitored for eye contact, camera presence, posture, and multiple faces. Stay centered in a well-lit area.</div>
    </div>
    <div style="padding:0.62rem 0.75rem;border-radius:6px;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);border-left:3px solid var(--ibm-amber);">
      <div style="font-size:0.83rem;font-weight:700;color:var(--text-primary);margin-bottom:0.18rem;">4. Fair Conduct &amp; Zero-Upload Privacy</div>
      <div style="font-size:0.79rem;color:var(--text-secondary);line-height:1.45;">Answer independently without external AI tools, notes, or other people. All webcam processing stays strictly in your browser — no video is uploaded.</div>
    </div>
  </div>
  <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:0.45rem;margin-top:0.85rem;">
    <div style="padding:0.45rem 0.5rem;border-radius:5px;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);text-align:center;">
      <div class="mono" style="font-size:0.8rem;font-weight:700;color:var(--ibm-blue);">3 Max</div>
      <div style="font-size:0.66rem;color:var(--text-muted);">Tab Warnings</div>
    </div>
    <div style="padding:0.45rem 0.5rem;border-radius:5px;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);text-align:center;">
      <div class="mono" style="font-size:0.8rem;font-weight:700;color:var(--ibm-red);">4th = End</div>
      <div style="font-size:0.66rem;color:var(--text-muted);">Auto-Terminate</div>
    </div>
    <div style="padding:0.45rem 0.5rem;border-radius:5px;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);text-align:center;">
      <div class="mono" style="font-size:0.8rem;font-weight:700;color:var(--ibm-teal);">Local Only</div>
      <div style="font-size:0.66rem;color:var(--text-muted);">Zero Video Upload</div>
    </div>
  </div>
</div>""",
                unsafe_allow_html=True,
            )


@st.dialog("Interview Complete")
def _show_interview_complete_popup(candidate_name: str, total_q: int) -> None:
    """Short timed popup thanking the candidate before navigating to the Scorecard."""
    st.markdown(
        f"""<div style="text-align:center;padding:0.4rem 0 0.7rem;">
  <div style="font-size:2.2rem;margin-bottom:0.35rem;">🎉</div>
  <h3 style="margin:0 0 0.45rem;">Thank you, {html.escape(candidate_name)}!</h3>
  <p style="margin:0;color:var(--text-secondary);font-size:0.92rem;line-height:1.5;">
    You have completed all <strong>{total_q}</strong> interview questions.<br>
    Getting to your results &amp; evaluation scorecard shortly...
  </p>
</div>""",
        unsafe_allow_html=True,
    )
    bar = st.progress(0, text="Preparing your Scorecard...")
    if st.button("View Results Now →", key="popup_go_report", type="primary", use_container_width=True):
        ss["iv_completing"] = False
        ss["screen"] = SCREEN_REPORT
        st.rerun()
    for step in range(24):
        time.sleep(0.1)
        pct = int(((step + 1) / 24) * 100)
        bar.progress(pct, text=f"Getting to your results... ({pct}%)")
    ss["iv_completing"] = False
    ss["screen"] = SCREEN_REPORT
    st.rerun()


def _render_interview() -> None:
    qa = ss["iv_qa_log"]
    cur = ss["iv_current_q"]
    tot = ss["c_q_count"]

    if ss.get("iv_completing"):
        _show_interview_complete_popup(ss.get("c_name") or "Candidate", tot)
        return
    if ss.get("iv_pending_answer") and ss.get("iv_pending_q") == cur:
        _process_pending_interview_answer()
        return

    guard_res = mount_interview_guard(
        session_id=ss.get("iv_session_id") or "default",
        initial_warnings=0,
        max_warnings=3,
        rtl=lang in RTL_LANGUAGES,
    )
    guard_ev = getattr(guard_res, "guard_event", None) if guard_res else None
    if isinstance(guard_ev, dict) and guard_ev.get("ts"):
        ev_ts = int(guard_ev["ts"])
        if ev_ts != ss.get("iv_last_guard_ts"):
            ss["iv_last_guard_ts"] = ev_ts
            ss["iv_tab_warnings"] = max(
                int(ss.get("iv_tab_warnings", 0) or 0),
                int(guard_ev.get("count", 0) or 0),
            )
            ev_list = guard_ev.get("events")
            if isinstance(ev_list, list):
                ss["iv_tab_events"] = ev_list
            if guard_ev.get("terminated"):
                reason = str(
                    guard_ev.get("reason")
                    or "Interview ended automatically: switched tabs 4 times (exceeded the 3-warning limit)."
                )
                _finalize_interview_early(termination_reason=reason)
                st.rerun()

    pct = min(1.0, max(0.0, (cur - 1) / max(tot, 1)))
    stage_badge = (
        f"WARM-UP & INTRO  ·  Q{cur} OF {tot}"
        if cur == 1
        else f"QUESTION {cur} OF {tot}"
    )

    st.markdown(
        f"""
        <div class="iv-stage-bar">
          <div>
            <div class="iv-stage-role">Live Mock Interview — {ss['c_role']}</div>
            <div class="iv-stage-meta">{ss['c_name']}  ·  {ss['c_exp']}  ·  {ss['c_style']}  ·  {ss['c_difficulty']}</div>
          </div>
          <div class="iv-stage-prog">{stage_badge}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(pct)

    cam_col, ai_col = st.columns([3.6, 6.4], gap="large")

    with cam_col:
        with st.container(border=True):
            if ss.get("iv_cam_ok"):
                proctor_res = mount_proctor_cam()
                # Silently collect vision & behavior telemetry for end-of-session scorecard (no mid-interview alerts/reruns)
                pres_stats = getattr(proctor_res, "presentation_stats", None) if proctor_res else None
                if isinstance(pres_stats, dict) and pres_stats.get("ts"):
                    st_ts = int(pres_stats["ts"])
                    if st_ts != ss.get("iv_last_stats_ts"):
                        ss["iv_last_stats_ts"] = st_ts
                        counts = pres_stats.get("counts") or {}
                        events = pres_stats.get("events") or []
                        ss["iv_video_metrics"] = {
                            "eye_contact": int(pres_stats.get("eye_contact", 0)),
                            "posture": int(pres_stats.get("posture", 0)),
                            "engagement": int(pres_stats.get("engagement", 0)),
                            "presence": int(pres_stats.get("presence", 0)),
                            "samples": int(pres_stats.get("samples", 0)),
                            "counts": counts,
                        }
                        if isinstance(events, list):
                            ss["iv_proctor_events"] = events
                        ss["iv_warnings"] = sum(
                            int(v) for v in counts.values() if isinstance(v, (int, float))
                        )
            else:
                st.markdown(
                    """
                    <div style="background:#0B0F17;color:#CBD5E1;border-radius:8px;
                      padding:2.2rem 1rem;text-align:center;font-size:0.85rem;">
                      <div style="font-size:1.6rem;margin-bottom:0.4rem;">🎙</div>
                      <strong>Practice Mode (Audio / Text)</strong><br>
                      <span style="color:#8D8D8D;font-size:0.78rem;">Camera disabled for this session</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            answered_so_far = sum(1 for item in qa if item.get("answer"))
            alerts_cnt = ss.get("iv_warnings", 0)
            tab_warn_cnt = int(ss.get("iv_tab_warnings", 0) or 0)
            if ss.get("iv_cam_ok"):
                gaze_val = str(alerts_cnt)
                gaze_color = "#DA1E28" if alerts_cnt > 0 else "#007D79"
            else:
                gaze_val = "Camera Off"
                gaze_color = "var(--text-muted)"
            tab_val = f"{min(tab_warn_cnt, 3)} / 3" + (" (Final)" if tab_warn_cnt >= 3 else "")
            tab_color = (
                "#DA1E28"
                if tab_warn_cnt >= 3
                else ("#B28600" if tab_warn_cnt > 0 else "#007D79")
            )
            st.markdown(
                f"""<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:0.45rem;margin-top:0.6rem;">
  <div style="padding:0.5rem 0.6rem;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);border-radius:6px;">
    <div style="font-size:0.64rem;color:var(--text-muted);text-transform:uppercase;">Progress</div>
    <div class="mono" style="font-size:0.82rem;font-weight:700;color:var(--ibm-blue);">{answered_so_far} / {tot}</div>
  </div>
  <div style="padding:0.5rem 0.6rem;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);border-radius:6px;">
    <div style="font-size:0.64rem;color:var(--text-muted);text-transform:uppercase;">Gaze Alerts</div>
    <div class="mono" style="font-size:0.82rem;font-weight:700;color:{gaze_color};">{gaze_val}</div>
  </div>
  <div style="padding:0.5rem 0.6rem;background:var(--bg-surface-alt);border:1px solid var(--border-subtle);border-radius:6px;">
    <div style="font-size:0.64rem;color:var(--text-muted);text-transform:uppercase;">Tab Warnings</div>
    <div class="mono" style="font-size:0.82rem;font-weight:700;color:{tab_color};">{tab_val}</div>
  </div>
</div>""",
                unsafe_allow_html=True,
            )
            if ss.get("iv_cam_ok"):
                st.caption("Detailed camera & presentation feedback is shown in your final Scorecard.")

    with ai_col:
        with st.container(border=True):
            st.markdown("**Interviewer Conversation**")
            if len(qa) > 1:
                with st.expander(f"Previous Questions & Feedback ({len(qa) - 1})", expanded=False):
                    for idx, entry in enumerate(qa[:-1], 1):
                        if entry.get("question"):
                            with st.chat_message("assistant", avatar="🤖"):
                                st.markdown(f"**Q{idx}:** {entry['question']}")
                        if entry.get("answer"):
                            with st.chat_message("user", avatar="👤"):
                                st.markdown(entry["answer"])
                        if entry.get("feedback"):
                            with st.chat_message("assistant", avatar="💡"):
                                st.markdown(f"**Feedback:** {entry['feedback']}")

            # Show feedback from the previous question right above the active question
            if len(qa) >= 2 and qa[-2].get("feedback"):
                with st.chat_message("assistant", avatar="💡"):
                    st.markdown(f"**Feedback on Q{len(qa) - 1}:** {qa[-2]['feedback']}")

            if qa:
                active_entry = qa[-1]
                if active_entry.get("question"):
                    with st.chat_message("assistant", avatar="🤖"):
                        st.markdown(active_entry["question"])
                if active_entry.get("answer"):
                    with st.chat_message("user", avatar="👤"):
                        st.markdown(active_entry["answer"])
                    if len(qa) == cur and not ss.get("iv_pending_answer"):
                        recover_lbl = (
                            "Generate Final Scorecard →"
                            if cur >= tot
                            else f"Load Question {cur + 1} of {tot} →"
                        )
                        if st.button(recover_lbl, key="iv_recover_next", type="primary", use_container_width=True):
                            _submit_interview_answer(active_entry["answer"])

            if ss.get("iv_last_audio"):
                if not ss["iv_mute"]:
                    turn_id = ss.get("iv_audio_turn_id", cur)
                    nonce = ss.get("iv_replay_nonce", 0)
                    with st.container(key=f"ai_aud_turn_{turn_id}_{nonce}"):
                        st.audio(ss["iv_last_audio"], format="audio/mp3", autoplay=True)
                aud_c1, aud_c2 = st.columns([3, 1.3], gap="small")
                with aud_c1:
                    mute_val = st.toggle("Mute AI Voice", value=ss["iv_mute"], key="iv_mute_tog")
                    if mute_val != ss["iv_mute"]:
                        ss["iv_mute"] = mute_val
                        st.rerun()
                with aud_c2:
                    if st.button("🔊 Replay Voice", key="iv_replay", use_container_width=True):
                        ss["iv_mute"] = False
                        ss["iv_replay_nonce"] = ss.get("iv_replay_nonce", 0) + 1
                        st.rerun()

            st.divider()
            mic_badge = "Verified" if ss.get("iv_mic_ok") else "Allow mic prompt when recording"
            st.markdown(f"**Your Response** &nbsp; <span style='font-size:0.76rem;color:var(--text-secondary);'>(🎙 Mic: {mic_badge})</span>", unsafe_allow_html=True)

            tab_live, tab_mic, tab_text = st.tabs(
                ["Live Dictation (Chrome/Edge)", "Record Audio (All Browsers)", "Type Answer"]
            )

            with tab_live:
                speech_res = mount_live_speech(question_num=cur, lang_code=lang)
                submitted = (
                    getattr(speech_res, "submitted_text", None) if speech_res else None
                )
                if isinstance(submitted, dict) and submitted.get("text"):
                    sub_ts = int(submitted.get("ts", 0) or 0)
                    if sub_ts != ss.get("iv_last_submit_ts"):
                        ss["iv_last_submit_ts"] = sub_ts
                        _submit_interview_answer(str(submitted["text"]))

            with tab_mic:
                recorded_audio = st.audio_input(
                    "Record your spoken answer",
                    key=f"aud_in_{cur}",
                )
                if recorded_audio is not None:
                    raw_bytes = recorded_audio.getvalue()
                    digest = hash(raw_bytes)
                    if digest != ss.get("iv_last_audio_digest"):
                        ss["iv_last_audio_digest"] = digest
                        with st.spinner("Transcribing audio..."):
                            transcript, err = transcribe_audio_bytes(raw_bytes, lang_code=lang)
                        if err:
                            st.warning(err)
                        else:
                            ss["iv_audio_draft"] = transcript
                            ss["mic_draft_box"] = transcript

                mic_draft = st.text_area(
                    "Transcribed Answer (editable before submitting)",
                    value=ss.get("iv_audio_draft", ""),
                    height=100,
                    key="mic_draft_box",
                )
                if st.button(
                    "Submit Transcribed Answer",
                    key="mic_sub",
                    type="primary",
                    use_container_width=True,
                ):
                    if mic_draft.strip():
                        _submit_interview_answer(mic_draft)
                    else:
                        st.warning("Record audio or enter an answer first.")

            with tab_text:
                with st.form(key="text_ans_form", clear_on_submit=True):
                    typed_ans = st.text_area(
                        "Type your answer",
                        height=115,
                        placeholder="Structure your answer clearly (e.g., Context -> Approach -> Trade-offs -> Outcome)...",
                        label_visibility="collapsed",
                    )
                    submitted_text_btn = st.form_submit_button(
                        "Submit Typed Answer",
                        type="primary",
                        use_container_width=True,
                    )
                if submitted_text_btn:
                    if typed_ans.strip():
                        _submit_interview_answer(typed_ans)
                    else:
                        st.warning("Please enter an answer before submitting.")

            st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
            if st.button(
                "End Interview & Generate Scorecard",
                key="iv_end_early",
                use_container_width=True,
                on_click=lambda: ss.update({"pending_action": "end_iv_early"}),
            ):
                pass


def _render_prep() -> None:
    h_back, h_title, h_switch = st.columns([1.2, 6.3, 2.5], gap="small")
    with h_back:
        st.button(
            t("back", lang),
            key="pp_back",
            use_container_width=True,
            on_click=_nav_to,
            args=(SCREEN_SETUP,),
        )
    with h_title:
        st.markdown(
            f'<div class="sec-title">Preparation Plan — {ss["c_name"] or "Candidate"}</div>',
            unsafe_allow_html=True,
        )
        st.caption(f"{ss['c_role']}  ·  {ss['c_exp']}")
    with h_switch:
        st.button(
            "Switch to Mock Interview →",
            key="pp_to_iv",
            type="primary",
            use_container_width=True,
            on_click=_nav_to,
            args=(SCREEN_SETUP,),
            kwargs={"c_mode": "interview"},
        )

    tags = [ss["c_role"]] + [s.strip() for s in ss["c_skills"].split(",") if s.strip()]
    chips_html = "".join(f'<span class="c-tag blue">{html.escape(tag)}</span>' for tag in tags[:8])
    st.markdown(f'<div class="c-tags" style="margin-bottom:0.75rem">{chips_html}</div>', unsafe_allow_html=True)

    _render_analytics_panel("Prep Plan", ss["pp_result"])
    _render_exports("pp_top", "Prep Plan", ss["pp_result"], followups=ss["pp_followups"])
    st.markdown("<div style='height:0.75rem'></div>", unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown(ss["pp_result"])

    st.markdown("<div style='height:1rem'></div>", unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("**Ask Follow-Up Questions to Your watsonx Orchestrate Coach**")
        st.caption("Drill deeper into any topic, ask for harder system design scenarios, or request flashcard drills.")

        for msg in ss["pp_followups"]:
            avatar = "👤" if msg["role"] == "user" else "🤖"
            with st.chat_message(msg["role"], avatar=avatar):
                st.markdown(msg["content"])

        with st.form(key="pp_followup_form", clear_on_submit=True):
            fu_q = st.text_input(
                "Follow-up question",
                placeholder="e.g. Give me 3 harder Kubernetes troubleshooting scenarios with model answers...",
                label_visibility="collapsed",
            )
            fu_submit = st.form_submit_button("Ask Coach", type="primary")

        if fu_submit and fu_q.strip():
            user_q = fu_q.strip()
            with st.spinner("Consulting watsonx Orchestrate..."):
                ans = call_agent(
                    user_q,
                    ss["pp_history"],
                    config=ORCH_CFG,
                    session_state=ss,
                )
            ss["pp_history"] += [
                {"role": "user", "content": user_q},
                {"role": "assistant", "content": ans},
            ]
            ss["pp_followups"] += [
                {"role": "user", "content": user_q},
                {"role": "assistant", "content": ans},
            ]
            st.rerun()


def _render_report() -> None:
    st.markdown(
        f"""
        <div class="sc-header">
          <h2>Candidate Evaluation Scorecard</h2>
          <p>{ss['c_name'] or 'Candidate'}  ·  {ss['c_role'] or '-'}  ·  {ss['c_style']} ({ss['c_difficulty']})  ·  {ss['c_exp']}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    proctoring_on = _is_proctoring_active()
    tab_warn_cnt = int(ss.get("iv_tab_warnings", 0) or 0)
    term_reason = str(ss.get("iv_terminated_reason", "") or "")
    if term_reason:
        st.error(f"⛔ **Interview Terminated:** {term_reason}")
    elif tab_warn_cnt > 0:
        st.warning(
            f"⚠️ **Tab-Switch Warning(s) Recorded ({tab_warn_cnt}/3):** "
            "Switching tabs during the interview affected your final integrity & overall score."
        )

    analytics = build_candidate_analytics(
        role=ss.get("c_role", ""),
        exp=ss.get("c_exp", ""),
        skills=ss.get("c_skills", ""),
        mode="Live Interview",
        content=ss["iv_scorecard"],
        qa_log=ss["iv_qa_log"],
        proctor_warnings=ss.get("iv_warnings", 0),
        video_metrics=ss.get("iv_video_metrics"),
        proctoring_active=proctoring_on,
        tab_warnings=tab_warn_cnt,
        termination_reason=term_reason,
    )
    score_text = f"{analytics.overall_score:.1f}/10 ({analytics.tier_label})"
    overall_cls = "warn" if analytics.overall_score < 5.5 else ("teal" if analytics.overall_score >= 8.0 else "")
    answered_cnt = sum(1 for item in ss["iv_qa_log"] if item.get("answer"))
    warnings_cnt = ss.get("iv_warnings", 0)

    k1, k2, k3 = st.columns(3, gap="medium")
    with k1:
        st.markdown(
            f'<div class="kpi-tile {overall_cls}"><div class="kpi-lbl">Overall Assessment</div><div class="kpi-val">{html.escape(score_text)}</div></div>',
            unsafe_allow_html=True,
        )
    with k2:
        st.markdown(
            f'<div class="kpi-tile teal"><div class="kpi-lbl">Questions Completed</div><div class="kpi-val">{answered_cnt} / {ss["c_q_count"]}</div></div>',
            unsafe_allow_html=True,
        )
    with k3:
        if term_reason:
            tile_cls = "warn"
            proctor_lbl = f"Terminated ({tab_warn_cnt} Tab Switches)"
        elif tab_warn_cnt > 0:
            tile_cls = "warn"
            proctor_lbl = f"{tab_warn_cnt} Tab Warning(s)" + (f" · {warnings_cnt} Gaze" if proctoring_on else "")
        elif not proctoring_on:
            tile_cls = "muted"
            proctor_lbl = "Not Proctored (Cam Off)"
        elif warnings_cnt > 0:
            tile_cls = "warn"
            proctor_lbl = f"{warnings_cnt} Alert(s)"
        else:
            tile_cls = "teal"
            proctor_lbl = "Clean (0 Alerts)"
        st.markdown(
            f'<div class="kpi-tile {tile_cls}"><div class="kpi-lbl">Proctoring Integrity</div><div class="kpi-val">{proctor_lbl}</div></div>',
            unsafe_allow_html=True,
        )

    _render_analytics_panel(
        "Live Interview",
        ss["iv_scorecard"],
        qa_log=ss["iv_qa_log"],
        analytics=analytics,
    )
    _render_exports("rpt_top", "Live Interview", ss["iv_scorecard"], qa_log=ss["iv_qa_log"])
    st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)

    b_retake, b_prep, b_reset, _ = st.columns([2, 2.4, 1.8, 1.8], gap="small")
    with b_retake:
        if st.button("Retake Interview", key="rpt_retake", type="primary", use_container_width=True):
            _reset_interview_state()
            _go(SCREEN_SETUP)
    with b_prep:
        if st.button("Build Prep Plan from Feedback", key="rpt_to_prep", use_container_width=True):
            ss["c_mode"] = "prep"
            ss["c_notes"] = (
                "Focus on areas flagged in recent mock interview:\n"
                + ss["iv_scorecard"][:600]
            )
            _go(SCREEN_SETUP)
    with b_reset:
        if st.button("Start Over", key="rpt_reset", use_container_width=True):
            _reset_session()

    st.divider()
    vm = ss.get("iv_video_metrics")
    if vm and vm.get("samples", 0) > 0:
        with st.container(border=True):
            st.markdown("**🎥 Video Presentation & Body Language Feedback**")
            vc1, vc2, vc3, vc4 = st.columns(4, gap="small")
            vc1.metric("Eye Contact", f"{vm.get('eye_contact', 0)}%")
            vc2.metric("Posture & Framing", f"{vm.get('posture', 0)}%")
            vc3.metric("Facial Composure", f"{vm.get('engagement', 0)}%")
            vc4.metric("Camera Presence", f"{vm.get('presence', 0)}%")

            counts = vm.get("counts") or {}
            flagged = [
                (k.replace("_", " ").title(), v)
                for k, v in counts.items()
                if isinstance(v, int) and v > 0
            ]
            if flagged:
                summary_txt = " · ".join(f"**{lbl}** ({cnt}x)" for lbl, cnt in flagged)
                st.warning(f"Detected Habits & Distractions: {summary_txt}")
            else:
                st.success("Great camera presence — steady eye contact and poised facial composure throughout!")

    if analytics.score_adjusted:
        notes_adj: list[str] = []
        if analytics.non_answer_count > 0:
            notes_adj.append(f"{analytics.non_answer_count} empty or non-substantive response(s)")
        if analytics.tab_penalty > 0:
            notes_adj.append(
                f"{analytics.tab_warnings} tab-switch violation(s) (-{analytics.tab_penalty:.1f} penalty)"
            )
        reason_detail = " and ".join(notes_adj) if notes_adj else "proctoring/transcript audit"
        st.warning(
            f"Evaluation Calibrated: Overall rating adjusted to **{analytics.overall_score:.1f}/10 "
            f"({analytics.tier_label})** based on {reason_detail}."
        )

    with st.container(border=True):
        st.markdown(ss["iv_scorecard"])

    combined_events = _combined_proctor_events()
    if combined_events:
        with st.expander(f"Proctoring Observation Timeline ({len(combined_events)})"):
            for ev in combined_events:
                st.write(f"- `{ev.get('time', '')}` — {ev.get('label', ev.get('reason', 'Alert'))}")

    with st.expander("Full Q&A Transcript", expanded=False):
        for idx, entry in enumerate(ss["iv_qa_log"], 1):
            if entry.get("question"):
                with st.chat_message("assistant", avatar="🤖"):
                    st.markdown(f"**Q{idx}:** {entry['question']}")
            if entry.get("answer"):
                with st.chat_message("user", avatar="👤"):
                    st.markdown(entry["answer"])
            if entry.get("feedback"):
                with st.chat_message("assistant", avatar="💡"):
                    st.markdown(f"**Feedback:** {entry['feedback']}")


# ── App Router ────────────────────────────────────────────────────────────────
if ss.pop("pending_clear_mic_draft", False):
    ss["mic_draft_box"] = ""

_pending = ss.pop("pending_action", None)
if _pending == "run_prep":
    _reset_interview_state()
    ss["pp_followups"] = []
    _prep_prompt = build_prep_plan_prompt(
        name=ss["c_name"],
        role=ss["c_role"],
        exp=ss["c_exp"],
        skills=ss["c_skills"],
        notes=ss["c_notes"],
        jd_context=ss["c_jd"],
        lang_code=lang,
    )
    with st.spinner("Generating your personalised roadmap via IBM watsonx Orchestrate..."):
        _plan = call_agent(_prep_prompt, [], config=ORCH_CFG, session_state=ss)
    ss["pp_result"] = _plan
    ss["pp_history"] = [
        {"role": "user", "content": _prep_prompt},
        {"role": "assistant", "content": _plan},
    ]
    _record_completed_session("Prep Plan", _plan)
    ss["screen"] = SCREEN_PREP
elif _pending == "start_iv_nocam":
    _begin_interview(cam_ok=False, rerun=False)
elif _pending == "end_iv_early":
    _finalize_interview_early()
elif _pending == "end_iv_tab_violation":
    _finalize_interview_early(
        termination_reason=ss.get("iv_terminated_reason")
        or "Interview ended automatically: switched tabs 4 times (exceeded the 3-warning limit)."
    )

mount_a11y_sync(
    dark=ss["a11y_dark"],
    hc=ss["a11y_hc"],
    font_px=FONT_SIZES.get(ss["a11y_font"], "15px"),
    lang=lang,
    rtl=lang in RTL_LANGUAGES,
    exit_fullscreen=(ss["screen"] != SCREEN_INTERVIEW),
)
_render_navbar()

_SCREEN_RENDERERS = {
    SCREEN_HOME: _render_home,
    SCREEN_SETUP: _render_setup,
    SCREEN_CAM_GATE: _render_cam_gate,
    SCREEN_INTERVIEW: _render_interview,
    SCREEN_PREP: _render_prep,
    SCREEN_REPORT: _render_report,
}

with st.container(key=f"screen_root_{ss['screen']}"):
    _SCREEN_RENDERERS.get(ss["screen"], _render_home)()

_render_nav_user_menu()
_render_accessibility_bar()
