import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import openai
import pymupdf
import pytest
from pydantic import SecretStr

from app.ai.cv_file import load_cv
from app.ai.extract import (
    NotACv,
    extract_cv,
    extraction_schema,
    grounding_warnings,
    report_data,
)
from app.ai.interpret import SPEC_SCHEMA, InterpretationFailed, interpret_template
from app.ai.pdf import CvDocument, UnreadableCv, check_pdf
from app.config import Settings
from app.llm.client import LlmError, LlmResult, ResponsesLlm
from app.llm.ratelimit import TokenBudget

FIXTURES = Path(__file__).parent / "fixtures"
EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "cvs"


class FakeLlm:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def complete_json(self, **kwargs):
        self.calls.append(kwargs)
        return LlmResult(data=self.answers.pop(0), input_tokens=100, output_tokens=50, attempts=1)


def raw_spec(name):
    return json.loads((FIXTURES / f"spec_{name}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ interpretation

def test_interpretation_accepts_a_valid_answer(template_bytes):
    llm = FakeLlm(raw_spec("standard"))
    result = interpret_template(template_bytes("standard"), llm, max_output_tokens=8000)
    assert [f.key for f in result.spec.fields][:2] == ["candidate_name", "position_title"]
    assert len(llm.calls) == 1
    assert "document:13" in llm.calls[0]["content"][0]["text"]


def test_interpretation_repairs_once_with_the_problems(template_bytes):
    broken = raw_spec("standard")
    broken["fills"][0]["slots"][0]["match"] = "[Candidate  name]"
    llm = FakeLlm(broken, raw_spec("standard"))
    interpret_template(template_bytes("standard"), llm, max_output_tokens=8000)
    assert len(llm.calls) == 2
    feedback = llm.calls[1]["content"][-1]["text"]
    assert "'[Candidate  name]' not found" in feedback


def test_interpretation_gives_up_after_repairs(template_bytes):
    broken = raw_spec("standard")
    broken["repeats"][0]["field"] = "nope"
    with pytest.raises(InterpretationFailed):
        interpret_template(template_bytes("standard"), FakeLlm(broken, broken),
                           max_output_tokens=8000)


def test_a_layout_that_loses_its_columns_is_improved_once_but_never_rejected(template_bytes):
    merged = raw_spec("standard")  # the years and the description in one field
    line = merged["repeats"][0]["variants"][0]["elements"][0]
    line["slots"] = [{"field": "description", "mode": "replace", "match": "[Years]"}]
    education = next(f for f in merged["fields"] if f["key"] == "education")
    education["fields"] = [f for f in education["fields"] if f["key"] == "description"]
    llm = FakeLlm(merged, raw_spec("standard"))
    better = interpret_template(template_bytes("standard"), llm, max_output_tokens=8000)
    assert "after the tab" in llm.calls[1]["content"][-1]["text"]
    assert [f.key for f in next(f for f in better.spec.fields if f.key == "education").fields] == \
        ["period", "description"]

    broken = raw_spec("standard")
    broken["repeats"][0]["field"] = "nope"
    kept = interpret_template(template_bytes("standard"), FakeLlm(merged, broken),
                              max_output_tokens=8000)
    assert [f.key for f in next(f for f in kept.spec.fields if f.key == "education").fields] == \
        ["description"]


def test_spec_schema_is_strict():
    def walk(node):
        if isinstance(node, dict):
            if "properties" in node:
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(SPEC_SCHEMA)
    assert "$defs" in SPEC_SCHEMA


# ---------------------------------------------------------------------- extraction

def test_extraction_schema_follows_the_template(spec_for):
    schema = extraction_schema(spec_for("standard"))
    data = schema["properties"]["data"]
    assert "phone" in data["properties"]
    assert "position_title" not in data["properties"]  # comes from the position, not the CV
    career = data["properties"]["career"]["items"]["properties"]
    assert career["positions"]["items"]["required"] == ["period", "title", "description"]


def test_a_new_template_field_is_extracted_without_code_changes(spec_for):
    spec = spec_for("standard")
    spec.fields.append(spec.fields[4].model_copy(update={"key": "nationality",
                                                         "label": "Nationality"}))
    assert "nationality" in extraction_schema(spec)["properties"]["data"]["properties"]


CV = CvDocument(text="Jordan Example\njordan@example.com\n+44 7700 900 000", page_images=["x"],
                page_count=1)


def test_cover_letter_is_rejected(spec_for):
    llm = FakeLlm({"document_type": "cover_letter", "problem": "A letter.", "data": {}})
    with pytest.raises(NotACv, match="cover letter"):
        extract_cv(CV, spec_for("standard"), llm, mode="both", max_output_tokens=5000)


def test_extraction_cleans_lists_and_sends_images_and_text(spec_for):
    edu = {"period": "1998–2003", "description": "M.Sc."}
    answer = {"document_type": "cv", "problem": None,
              "data": {"candidate_name": " Jordan Example ", "education": [edu, edu, {}]}}
    llm = FakeLlm(answer)
    result = extract_cv(CV, spec_for("standard"), llm, mode="both", max_output_tokens=5000)
    assert result.data["candidate_name"] == "Jordan Example"
    assert result.data["education"] == [edu]
    assert result.data["phone"] is None
    kinds = [p["type"] for p in llm.calls[0]["content"]]
    assert kinds == ["input_image", "input_text"]


def test_grounding_flags_invented_contact_details(spec_for):
    fields = [f for f in spec_for("standard").fields if f.key in ("email", "phone")]
    ok = grounding_warnings({"email": "jordan@example.com", "phone": "+44 7700 900 000"},
                            fields, CV.text)
    bad = grounding_warnings({"email": "someone@else.com", "phone": "+1 555 0100 999"},
                             fields, CV.text)
    assert ok == [] and len(bad) == 2


def test_report_data_adds_position_and_report_values(spec_for):
    data = report_data(spec_for("standard"), {"candidate_name": "J"},
                       position_title="COO", hiring_company="Contoso",
                       prepared_by="a@example.com", today=date(2026, 12, 11))
    assert data["report_date"] == "11 December 2026"
    assert data["hiring_company"] == "Contoso" and data["prepared_by"] == "a@example.com"


# ----------------------------------------------------------------------------- pdf

def test_pdf_checks_reject_bad_files():
    with pytest.raises(UnreadableCv, match="not a PDF"):
        check_pdf(b"hello")
    with pytest.raises(UnreadableCv, match="damaged"):
        check_pdf(b"%PDF-1.7 garbage")


def test_every_page_of_a_cv_reaches_the_model():
    doc = pymupdf.open()
    for i in range(7):
        doc.new_page().insert_text((72, 72), f"Page {i + 1} of Jordan Example")
    cv = load_cv(doc.tobytes())
    assert cv.page_count == len(cv.page_images) == 7
    assert "Page 7 of Jordan Example" in cv.text


@pytest.mark.parametrize("name", ["01-marta-kowalczyk.pdf", "07-aisha-bello-cv.pdf",
                                  "11-scan-chen-wei.pdf", "19-kwame-mensah-europass.docx"])
def test_example_cvs_load(name):
    cv = load_cv((EXAMPLES / name).read_bytes())
    assert cv.page_images if name.startswith("11") else cv.text.strip()


# ---------------------------------------------------------------- budget and client

def test_budget_waits_for_the_window_and_counts_real_usage():
    now = [0.0]
    slept = []

    def sleep(s):
        slept.append(s)
        now[0] += s

    budget = TokenBudget(10_000, clock=lambda: now[0], sleep=sleep)
    big = budget.acquire(20_000)  # larger than the quota: capped, sent when the window is clear
    assert big[1] == 10_000 and slept == []
    budget.settle(big, 12_000)  # it really used more than the quota
    budget.acquire(3_000)
    assert sum(slept) == pytest.approx(60.0)  # waited for the window to clear


def _rate_limited(retry_after="2"):
    request = httpx.Request("POST", "https://example.invalid/openai/v1/responses")
    response = httpx.Response(429, headers={"retry-after": retry_after}, request=request)
    return openai.RateLimitError("rate limited", response=response, body=None)


def _settings():
    return Settings(llm_api_key=SecretStr("test"), llm_model="d",
                    llm_max_attempts=3)


def test_client_retries_after_429_and_honours_retry_after():
    now = [0.0]

    def sleep(s):
        now[0] += s

    budget = TokenBudget(10_000, clock=lambda: now[0], sleep=sleep)
    llm = ResponsesLlm(_settings(), budget, sleep=sleep)
    ok = SimpleNamespace(status="completed", output=[], output_text='{"a": 1}',
                         usage=SimpleNamespace(input_tokens=10, output_tokens=5))
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise _rate_limited("2")
        return ok

    llm.client = SimpleNamespace(responses=SimpleNamespace(create=create))
    result = llm.complete_json(name="x", schema={"type": "object"}, instructions="i",
                               content=[{"type": "input_text", "text": "t"}],
                               max_output_tokens=1000)
    assert result.data == {"a": 1} and result.attempts == 2
    assert now[0] >= 2.0
    assert calls[0]["store"] is False
    assert calls[0]["text"]["format"]["strict"] is True


def test_client_gives_up_with_a_retryable_error():
    llm = ResponsesLlm(_settings(), TokenBudget(10_000, sleep=lambda s: None),
                            sleep=lambda s: None)

    def create(**kwargs):
        raise _rate_limited("0")

    llm.client = SimpleNamespace(responses=SimpleNamespace(create=create))
    with pytest.raises(LlmError) as info:
        llm.complete_json(name="x", schema={}, instructions="i",
                          content=[{"type": "input_text", "text": "t"}], max_output_tokens=1000)
    assert info.value.retryable is True


def test_cut_off_extraction_is_retried_with_the_full_limit(spec_for):
    from app.llm.client import LlmTruncated

    class Truncating(FakeLlm):
        def complete_json(self, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                raise LlmTruncated()
            return LlmResult(data=self.answers.pop(0), input_tokens=1, output_tokens=1, attempts=1)

    llm = Truncating({"document_type": "cv", "problem": None, "data": {"candidate_name": "J"}})
    extract_cv(CV, spec_for("standard"), llm, mode="both", max_output_tokens=6000)
    assert [c["max_output_tokens"] for c in llm.calls][1] == 6000
    assert llm.calls[0]["max_output_tokens"] < 6000
