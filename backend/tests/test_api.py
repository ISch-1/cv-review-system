"""End-to-end tests of the API and the worker, with a scripted model (no network)."""

import hashlib
import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import docx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, update

from app.config import Settings
from app.context import AppContext
from app.db import Database
from app.docx_engine import read_paragraphs
from app.llm.client import LlmError, LlmResult
from app.main import create_app
from app.models import Job, TemplateStatus, TemplateVersion, User
from app.services import activate_template
from app.storage import LocalFileStore
from app.worker import run_once
from evals.template_factory import TEMPLATES

FIXTURES = Path(__file__).parent / "fixtures"
USERS = [
    {"email": "manager@example.com", "name": "Mia Manager", "role": "manager",
     "password": "manager-pass-123"},
    {"email": "reviewer@example.com", "name": "Carl Reviewer", "role": "reviewer",
     "password": "reviewer-pass-123"},
    {"email": "other@example.com", "name": "Olga Other", "role": "reviewer",
     "password": "other-pass-123"},
]


def make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    return doc.tobytes()


class ScriptedLlm:
    """Answers like the model would, based on what it is asked; can simulate failures."""

    def __init__(self):
        self.fail_next: LlmError | None = None
        self.calls: list[str] = []

    def complete_json(self, *, name, schema, instructions, content, max_output_tokens):
        self.calls.append(name)
        if self.fail_next:
            err, self.fail_next = self.fail_next, None
            raise err
        if name == "template_spec":
            data = json.loads((FIXTURES / "spec_compact.json").read_text(encoding="utf-8"))
        else:
            text = " ".join(p.get("text", "") for p in content)
            # A letter may say who wrote it and what for: "AUTHOR=...;EMAIL=...;ROLE=...;
            # COMPANY=...", as the model would read it from the letter itself.
            about = dict(kv.split("=", 1) for kv in re.findall(r"[A-Z]+=[^;]+", text))
            document = {"author_name": about.get("AUTHOR"), "author_email": about.get("EMAIL"),
                        "role_mentioned": about.get("ROLE"),
                        "company_mentioned": about.get("COMPANY")}
            if "COVER LETTER" in text:
                data = {"document_type": "cover_letter", "problem": "This is a letter.",
                        "document": document, "data": {}}
            else:
                name_line = text.split("NAME:")[1].split()[0:2] if "NAME:" in text else ["X"]
                data = {"document_type": "cv", "problem": None, "document": document, "data": {
                    "candidate_name": " ".join(name_line),
                    "email": f"{name_line[0].lower()}@example.com",
                    "education": [{"period": "2000–2004", "description": "B.Sc. Physics"}],
                    "career": [{"period": "2010–present", "company": "Alpha Corp",
                                "company_description": None,
                                "positions": [{"period": "2010–present", "title": "CEO",
                                               "description": "Runs the company."}]}],
                }}
        return LlmResult(data=data, input_tokens=1000, output_tokens=500, attempts=1)


@pytest.fixture
def env(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'app.db'}",
                        storage_dir=str(tmp_path / "files"),
                        session_secret=SecretStr("test-secret-0123456789abcdef0123456789"),
                        bootstrap_users=SecretStr(json.dumps(USERS)))
    llm = ScriptedLlm()
    ctx = AppContext(settings=settings, db=Database(settings.database_url),
                     store=LocalFileStore(settings.storage_dir), llm_factory=lambda: llm)
    with TestClient(create_app(ctx)) as client:
        put_standard_template_in_use(ctx)
        yield client, ctx, llm


def put_standard_template_in_use(ctx):
    data = TEMPLATES["standard"]()
    ctx.store.put("templates/standard.docx", data)
    with ctx.db.session() as s:
        manager = s.scalars(select(User).where(User.role == "manager")).one()
        tv = TemplateVersion(
            status=TemplateStatus.confirmed, number=1, filename="standard.docx",
            blob_key="templates/standard.docx", sha256=hashlib.sha256(data).hexdigest(),
            spec=json.loads((FIXTURES / "spec_standard.json").read_text(encoding="utf-8")),
            warnings=[], uploaded_by_id=manager.id, confirmed_by_id=manager.id,
            confirmed_at=datetime.now(UTC))
        s.add(tv)
        s.flush()
        activate_template(s, manager, tv.id)


def login(client, email):
    password = next(u["password"] for u in USERS if u["email"] == email)
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def drain(ctx, limit=50):
    for _ in range(limit):
        if not run_once(ctx):
            return


def create_position(client):
    r = client.post("/api/positions", json={"job_title": "Chief Operating Officer",
                                            "hiring_company": "Contoso Pharma"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def upload(client, position_id, files):
    return client.post(f"/api/positions/{position_id}/candidates",
                       files=[("files", f) for f in files])


# ---------------------------------------------------------------------------- tests

def test_authentication_is_required(env):
    client, _, _ = env
    assert client.get("/api/positions").status_code == 401
    r = client.post("/api/auth/login", json={"email": USERS[1]["email"], "password": "wrong"})
    assert r.status_code == 401
    assert login(client, USERS[1]["email"])["role"] == "reviewer"


def test_a_new_installation_asks_for_a_template_first(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'new.db'}",
                        storage_dir=str(tmp_path / "files"),
                        session_secret=SecretStr("test-secret-0123456789abcdef0123456789"),
                        bootstrap_users=SecretStr(json.dumps(USERS)))
    llm = ScriptedLlm()
    ctx = AppContext(settings=settings, db=Database(settings.database_url),
                     store=LocalFileStore(settings.storage_dir), llm_factory=lambda: llm)
    with TestClient(create_app(ctx)) as client:
        login(client, USERS[0]["email"])
        pid = create_position(client)
        cv = ("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")
        r = upload(client, pid, [cv])
        assert "No template is in use yet" in r.text
        tid = client.post("/api/templates", files={
            "file": ("ours.docx", TEMPLATES["compact"](), DOCX_TYPE)}).json()["id"]
        drain(ctx)
        first = client.post(f"/api/templates/{tid}/confirm?activate=true").json()
        assert first["number"] == 1 and first["is_active"]
        upload(client, pid, [cv])
        drain(ctx)
        report = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["report"]
        assert report["status"] == "ready"


def test_reviewer_flow_upload_status_download(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    r = upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf"),
                             ("b.pdf", make_pdf("NAME: Sam Sample"), "application/pdf"),
                             ("notes.txt", b"hello", "text/plain")])
    results = r.json()
    assert [x["error"] is None for x in results] == [True, True, False]

    detail = client.get(f"/api/positions/{pid}").json()
    assert [c["report"]["status"] for c in detail["candidate_list"]] == ["queued", "queued"]

    drain(ctx)
    detail = client.get(f"/api/positions/{pid}").json()
    assert [c["report"]["status"] for c in detail["candidate_list"]] == ["ready", "ready"]
    assert detail["candidate_list"][0]["name"] == "Jordan Example"

    report_id = detail["candidate_list"][0]["report"]["id"]
    r = client.get(f"/api/reports/{report_id}/download")
    assert r.status_code == 200
    assert "Jordan Example" in r.headers["content-disposition"]
    text = "\n".join(p.text for p in read_paragraphs(r.content))
    assert "Contoso Pharma" in text and "reviewer@example.com" in text

    r = client.get(f"/api/positions/{pid}/reports.zip")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_cover_letter_needs_attention(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("letter.pdf", make_pdf("COVER LETTER Dear team"), "application/pdf")])
    drain(ctx)
    report = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["report"]
    assert report["status"] == "needs_attention"
    assert "cover letter" in report["message"]


def test_rate_limit_is_retried_later(env):
    client, ctx, llm = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    llm.fail_next = LlmError("busy", retryable=True)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    report = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["report"]
    assert report["status"] == "queued" and "Waiting for the AI service" in report["message"]
    with ctx.db.session() as s:  # let the retry become due
        s.execute(update(Job).values(run_after=datetime(2000, 1, 1, tzinfo=UTC)))
    drain(ctx)
    report = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["report"]
    assert report["status"] == "ready"


def test_permissions(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    cid = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["id"]
    assert client.delete(f"/api/candidates/{cid}").status_code == 403
    assert client.delete(f"/api/positions/{pid}").status_code == 403
    assert client.get("/api/templates").status_code == 403
    assert client.post("/api/templates", files={"file": ("t.docx", b"x")}).status_code == 403

    login(client, USERS[2]["email"])  # another reviewer works on it, but deletes nothing
    assert [p["id"] for p in client.get("/api/positions").json()] == [pid]
    assert client.get(f"/api/positions/{pid}").status_code == 200
    assert client.delete(f"/api/candidates/{cid}").status_code == 403
    assert client.get("/api/positions/999").status_code == 404

    login(client, USERS[0]["email"])  # only the manager deletes
    assert client.get(f"/api/positions/{pid}").status_code == 200
    drain(ctx)
    files_before = list(Path(ctx.settings.storage_dir).rglob("*.*"))
    assert client.delete(f"/api/candidates/{cid}").status_code == 204
    files_after = list(Path(ctx.settings.storage_dir).rglob("*.*"))
    assert len(files_before) - len(files_after) == 2  # the CV and the report
    assert client.delete(f"/api/positions/{pid}").status_code == 204


def test_updated_cv_and_regeneration(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    cid = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["id"]
    r = client.post(f"/api/candidates/{cid}/cv",
                    files={"file": ("a-2026.pdf", make_pdf("NAME: Jordan Example"),
                                    "application/pdf")})
    assert r.status_code == 200
    drain(ctx)
    cand = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]
    assert cand["cv_version"] == 2 and cand["report"]["cv_version"] == 2
    assert cand["report"]["status"] == "ready"
    assert client.post(f"/api/candidates/{cid}/regenerate").status_code == 200
    assert client.post(f"/api/candidates/{cid}/regenerate").status_code == 409  # in progress


def test_template_lifecycle(env):
    client, ctx, _llm = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)

    login(client, USERS[0]["email"])
    data = TEMPLATES["compact"]()
    r = client.post("/api/templates", files={"file": ("compact.docx", data, "application/x")})
    assert r.status_code == 201
    tid = r.json()["id"]
    assert r.json()["status"] == "analyzing"
    drain(ctx)
    detail = client.get(f"/api/templates/{tid}").json()
    assert detail["status"] == "review"
    second = next(f for f in detail["fields"] if f["path"] == "second_phone")
    assert second["appears_in"] == ["Second phone:"]
    assert "List the jobs from oldest to newest" in detail["removed_text"][0]
    changes = detail["changes"]  # compared with version 1, the template in use
    assert changes["compared_with"] == 1
    assert "Second phone" in changes["added"] and "Work permit" in changes["added"]
    assert "Interests" in changes["removed"] and "Prepared by" in changes["removed"]

    preview = client.get(f"/api/templates/{tid}/preview")
    assert preview.status_code == 200
    assert "‹Company›" in "\n".join(p.text for p in read_paragraphs(preview.content))

    r = client.put(f"/api/templates/{tid}/policies",
                   json={"policies": {"languages": "remove_line", "phone": "remove_line"}})
    policies = {f["path"]: f["missing"] for f in r.json()["fields"]}
    assert policies["languages"] == policies["phone"] == "remove_line"
    assert policies["email"] == "keep_label"

    r = client.post(f"/api/templates/{tid}/confirm?activate=true")
    assert r.json()["number"] == 2 and r.json()["is_active"]
    versions = client.get("/api/templates").json()
    assert sum(v["is_active"] for v in versions) == 1

    # The reviewer's report was made with version 1: it is now flagged as outdated.
    login(client, USERS[1]["email"])
    pos = client.get(f"/api/positions/{pid}").json()
    assert pos["outdated"] == 1 and pos["candidate_list"][0]["outdated"]
    assert client.post(f"/api/positions/{pid}/regenerate").json() == {"queued": 1}
    drain(ctx)
    cand = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]
    assert cand["report"]["template_version_number"] == 2 and not cand["outdated"]

    # Version 1 can be put back in use.
    login(client, USERS[0]["email"])
    v1 = next(v for v in client.get("/api/templates").json() if v["number"] == 1)
    assert client.post(f"/api/templates/{v1['id']}/activate").json()["is_active"]
    assert client.get("/api/templates/active").json()["number"] == 1


def test_a_waiting_report_uses_the_template_in_use_when_it_is_generated(env):
    client, ctx, _ = env
    login(client, USERS[0]["email"])
    data = TEMPLATES["compact"]()
    tid = client.post("/api/templates",
                      files={"file": ("compact.docx", data, "application/x")}).json()["id"]
    drain(ctx)
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    client.post(f"/api/templates/{tid}/confirm?activate=true")  # while the report waits
    drain(ctx)
    cand = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]
    assert cand["report"]["template_version_number"] == 2 and not cand["outdated"]


def test_bad_template_upload_is_rejected(env):
    client, _, _ = env
    login(client, USERS[0]["email"])
    r = client.post("/api/templates", files={"file": ("t.docx", b"not a docx")})
    assert r.status_code == 400 and "readable Word document" in r.json()["detail"]
    r = client.post("/api/templates", files={"file": ("t.doc", b"x")})
    assert r.status_code == 400


def test_valid_docx_check_for_reports(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    rid = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["report"]["id"]
    docx.Document(io.BytesIO(client.get(f"/api/reports/{rid}/download").content))


def test_queue_shows_place_and_estimate_to_every_reviewer(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf"),
                         ("b.pdf", make_pdf("NAME: Sam Sample"), "application/pdf")])
    q = client.get("/api/queue").json()
    assert q["total"] == 2
    assert [(i["place"], i["state"]) for i in q["items"]] == [(1, "waiting"), (2, "waiting")]
    assert q["items"][1]["eta_seconds"] > q["items"][0]["eta_seconds"]
    cand = client.get(f"/api/positions/{pid}").json()["candidate_list"][1]
    assert cand["report"]["queue_ahead"] == 1 and cand["report"]["eta_seconds"] > 0

    login(client, USERS[2]["email"])  # another reviewer sees the same queue
    assert client.get("/api/queue").json()["items"] == q["items"]

    drain(ctx)
    login(client, USERS[1]["email"])
    assert client.get("/api/queue").json()["items"] == []


def test_candidate_page_lists_cv_versions_and_serves_the_cv_inline(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    cid = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["id"]
    client.post(f"/api/candidates/{cid}/cv",
                files={"file": ("a-2.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")})
    detail = client.get(f"/api/candidates/{cid}").json()
    assert [f["version"] for f in detail["cv_files"]] == [2, 1]
    assert len(detail["reports"]) == 2
    r = client.get(f"/api/cv-files/{detail['cv_files'][0]['id']}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")
    login(client, USERS[2]["email"])  # another reviewer opens it too
    assert client.get(f"/api/cv-files/{detail['cv_files'][0]['id']}").status_code == 200


def test_position_details_can_be_corrected_and_reports_prepared_again(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    other = client.post("/api/positions", json={"job_title": "CFO",
                                                "hiring_company": "  contoso   PHARMA "}).json()
    assert other["hiring_company"] == "Contoso Pharma"  # the spelling already in use
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    r = client.patch(f"/api/positions/{pid}", json={"job_title": "Chief Operating Officer (COO)",
                                                    "hiring_company": "Contoso Pharma",
                                                    "regenerate": True})
    assert r.status_code == 200 and r.json()["job_title"] == "Chief Operating Officer (COO)"
    assert r.json()["candidate_list"][0]["report"]["status"] == "queued"
    drain(ctx)
    assert client.get(f"/api/positions/{pid}").json()["ready"] == 1

    login(client, USERS[2]["email"])  # another reviewer can correct it too
    assert client.patch(f"/api/positions/{pid}", json={"job_title": "X",
                                                       "hiring_company": "Y"}).status_code == 200


def test_only_a_manager_deletes_a_document_that_gave_no_report(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("letter.pdf", make_pdf("COVER LETTER Dear team"), "application/pdf"),
                         ("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    letter, cv = client.get(f"/api/positions/{pid}").json()["candidate_list"]
    assert letter["report"]["message"] == "This is a cover letter, not a CV. No report was made."
    assert client.delete(f"/api/candidates/{cv['id']}").status_code == 403
    assert client.delete(f"/api/candidates/{letter['id']}").status_code == 403
    login(client, USERS[0]["email"])
    assert client.delete(f"/api/candidates/{letter['id']}").status_code == 204
    assert [c["id"] for c in client.get(f"/api/positions/{pid}").json()["candidate_list"]] == \
        [cv["id"]]


def test_waiting_report_can_be_taken_out_of_the_queue(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf"),
                         ("b.pdf", make_pdf("NAME: Robin Example"), "application/pdf")])
    first, second = client.get(f"/api/positions/{pid}").json()["candidate_list"]
    assert [i["removable"] for i in client.get("/api/queue").json()["items"]] == [False, False]
    # It would delete the candidate and the CV: only a manager can.
    assert client.post(f"/api/reports/{second['report']['id']}/cancel").status_code == 403
    assert len(client.get(f"/api/positions/{pid}").json()["candidate_list"]) == 2
    login(client, USERS[0]["email"])
    assert [i["removable"] for i in client.get("/api/queue").json()["items"]] == [True, True]
    assert client.post(f"/api/reports/{second['report']['id']}/cancel").status_code == 204
    assert len(client.get(f"/api/positions/{pid}").json()["candidate_list"]) == 1  # mis-upload
    drain(ctx)
    login(client, USERS[1]["email"])  # the reviewer can cancel a report made again
    assert client.post(f"/api/reports/{first['report']['id']}/cancel").status_code == 409
    report_id = client.post(f"/api/candidates/{first['id']}/regenerate").json()["report_id"]
    assert client.get("/api/queue").json()["items"][0]["removable"] is True
    assert client.post(f"/api/reports/{report_id}/cancel").status_code == 204
    candidate = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]
    assert candidate["report"]["status"] == "ready"  # the earlier report is kept


def test_downloads_are_remembered(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    report = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["report"]
    assert report["downloaded_at"] is None
    assert client.get(f"/api/positions/{pid}/reports.zip").status_code == 200
    report = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["report"]
    assert report["downloaded_at"] is not None


def test_a_letter_for_another_position_is_marked_and_gets_a_reply_draft(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    letter = make_pdf("COVER LETTER\nAUTHOR=Jana Vogt;\nEMAIL=jana@example.com;\n"
                      "ROLE=Head of Sales;\nCOMPANY=Ashgrove Bank;")
    upload(client, pid, [("lena.pdf", letter, "application/pdf")])
    drain(ctx)
    (c,) = client.get(f"/api/positions/{pid}").json()["candidate_list"]
    report = c["report"]
    assert c["name"] == "Jana Vogt"  # from the letter, not the file name
    assert report["other_position"] is True
    assert "another position (Head of Sales at Ashgrove Bank)" in report["message"]
    reply = report["reply"]
    assert reply["to"] == "jana@example.com"
    assert reply["subject"] == "Your application: Chief Operating Officer"
    assert reply["body"].startswith("Dear Jana,")
    assert "Head of Sales at Ashgrove Bank" in reply["body"]
    assert "Contoso" not in reply["body"]  # the client is not named unless the letter did
    assert "Carl Reviewer" in reply["body"]


def test_a_letter_for_this_position_asks_for_the_cv(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    letter = make_pdf("COVER LETTER\nAUTHOR=Sam Lee;\nROLE=COO;\nCOMPANY=Contoso Pharma Ltd;")
    upload(client, pid, [("letter.pdf", letter, "application/pdf")])
    drain(ctx)
    report = client.get(f"/api/positions/{pid}").json()["candidate_list"][0]["report"]
    assert report["other_position"] is False
    assert report["reply"]["to"] is None
    assert "Chief Operating Officer position with Contoso Pharma" in report["reply"]["body"]
    assert "we also need your CV" in report["reply"]["body"]


def test_the_same_file_is_not_added_twice(env):
    client, ctx, llm = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    cv = make_pdf("NAME: Ana Ruiz")
    first = upload(client, pid, [("ana.pdf", cv, "application/pdf")]).json()
    again = upload(client, pid, [("ana (1).pdf", cv, "application/pdf"),
                                 ("ana copy.pdf", cv, "application/pdf")]).json()
    assert first[0]["candidate_id"] and first[0]["duplicate_of"] is None
    assert [r["candidate_id"] for r in again] == [None, None]
    assert {r["duplicate_of"] for r in again} == {"Ana"}
    drain(ctx)
    assert llm.calls.count("cv_extraction") == 1
    assert len(client.get(f"/api/positions/{pid}").json()["candidate_list"]) == 1


def test_one_person_twice_is_one_suggestion_that_can_be_merged_or_dismissed(env):
    client, ctx, llm = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("ruiz-2023.pdf", make_pdf("NAME: Ana Ruiz 2023"), "application/pdf"),
                         ("ana-ruiz.pdf", make_pdf("NAME: Ana Ruiz"), "application/pdf"),
                         ("bo.pdf", make_pdf("NAME: Bo Chen"), "application/pdf"),
                         ("bo-2.pdf", make_pdf("NAME: Bo Chen again"), "application/pdf")])
    drain(ctx)
    detail = client.get(f"/api/positions/{pid}").json()
    by_file = {c["cv_filename"]: c for c in detail["candidate_list"]}
    groups = sorted(detail["duplicates"], key=lambda g: g["candidate_ids"])
    assert len(groups) == 2
    assert groups[0]["reasons"] == ["the same e-mail address", "the same name"]
    keep, other = groups[0]["candidate_ids"]

    merged = client.post(f"/api/candidates/{keep}/merge", json={"other_id": other})
    assert merged.status_code == 200, merged.text
    body = merged.json()
    assert [f["version"] for f in body["cv_files"]] == [2, 1]
    assert len(body["reports"]) == 2
    assert client.get(f"/api/candidates/{other}").status_code == 404

    bo = [by_file["bo.pdf"]["id"], by_file["bo-2.pdf"]["id"]]
    r = client.post(f"/api/positions/{pid}/duplicates/dismiss", json={"candidate_ids": bo})
    assert r.status_code == 204
    detail = client.get(f"/api/positions/{pid}").json()
    assert detail["duplicates"] == []
    assert not any(c["possible_duplicate"] for c in detail["candidate_list"])
    assert llm.calls.count("cv_extraction") == 4  # merging reads nothing again


def make_docx(*lines: str) -> bytes:
    d = docx.Document()
    for line in lines:
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def test_a_word_cv_gets_a_report_and_is_served_as_word(env):
    client, ctx, llm = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    results = upload(client, pid, [
        ("dora.docx", make_docx("NAME: Dora Docx", "Chief Executive, Alpha Corp"), DOCX_TYPE),
        ("old.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 500, "application/msword"),
        ("empty.docx", make_docx(), DOCX_TYPE),
    ]).json()
    assert results[0]["candidate_id"] and results[0]["error"] is None
    assert ".doc" in results[1]["error"] and "no text" in results[2]["error"]
    drain(ctx)
    assert llm.calls.count("cv_extraction") == 1
    cid = results[0]["candidate_id"]
    detail = client.get(f"/api/candidates/{cid}").json()
    assert detail["name"] == "Dora Docx" and detail["reports"][0]["status"] == "ready"
    assert detail["cv_files"][0]["kind"] == "docx"
    r = client.get(f"/api/cv-files/{detail['cv_files'][0]['id']}")
    assert r.status_code == 200 and r.headers["content-type"] == DOCX_TYPE
    # A PDF can follow a Word CV as the next version, and the other way round.
    client.post(f"/api/candidates/{cid}/cv",
                files={"file": ("dora.pdf", make_pdf("NAME: Dora Docx"), "application/pdf")})
    kinds = [f["kind"] for f in client.get(f"/api/candidates/{cid}").json()["cv_files"]]
    assert kinds == ["pdf", "docx"]


def test_search_finds_candidates_by_name_in_every_position(env):
    client, ctx, _ = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("a.docx", make_docx("NAME: Lucía Ruiz"), DOCX_TYPE),
                         ("b.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    hits = client.get("/api/search/candidates", params={"q": "lucia"}).json()
    assert [h["name"] for h in hits] == ["Lucía Ruiz"]
    assert hits[0]["position_title"] == "Chief Operating Officer"
    assert hits[0]["status"] == "ready"
    assert client.get("/api/search/candidates", params={"q": "ruiz LUC"}).json()[0]["id"] == \
        hits[0]["id"]  # every word, in any order
    assert client.get("/api/search/candidates", params={"q": "l"}).json() == []
    login(client, USERS[2]["email"])  # another reviewer finds them too
    assert len(client.get("/api/search/candidates", params={"q": "lucia"}).json()) == 1


def test_api_documentation_is_not_published_in_production(tmp_path):
    def app_for(environment):
        settings = Settings(database_url=f"sqlite:///{tmp_path / environment}.db",
                            storage_dir=str(tmp_path / "files"), environment=environment,
                            session_secret=SecretStr("test-secret-0123456789abcdef0123456789"),
                            bootstrap_users=SecretStr(json.dumps(USERS)))
        ctx = AppContext(settings=settings, db=Database(settings.database_url),
                         store=LocalFileStore(settings.storage_dir), llm_factory=ScriptedLlm)
        return TestClient(create_app(ctx))

    with app_for("development") as client:
        assert client.get("/api/openapi.json").status_code == 200
    with app_for("production") as client:
        assert client.get("/api/openapi.json").status_code == 404
        assert client.get("/api/docs").status_code == 404
        assert client.get("/api/health").status_code == 200


def test_manager_tries_a_template_with_a_real_cv_before_using_it(env):
    client, ctx, llm = env
    login(client, USERS[1]["email"])
    pid = create_position(client)
    upload(client, pid, [("j.pdf", make_pdf("NAME: Jordan Example"), "application/pdf")])
    drain(ctx)
    login(client, USERS[0]["email"])
    tid = client.post("/api/templates", files={"file": (
        "next.docx", TEMPLATES["compact"](), DOCX_TYPE)}
    ).json()["id"]
    drain(ctx)
    assert client.get(f"/api/templates/{tid}/trial").json() is None
    options = client.get(f"/api/templates/{tid}/trial-candidates").json()
    assert [o["name"] for o in options] == ["Jordan Example"]

    trial = client.post(f"/api/templates/{tid}/trial", json={"candidate_id": options[0]["id"]})
    assert trial.status_code == 201 and trial.json()["status"] == "queued"
    again = client.post(f"/api/templates/{tid}/trial", json={"candidate_id": options[0]["id"]})
    assert again.status_code == 409  # one at a time
    assert any(i["kind"] == "template_trial" for i in client.get("/api/queue").json()["items"])
    drain(ctx)
    done = client.get(f"/api/templates/{tid}/trial").json()
    assert done["status"] == "ready" and done["candidate_name"] == "Jordan Example"
    r = client.get(f"/api/template-trials/{done['id']}/download")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    # The trial is not a report: the candidate still has one, from the template in use.
    detail = client.get(f"/api/candidates/{options[0]['id']}").json()
    assert len(detail["reports"]) == 1
    # A new trial replaces the old one, file included.
    client.post(f"/api/templates/{tid}/trial", json={"candidate_id": options[0]["id"]})
    assert client.get(f"/api/template-trials/{done['id']}/download").status_code == 404
    login(client, USERS[1]["email"])  # reviewers cannot try templates
    assert client.get(f"/api/templates/{tid}/trial").status_code == 403
