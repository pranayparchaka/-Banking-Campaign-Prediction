from pathlib import Path

from backend.ml_service import BankingModelService
from backend.routes import _parse_customer_csv


UCI_HEADER = "age;job;marital;education;default;balance;housing;loan;contact;day;month;duration;campaign;pdays;previous;poutcome;y"
UCI_ROW = "35;management;married;tertiary;no;1500;yes;no;cellular;15;may;180;1;-1;0;unknown;yes"


def test_semicolon_uci_csv_generates_ids_and_excludes_duration_and_y():
    parsed, errors = _parse_customer_csv(f"{UCI_HEADER}\n{UCI_ROW}\n".encode())

    assert errors == []
    assert len(parsed) == 1
    row_number, customer = parsed[0]
    assert row_number == 2
    assert customer.customer_id == "uci-000001"
    assert "duration" not in customer.model_dump()
    assert "y" not in customer.model_dump()


def test_uci_csv_preserves_supplied_customer_id_and_rejects_invalid_target_fields():
    header = "customer_id;" + UCI_HEADER
    valid = "C-001;" + UCI_ROW
    parsed, errors = _parse_customer_csv(f"{header}\n{valid}\n".encode())
    assert errors == []
    assert parsed[0][1].customer_id == "C-001"

    invalid = UCI_ROW.replace(";180;", ";not-a-duration;").replace(";unknown;yes", ";unknown;maybe")
    parsed, errors = _parse_customer_csv(f"{UCI_HEADER}\n{invalid}".encode())
    assert parsed == []
    assert any(error["field"] == "duration" for error in errors)
    assert any(error["field"] == "y" for error in errors)


def test_full_uci_dataset_shape_parses_and_is_rankable_without_target_or_duration():
    contents = (UCI_HEADER + "\n" + "\n".join(
        UCI_ROW.replace("35;", f"{18 + index % 83};", 1)
        for index in range(45_211)
    ) + "\n").encode()
    parsed, errors = _parse_customer_csv(contents)

    assert errors == []
    assert len(parsed) == 45_211
    assert len({customer.customer_id for _, customer in parsed}) == 45_211
    assert all("duration" not in customer.model_dump() for _, customer in parsed[:5])
    assert all("y" not in customer.model_dump() for _, customer in parsed[:5])

    service = BankingModelService(Path(__file__).resolve().parents[1])
    ranked = service.prioritize([customer for _, customer in parsed])
    assert len(ranked) == 45_211
    assert ranked[0]["priority_rank"] == 1
    assert ranked[-1]["priority_rank"] == 45_211
    assert all(
        ranked[index]["calibrated_response_probability"] >= ranked[index + 1]["calibrated_response_probability"]
        for index in range(len(ranked) - 1)
    )
