import json
import logging
import sys

from app.core.logging import JsonFormatter, request_id_var


def _record(**extra: object) -> logging.LogRecord:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "step %s", ("done",), None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_record_is_formatted_as_one_json_object() -> None:
    line = JsonFormatter().format(_record(duration_ms=12.5, step="parsing"))

    payload = json.loads(line)
    assert payload["level"] == "INFO"
    assert payload["logger"] == "app.test"
    assert payload["message"] == "step done"
    assert payload["duration_ms"] == 12.5
    assert payload["step"] == "parsing"
    assert "timestamp" in payload
    assert "\n" not in line


def test_request_id_is_added_when_set() -> None:
    token = request_id_var.set("abc123")
    try:
        payload = json.loads(JsonFormatter().format(_record()))
    finally:
        request_id_var.reset(token)

    assert payload["request_id"] == "abc123"


def test_request_id_is_absent_outside_a_request() -> None:
    payload = json.loads(JsonFormatter().format(_record()))

    assert "request_id" not in payload


def test_exception_is_included() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.LogRecord(
            "app.test", logging.ERROR, __file__, 1, "failed", None, sys.exc_info()
        )

    payload = json.loads(JsonFormatter().format(record))

    assert "ValueError: boom" in payload["exception"]
