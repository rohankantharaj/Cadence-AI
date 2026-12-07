"""IBM Carbon & CADENCE AI Design System CSS loader."""

from __future__ import annotations

from pathlib import Path

STYLE_CSS_PATH = Path(__file__).resolve().parent.parent / "style.css"


def load_carbon_css(style_path: Path = STYLE_CSS_PATH) -> str:
    """Load the Carbon stylesheet from disk and wrap it in a `<style>` tag."""
    css_body = style_path.read_text(encoding="utf-8").strip()
    return f"<style>\n{css_body}\n</style>"


CARBON_CSS: str = load_carbon_css()
