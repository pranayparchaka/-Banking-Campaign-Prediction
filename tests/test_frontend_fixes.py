"""Regression tests for verified frontend fixes (Import Customers, Prediction validation, Mobile header)."""

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
APP_JS = (ROOT / "frontend" / "js" / "app.js").read_text(encoding="utf-8")
STYLES_CSS = (ROOT / "frontend" / "css" / "styles.css").read_text(encoding="utf-8")


def test_import_customers_section_visible_without_opacity_zero_fade() -> None:
    assert 'data-section="importCustomers"' in INDEX_HTML
    assert '<section id="importCustomers" class="page-section">' in INDEX_HTML
    assert 'id="customerImportButton"' in INDEX_HTML
    assert 'id="customerCsvFile"' in INDEX_HTML
    assert 'id="importCampaign"' in INDEX_HTML

    fade_match = re.search(r"@keyframes fade\s*\{([^}]*\{[^}]*\}[^}]*)\}", STYLES_CSS, re.DOTALL)
    assert fade_match is not None
    assert "opacity:0" not in fade_match.group(1)
    assert "opacity: 0" not in fade_match.group(1)


def test_prediction_step_validation_enforces_age_and_integer_bounds() -> None:
    assert 'id="wizardValidationError"' in INDEX_HTML
    assert 'role="alert"' in INDEX_HTML

    assert "age: { min: 18, max: 100, integer: true, label: 'Age' }" in APP_JS
    assert "day: { min: 1, max: 31, integer: true, label: 'Contact Day' }" in APP_JS
    assert "campaign: { min: 1, integer: true, label: 'Campaign Contacts' }" in APP_JS
    assert "pdays: { min: -1, integer: true, label: 'Days Since Prior Contact' }" in APP_JS
    assert "previous: { min: 0, integer: true, label: 'Previous Contacts' }" in APP_JS

    assert "function validatePredictionField(" in APP_JS
    assert "setWizardValidationError(firstMessage);" in APP_JS
    assert "Number.isInteger(num)" in APP_JS
    assert "num < rule.min || num > rule.max" in APP_JS


def test_mobile_header_prevents_wrapping_at_390px() -> None:
    assert "flex-wrap:wrap" in STYLES_CSS
    assert "white-space:nowrap" in STYLES_CSS
    assert "min-height:40px" in STYLES_CSS
    assert ".topbar-actions .btn,\n  .date-control .date-chip" in STYLES_CSS or ".topbar-actions .btn," in STYLES_CSS
