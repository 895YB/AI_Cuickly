from app.directory.csv_import import MAX_BYTES, parse_people_csv


def test_parses_rows_with_bom_and_mixed_case_headers() -> None:
    data = (
        "\ufeffEmail,Full_Name,Department,Team\nAda@Example.com, Ada Lovelace ,Eng,Platform\n"
    ).encode()
    parsed = parse_people_csv(data)
    assert parsed.errors == []
    row = parsed.rows[0]
    assert (row.email, row.full_name, row.department, row.team, row.status) == (
        "Ada@example.com",
        "Ada Lovelace",
        "Eng",
        "Platform",
        "active",
    )


def test_reports_every_error_with_line_numbers() -> None:
    data = (
        "email,status,full_name\n"
        "good@example.com,active,A\n"
        "not-an-email,active,B\n"
        ",active,C\n"
        "GOOD@example.com,active,D\n"
        "x@example.com,retired,E\n"
        f"y@example.com,active,{'z' * 201}\n"
    ).encode()
    parsed = parse_people_csv(data)
    assert [r.email for r in parsed.rows] == ["good@example.com"]
    assert [(e.row, e.field) for e in parsed.errors] == [
        (3, "email"),
        (4, "email"),
        (5, "email"),
        (6, "status"),
        (7, "full_name"),
    ]
    assert "Duplicate of row 2" in parsed.errors[2].message


def test_header_and_encoding_problems() -> None:
    assert parse_people_csv(b"name\nAda\n").errors[0].field == "email"
    assert parse_people_csv(b"").errors[0].field == "file"
    assert (
        parse_people_csv("email\nä@x.com\n".encode("latin-1"))
        .errors[0]
        .message.startswith("File must be UTF-8")
    )
    assert parse_people_csv(b"x" * (MAX_BYTES + 1)).errors[0].field == "file"


def test_unknown_columns_and_blank_lines() -> None:
    parsed = parse_people_csv(b"email,salary\na@x.com,1\n\n,\n")
    assert len(parsed.rows) == 1 and parsed.errors == []
    assert parsed.unknown_columns == ["salary"]
