from pathlib import Path

from backend.routes import CUSTOMER_IMPORT_COLUMNS, _parse_customer_csv


ROOT = Path(__file__).resolve().parents[1]


def valid_csv(*customer_ids: str) -> bytes:
    header = ",".join(CUSTOMER_IMPORT_COLUMNS)
    rows = [
        f"{customer_id},35,management,married,tertiary,no,1500,yes,no,cellular,15,may,1,-1,0,unknown"
        for customer_id in customer_ids
    ]
    return (header + "\n" + "\n".join(rows) + "\n").encode()


def test_customer_csv_parser_accepts_existing_customer_validation_fields():
    parsed, errors = _parse_customer_csv(valid_csv("csv-test-001"))

    assert not errors
    assert len(parsed) == 1
    assert parsed[0][1].customer_id == "csv-test-001"
    assert parsed[0][1].default == "no"


def test_customer_csv_parser_rejects_missing_and_unsupported_columns():
    header = ",".join((*CUSTOMER_IMPORT_COLUMNS[:-1], "duration", "y"))
    parsed, errors = _parse_customer_csv((header + "\n").encode())

    assert parsed == []
    messages = " ".join(error["message"] for error in errors)
    assert "Missing required columns" in messages
    assert "Unsupported columns" in messages
    assert "duration" in messages
    assert "y" in messages


def test_customer_csv_parser_reports_invalid_rows_and_duplicate_ids():
    content = valid_csv("csv-test-002", "csv-test-002").decode()
    content += "csv-test-003,not-an-age,management,married,tertiary,no,1500,yes,no,cellular,15,may,1,-1,0,unknown\n"

    parsed, errors = _parse_customer_csv(content.encode())

    assert len(parsed) == 1
    assert any(error["field"] == "customer_id" and "Duplicate" in error["message"] for error in errors)
    assert any(error["field"] == "age" for error in errors)


def test_frontend_exposes_csv_import_controls_and_api_wrapper():
    index_html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    api_js = (ROOT / "frontend/js/api.js").read_text(encoding="utf-8")
    app_js = (ROOT / "frontend/js/app.js").read_text(encoding="utf-8")

    assert 'id="customerCsvFile"' in index_html
    assert 'id="importCampaign"' in index_html
    assert 'id="customerImportButton"' in index_html
    assert 'importCustomers: (file, campaignId)' in api_js
    assert 'form.append("file", file)' in api_js
    assert 'handleCustomerImport' in app_js
    assert "'importCustomers'" in app_js
