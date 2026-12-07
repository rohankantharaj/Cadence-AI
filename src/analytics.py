"""Structured candidate performance and readiness analytics for UI & PDF reports."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CompetencyMetric:
    """Single scored dimension shown in radar/bar charts."""

    label: str
    score: float
    benchmark: float = 7.5
    note: str = ""


@dataclass(frozen=True)
class QuestionScore:
    """Per-question performance point for interview trajectory charts."""

    label: str
    score: float
    words: int
    has_feedback: bool


@dataclass(frozen=True)
class CandidateAnalytics:
    """Complete analytics bundle powering both Streamlit charts and PDF graphics."""

    overall_score: float
    tier_label: str
    tier_rgb: tuple[int, int, int]
    competencies: list[CompetencyMetric]
    question_scores: list[QuestionScore]
    study_allocation: list[tuple[str, float]]
    integrity_pct: float
    is_estimated: bool
    mode: str
    proctoring_active: bool = True
    score_adjusted: bool = False
    non_answer_count: int = 0
    tab_warnings: int = 0
    tab_penalty: float = 0.0
    termination_reason: str = ""


_NON_ANSWER_EXACT: frozenset[str] = frozenset(
    {
        "",
        "no",
        "nope",
        "nah",
        "none",
        "nothing",
        "nil",
        "na",
        "idk",
        "idontknow",
        "dontknow",
        "idonotknow",
        "donotknow",
        "ihavenoidea",
        "havenoidea",
        "noidea",
        "noclue",
        "ihavenoclue",
        "havenoclue",
        "notsure",
        "unsure",
        "skip",
        "pass",
        "next",
        "blank",
        "empty",
        "noanswer",
        "cantanswer",
        "cannotanswer",
        "dontremember",
        "idontremember",
        "cantremember",
        "icant",
        "idc",
        "whatever",
        "ok",
        "yes",
        "yeah",
        "yep",
        "test",
        "testing",
        "asdf",
        "qwerty",
        "gibberish",
    }
)

_NON_ANSWER_PHRASES: tuple[str, ...] = (
    "i don't know",
    "i dont know",
    "i do not know",
    "i have no idea",
    "no idea",
    "i have no clue",
    "no clue",
    "not sure",
    "cannot answer",
    "can't answer",
    "cant answer",
    "don't remember",
    "dont remember",
    "do not remember",
    "no comment",
    "skip this",
    "pass on this",
    "nothing to say",
)

_CANONICAL_DIM_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Technical Depth", ("technical", "depth", "domain", "stack", "coding")),
    ("Problem Solving", ("problem", "algorithm", "analytical", "debugging", "reasoning")),
    ("System & Design", ("system", "design", "architecture", "scalab")),
    ("Communication", ("communication", "delivery", "clarity", "articulation")),
    ("Role Readiness", ("readiness", "role", "behavioral", "leadership", "ownership")),
)


def is_non_answer(answer: str) -> bool:
    """Return True when a candidate response is empty, a refusal, or non-substantive."""
    stripped = (answer or "").strip()
    if not stripped:
        return True

    alpha_only = re.sub(r"[^a-zA-Z0-9]+", "", stripped).lower()
    if not alpha_only or alpha_only in _NON_ANSWER_EXACT:
        return True

    if len(set(alpha_only)) <= 2 and len(alpha_only) >= 3:
        return True

    words = stripped.split()
    if len(words) <= 8:
        low = stripped.lower()
        if any(phrase in low for phrase in _NON_ANSWER_PHRASES):
            return True

    return False


def audit_qa_log(qa_log: list[dict[str, str]] | None) -> dict[str, int]:
    """Summarize substantive vs non-substantive/empty answers in an interview log."""
    qa = qa_log or []
    empty = 0
    non_substantive = 0
    substantive = 0
    for entry in qa:
        ans = (entry.get("answer") or "").strip()
        if not ans:
            empty += 1
        elif is_non_answer(ans):
            non_substantive += 1
        else:
            substantive += 1
    return {
        "total": len(qa),
        "empty": empty,
        "non_substantive": non_substantive,
        "substantive": substantive,
        "failed": empty + non_substantive,
    }


def _clamp_score(val: float, lo: float = 0.0, hi: float = 10.0) -> float:
    return round(max(lo, min(hi, val)), 1)


def _shorten_label(label: str, max_len: int = 24) -> str:
    """Shorten a dimension label at a word boundary without chopping words mid-token."""
    clean = " ".join(label.split())
    if len(clean) <= max_len:
        return clean
    truncated = clean[:max_len].rsplit(" ", 1)[0].strip(" &-/,")
    return truncated if len(truncated) >= 6 else clean[:max_len].rstrip()


def _tier_for_score(score: float, mode: str) -> tuple[str, tuple[int, int, int]]:
    """Return tier label and RGB accent color for a 0-10 rating."""
    if mode == "Prep Plan":
        if score >= 8.0:
            return "Strong Baseline", (0, 125, 121)
        if score >= 6.5:
            return "Interview Track", (15, 98, 254)
        if score >= 5.0:
            return "Building Momentum", (178, 134, 0)
        return "Foundation Focus", (218, 30, 40)

    if score >= 8.5:
        return "Strong Hire", (0, 125, 121)
    if score >= 7.0:
        return "Hire / Ready", (15, 98, 254)
    if score >= 5.5:
        return "Developing", (178, 134, 0)
    if score >= 3.5:
        return "Needs Coaching", (218, 30, 40)
    return "No Hire", (218, 30, 40)


def _extract_section(content: str, heading_keyword: str) -> str:
    """Return body text under a Markdown ##/### heading matching heading_keyword."""
    if not content:
        return ""
    lines = content.splitlines()
    capturing = False
    captured: list[str] = []
    for line in lines:
        stripped = line.strip()
        heading_match = re.match(r"^#{2,3}\s+(.+)$", stripped)
        if heading_match:
            if capturing:
                break
            if heading_keyword.lower() in heading_match.group(1).lower():
                capturing = True
            continue
        if capturing:
            captured.append(line)
    return "\n".join(captured)


def _extract_overall_score(content: str) -> tuple[float | None, bool]:
    """Extract numeric /10 or percentage score from scorecard markdown."""
    if not content:
        return None, True

    overall_sec = _extract_section(content, "overall")
    search_target = overall_sec if overall_sec.strip() else content

    m10 = re.search(r"(\d+(?:\.\d+)?)\s*/\s*10\b", search_target)
    if m10:
        return _clamp_score(float(m10.group(1))), False

    m100 = re.search(r"(\d+(?:\.\d+)?)\s*/\s*100\b", search_target)
    if m100:
        return _clamp_score(float(m100.group(1)) / 10.0), False

    mpct = re.search(r"\boverall[^:\n]{0,30}:\s*(\d+(?:\.\d+)?)\s*%", content, re.I)
    if mpct:
        return _clamp_score(float(mpct.group(1)) / 10.0), False

    return None, True


def _normalize_dimension_label(raw_lbl: str) -> str:
    """Map verbose dimension labels to clean canonical names when possible."""
    low = raw_lbl.lower()
    for canonical, keywords in _CANONICAL_DIM_MAP:
        if any(kw in low for kw in keywords):
            return canonical
    return _shorten_label(raw_lbl, max_len=24)


def _extract_explicit_dimensions(content: str) -> dict[str, float]:
    """Parse explicit competency scores strictly from Competency Breakdown or canonical lines."""
    found: dict[str, float] = {}
    if not content:
        return found

    comp_section = _extract_section(content, "competency")
    target = comp_section if comp_section.strip() else content
    has_section = bool(comp_section.strip())

    skip_words = {
        "overall",
        "total",
        "question",
        "score",
        "rating",
        "dimension",
        "competency",
        "category",
        "metric",
        "average",
        "benchmark",
        "target",
    }

    for raw_line in target.splitlines():
        line = raw_line.strip()
        if not line or set(line) <= {"|", "-", ":", " "}:
            continue
        if re.match(r"^(?:#{1,4}\s*)?(?:q\d+|question\s+\d+)\b", line, re.I):
            continue

        # Markdown table row: | Dimension | 8.0/10 | ... |
        if "|" in line:
            cells = [re.sub(r"[*_`]", "", c).strip() for c in line.strip("|").split("|")]
            if len(cells) >= 2:
                raw_lbl = cells[0]
                score_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:/\s*10\b)?", cells[1])
                if raw_lbl and score_match and not re.match(r"^(?:q\d+|\d+)$", raw_lbl, re.I):
                    if raw_lbl.lower() not in skip_words and len(raw_lbl) <= 45:
                        val = _clamp_score(float(score_match.group(1)))
                        lbl = _normalize_dimension_label(raw_lbl)
                        if has_section or any(
                            lbl == canon for canon, _ in _CANONICAL_DIM_MAP
                        ):
                            found[lbl] = val
                        continue

        # Line-start pattern: "- Technical Depth: 8.0/10" or "Technical Depth - 8.0/10"
        m = re.match(
            r"^(?:[-*•]\s*)?([A-Za-z][A-Za-z &/\-]{2,42}?)(?:\s*:\s*|\s+-\s+)(\d+(?:\.\d+)?)\s*/\s*10\b",
            re.sub(r"[*_`]", "", line),
        )
        if m:
            raw_lbl = m.group(1).strip()
            if raw_lbl.lower() in skip_words or re.match(r"^q\d+$", raw_lbl, re.I):
                continue
            lbl = _normalize_dimension_label(raw_lbl)
            if has_section or any(lbl == canon for canon, _ in _CANONICAL_DIM_MAP):
                found[lbl] = _clamp_score(float(m.group(2)))

    return found


def _feedback_sentiment_delta(feedback: str) -> float:
    """Estimate modest score delta from qualitative interviewer feedback text."""
    if not feedback:
        return 0.0
    low = feedback.lower()
    pos_hits = sum(
        1
        for w in (
            "strong",
            "clear",
            "concise",
            "excellent",
            "accurate",
            "good",
            "well",
            "solid",
            "thorough",
            "structured",
        )
        if w in low
    )
    neg_hits = sum(
        1
        for w in (
            "missing",
            "vague",
            "brief",
            "lack",
            "unclear",
            "weak",
            "incomplete",
            "improve",
            "missed",
            "superficial",
        )
        if w in low
    )
    return max(-1.5, min(1.5, (pos_hits * 0.4) - (neg_hits * 0.45)))


def _compute_interview_analytics(
    role: str,
    exp: str,
    skills: str,
    content: str,
    qa_log: list[dict[str, str]] | None,
    proctor_warnings: int,
    video_metrics: dict[str, Any] | None = None,
    proctoring_active: bool = True,
    tab_warnings: int = 0,
    termination_reason: str = "",
) -> CandidateAnalytics:
    qa = qa_log or []
    audit = audit_qa_log(qa)
    substantive_answered = [
        q
        for q in qa
        if (q.get("answer") or "").strip() and not is_non_answer(q.get("answer") or "")
    ]
    avg_words = (
        sum(len(q["answer"].split()) for q in substantive_answered) / len(substantive_answered)
        if substantive_answered
        else 0.0
    )

    explicit_overall, is_est = _extract_overall_score(content)
    explicit_dims = _extract_explicit_dimensions(content)
    q_feedback_section = _extract_section(content, "question") or content

    # Per-question trajectory
    q_scores: list[QuestionScore] = []
    for idx, entry in enumerate(qa, 1):
        ans = (entry.get("answer") or "").strip()
        fb = (entry.get("feedback") or "").strip()
        words = len(ans.split()) if ans else 0

        q_explicit = re.search(
            rf"\b(?:Q|Question)\s*{idx}\b[^\n]{{0,50}}?(\d+(?:\.\d+)?)\s*/\s*10",
            f"{fb}\n{q_feedback_section}",
            re.I,
        )
        if not ans:
            q_val = 0.0
        elif is_non_answer(ans):
            q_val = min(_clamp_score(float(q_explicit.group(1))), 1.0) if q_explicit else 0.5
        elif q_explicit:
            q_val = _clamp_score(float(q_explicit.group(1)))
        else:
            word_adj = max(-1.2, min(1.1, (words - 25) / 30.0))
            fb_adj = _feedback_sentiment_delta(fb)
            base = explicit_overall if explicit_overall is not None else 4.8
            q_val = _clamp_score(base + word_adj * 0.6 + fb_adj * 0.7)

        q_scores.append(
            QuestionScore(
                label=f"Q{idx}",
                score=q_val,
                words=words,
                has_feedback=bool(fb),
            )
        )

    if explicit_overall is not None:
        overall = explicit_overall
    elif q_scores:
        overall = _clamp_score(sum(q.score for q in q_scores) / len(q_scores))
    else:
        overall = 0.0

    # Enforce strict consistency against non-answers and per-question scores
    score_adjusted = False
    if q_scores:
        q_mean = sum(q.score for q in q_scores) / len(q_scores)
        failed_ratio = audit["failed"] / len(q_scores)
        substantive_ratio = audit["substantive"] / len(q_scores)
        if audit["substantive"] == 0:
            capped = _clamp_score(min(overall, max(0.0, round(q_mean, 1)), 0.5))
            if capped < overall - 0.1:
                score_adjusted = True
            overall = capped
        elif failed_ratio >= 0.5:
            ratio_cap = _clamp_score(substantive_ratio * 10.0 + 0.5)
            capped = _clamp_score(min(overall, max(0.5, round(q_mean, 1)), ratio_cap))
            if capped < overall - 0.1:
                score_adjusted = True
            overall = capped
        elif explicit_overall is not None and explicit_overall > q_mean + 1.5:
            capped = _clamp_score(min(overall, round(q_mean + 0.8, 1)))
            if capped < overall - 0.1:
                score_adjusted = True
            overall = capped

    tab_penalty = 0.0
    if termination_reason:
        raw_penalty = max(2.5, round(max(tab_warnings, 4) * 0.65, 1))
        penalized = _clamp_score(min(max(0.0, overall - raw_penalty), 3.5))
        tab_penalty = round(max(0.0, overall - penalized), 1)
        overall = penalized
        score_adjusted = True
    elif tab_warnings > 0:
        raw_penalty = round(min(2.0, tab_warnings * 0.5), 1)
        penalized = _clamp_score(overall - raw_penalty)
        tab_penalty = round(max(0.0, overall - penalized), 1)
        overall = penalized
        score_adjusted = True

    if termination_reason:
        integrity_pct = 0.0
    elif proctoring_active:
        integrity_pct = max(
            0.0, round(100.0 - (proctor_warnings * 6.5) - (tab_warnings * 15.0), 1)
        )
    else:
        integrity_pct = 0.0

    # 5 Core Competency Dimensions
    if len(explicit_dims) >= 3:
        competencies = [
            CompetencyMetric(
                label=_shorten_label(k, 24),
                score=_clamp_score(min(v, overall + 1.0)) if score_adjusted else v,
                benchmark=7.5,
            )
            for k, v in list(explicit_dims.items())[:5]
        ]
    else:
        skill_cnt = len([s for s in (skills or "").split(",") if s.strip()])
        has_sub = audit["substantive"] > 0
        tech_adj = (0.3 if skill_cnt >= 5 else (-0.3 if skill_cnt <= 2 else 0.0)) if has_sub else 0.0
        comm_adj = (
            (0.4 if avg_words >= 30 else (-0.5 if 0 < avg_words < 12 else 0.0))
            if has_sub
            else -0.3
        )
        q_avg = sum(q.score for q in q_scores) / len(q_scores) if q_scores else overall

        if proctoring_active and video_metrics and video_metrics.get("samples", 0) > 0:
            v_eye = float(video_metrics.get("eye_contact", 85))
            v_pos = float(video_metrics.get("posture", 85))
            v_eng = float(video_metrics.get("engagement", 80))
            v_pres = float(video_metrics.get("presence", 95))
            fifth_lbl = "Video & Presence"
            fifth_score = _clamp_score(
                (v_eye * 0.35 + v_pos * 0.25 + v_eng * 0.2 + v_pres * 0.2) / 10.0
            )
        elif proctoring_active:
            focus_adj = 0.3 if proctor_warnings == 0 else -min(1.2, proctor_warnings * 0.35)
            fifth_lbl = "Video & Presence"
            fifth_score = _clamp_score(
                min(10.0, (integrity_pct / 10.0) * 0.4 + overall * 0.6 + focus_adj)
            )
        else:
            fifth_lbl = "Role Readiness"
            fifth_score = _clamp_score(overall)

        defaults = [
            ("Technical Depth", _clamp_score(overall + tech_adj)),
            ("Problem Solving", _clamp_score((overall * 0.65) + (q_avg * 0.35))),
            (
                "System & Design",
                _clamp_score(
                    overall
                    - 0.2
                    + (0.4 if has_sub and ("Senior" in exp or "Staff" in exp) else 0.0)
                ),
            ),
            ("Communication", _clamp_score(overall + comm_adj)),
            (fifth_lbl, fifth_score),
        ]
        # Merge any 1-2 explicit dims if present
        competencies = []
        for lbl, fallback_sc in defaults:
            matched = next(
                (v for k, v in explicit_dims.items() if lbl.split()[0].lower() in k.lower()),
                fallback_sc,
            )
            if score_adjusted:
                matched = _clamp_score(min(matched, overall + 1.0))
            competencies.append(CompetencyMetric(label=lbl, score=matched, benchmark=7.5))

    tier_lbl, tier_rgb = _tier_for_score(overall, "Live Interview")
    return CandidateAnalytics(
        overall_score=overall,
        tier_label=tier_lbl,
        tier_rgb=tier_rgb,
        competencies=competencies,
        question_scores=q_scores,
        study_allocation=[],
        integrity_pct=integrity_pct,
        is_estimated=is_est,
        mode="Live Interview",
        proctoring_active=proctoring_active,
        score_adjusted=score_adjusted,
        non_answer_count=audit["failed"],
        tab_warnings=tab_warnings,
        tab_penalty=tab_penalty,
        termination_reason=termination_reason,
    )


def _compute_prep_analytics(
    role: str,
    exp: str,
    skills: str,
    content: str,
) -> CandidateAnalytics:
    """Build baseline readiness ratings and 14-day study effort allocation for Prep Plans."""
    skill_tokens = [s.strip().lower() for s in (skills or "").split(",") if s.strip()]
    skills_joined = " ".join(skill_tokens) + " " + (role or "").lower()

    exp_base = 5.6
    if "Fresh" in exp:
        exp_base = 5.0
    elif "Junior" in exp:
        exp_base = 5.8
    elif "Mid" in exp:
        exp_base = 6.9
    elif "Senior" in exp:
        exp_base = 7.8
    elif "Staff" in exp or "Principal" in exp:
        exp_base = 8.4

    breadth_bonus = min(1.2, len(skill_tokens) * 0.12)

    domain_keywords: list[tuple[str, tuple[str, ...]]] = [
        ("Algorithms & CS", ("dsa", "algorithm", "data structure", "python", "java", "c++", "typescript", "sql")),
        ("System Design", ("system design", "distributed", "microservices", "kafka", "redis", "api", "rest", "grpc", "scalab")),
        ("Cloud & DevOps", ("aws", "gcp", "azure", "ibm cloud", "docker", "kubernetes", "ci/cd", "terraform", "linux")),
        ("Stack Execution", ("react", "node", "fastapi", "django", "spring", "pytorch", "llm", "rag", "mlops", "testing")),
        ("Behavioral STAR", ("product", "strategy", "leadership", "agile", "stakeholder", "mentor", "team")),
    ]

    competencies: list[CompetencyMetric] = []
    for label, kws in domain_keywords:
        hits = sum(1 for kw in kws if kw in skills_joined)
        dim_score = _clamp_score(exp_base - 0.6 + min(2.2, hits * 0.65) + breadth_bonus * 0.4)
        competencies.append(CompetencyMetric(label=label, score=dim_score, benchmark=7.8))

    overall = _clamp_score(sum(c.score for c in competencies) / len(competencies))

    # Study effort % inverse-weighted toward lowest readiness gaps so prep time targets weaknesses
    gaps = [max(1.2, 10.0 - c.score) for c in competencies]
    total_gap = sum(gaps) or 1.0
    study_allocation = [
        (c.label, round((gap / total_gap) * 100.0, 1))
        for c, gap in zip(competencies, gaps)
    ]

    tier_lbl, tier_rgb = _tier_for_score(overall, "Prep Plan")
    return CandidateAnalytics(
        overall_score=overall,
        tier_label=tier_lbl,
        tier_rgb=tier_rgb,
        competencies=competencies,
        question_scores=[],
        study_allocation=study_allocation,
        integrity_pct=0.0,
        is_estimated=True,
        mode="Prep Plan",
        proctoring_active=False,
    )


def build_candidate_analytics(
    role: str,
    exp: str,
    skills: str,
    mode: str,
    content: str,
    qa_log: list[dict[str, str]] | None = None,
    proctor_warnings: int = 0,
    video_metrics: dict[str, Any] | None = None,
    proctoring_active: bool = True,
    tab_warnings: int = 0,
    termination_reason: str = "",
) -> CandidateAnalytics:
    """Compute structured ratings and chart metrics for Prep Plan or Live Interview."""
    if mode == "Prep Plan":
        return _compute_prep_analytics(role=role, exp=exp, skills=skills, content=content)
    return _compute_interview_analytics(
        role=role,
        exp=exp,
        skills=skills,
        content=content,
        qa_log=qa_log,
        proctor_warnings=proctor_warnings,
        video_metrics=video_metrics,
        proctoring_active=proctoring_active,
        tab_warnings=tab_warnings,
        termination_reason=termination_reason,
    )
