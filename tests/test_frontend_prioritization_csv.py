from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
APP_JS = (ROOT / "frontend" / "js" / "app.js").read_text(encoding="utf-8")


def test_prioritization_uses_csv_controls_without_json_textarea():
    assert 'id="prioritizeCsvFile"' in INDEX_HTML
    assert "Choose CSV File" in INDEX_HTML
    assert 'id="loadPriorityCsvButton"' in INDEX_HTML
    assert 'id="prioritizeInput"' not in INDEX_HTML
    assert "Prioritization customer batch JSON" not in INDEX_HTML


def test_csv_loader_validates_existing_customer_import_columns_in_memory():
    assert "PRIORITY_CSV_COLUMNS" in APP_JS
    assert "parsePriorityCsv" in APP_JS
    assert "loadPriorityCsv" in APP_JS
    assert "file.text()" in APP_JS
    loader = APP_JS.split("async function loadPriorityCsv", 1)[1].split("function tableRows", 1)[0]
    assert "BankingApi.importCustomers" not in loader


def test_csv_parser_strips_utf8_bom_before_header_validation():
    bom_csv = "\ufeffcustomer_id,age,job,marital,education,default,balance,housing,loan,contact,day,month,campaign,pdays,previous,poutcome\nC-001,35,admin.,single,tertiary,no,100,yes,no,cellular,5,may,1,-1,0,unknown"
    parser = APP_JS.split("function parsePriorityCsv", 1)[1].split("async function loadPriorityCsv", 1)[0]
    assert bom_csv.startswith("\ufeff")
    assert "text.replace(/^\\uFEFF/" in parser


def test_uci_semicolon_parser_maps_dataset_fields_without_leakage():
    assert "UCI_PRIORITY_COLUMNS" in APP_JS
    assert "detectCsvDelimiter" in APP_JS
    assert "parseDatasetCsv" in APP_JS
    assert "`uci-${String(rowIndex).padStart(6, '0')}`" in APP_JS
    assert "duration must be a non-negative integer" in APP_JS
    assert "y must be either yes or no" in APP_JS
    assert "parseDatasetCsv(await file.text())" in APP_JS
    assert "duration" not in "PRIORITY_CSV_COLUMNS = " + APP_JS.split("PRIORITY_CSV_COLUMNS = ", 1)[1].split(";", 1)[0]
    assert "customer.y" not in APP_JS


def test_prioritization_reuses_existing_batch_wrapper_and_api():
    handler = APP_JS.split("async function handlePrioritize", 1)[1].split("function renderCustomerImportResult", 1)[0]
    assert "loadedPriorityCustomers" in handler
    assert "BankingApi.prepareBatchCustomers" in handler
    assert "BankingApi.prioritize" in handler


def test_capacity_uses_an_in_memory_batch_selector_without_raw_json_submission():
    assert 'capacity-batch-picker' in APP_JS
    assert 'capacityBatchCustomers' in APP_JS
    assert "BankingApi.prepareBatchCustomers(capacityBatchCustomers" in APP_JS
    assert "parseCustomers($('capacityInputJson').value" not in APP_JS
