"""The engine on templates with very different structures."""

import io
from datetime import date

import docx

from app.ai.extract import format_date, normalise
from app.api.views import _labels
from app.docx_engine import (
    LoadedDocx,
    TemplateSpec,
    read_paragraphs,
    render,
    unbound_placeholder_warnings,
    validate_spec,
    weak_points,
)
from app.docx_engine import ooxml as ox
from app.docx_engine.spec import FieldSpec, normalise_spec
from evals.template_factory import bullets_template, table_template


def f(key, label, kind="text", source="cv", missing="keep_label", fields=(), **kw):
    return {"key": key, "label": label, "description": label, "kind": kind, "source": source,
            "missing": missing, "fields": list(fields), **kw}


def slot(field, match=None, mode="replace"):
    return {"field": field, "mode": mode, "match": match}


TABLE_SPEC = {
    "fields": [
        f("candidate_name", "Full name"),
        f("role", "Role", source="position_title"),
        f("client", "Client", source="hiring_company"),
        f("telephone", "Telephone", missing="remove_line"),
        f("email", "E-mail"),
        f("nationality", "Nationality", missing="remove_line"),
        f("date_of_birth", "Date of birth"),
        f("education", "Education", "list", fields=[f("years", "Years"), f("degree", "Degree"),
                                                    f("institution", "Institution")]),
        f("languages", "Languages", "list", fields=[f("language", "Language"), f("level", "Level")]),
        f("career", "Career", "list", missing="remove_line",
          fields=[f("period", "Period"), f("employer", "Employer"), f("role_title", "Role")]),
    ],
    "fills": [
        {"id": "document:1", "slots": [slot("candidate_name", "[Full name]")]},
        {"id": "document:2", "slots": [slot("role", "[Role]"), slot("client", "[Client]")]},
        {"id": "header1:0", "slots": [slot("client", "[Client]")]},
        {"id": "document:5", "slots": [slot("candidate_name", mode="append")], "primary_field": "candidate_name"},
        {"id": "document:7", "slots": [slot("telephone", mode="append")], "primary_field": "telephone"},
        {"id": "document:9", "slots": [slot("email", mode="append")], "primary_field": "email"},
        {"id": "document:11", "slots": [slot("nationality", mode="append")], "primary_field": "nationality"},
        {"id": "document:13", "slots": [slot("date_of_birth", mode="append")], "primary_field": "date_of_birth"},
    ],
    "repeats": [
        {"field": "education", "unit": "table_row", "region": ["document:18", "document:19", "document:20"],
         "variants": [{"elements": [
             {"id": "document:18", "slots": [slot("years", "YYYY–YYYY")]},
             {"id": "document:19", "slots": [slot("degree", "Degree")]},
             {"id": "document:20", "slots": [slot("institution", "University")]}]}]},
        {"field": "languages", "region": ["document:22", "document:23"], "heading": ["document:21"],
         "variants": [{"elements": [
             {"id": "document:22", "slots": [slot("language", "Language"), slot("level", "level")]}]}]},
        {"field": "career", "unit": "table_row", "heading": ["document:24"],
         "region": [f"document:{i}" for i in range(28, 34)],
         "variants": [{"elements": [
             {"id": "document:28", "slots": [slot("period", "YYYY–YYYY")]},
             {"id": "document:29", "slots": [slot("employer", "Company name")]},
             {"id": "document:30", "slots": [slot("role_title", "Job title")]}]}]},
    ],
}

DATA = {
    "candidate_name": "Jordan Example", "role": "Chief Operating Officer", "client": "Contoso",
    "telephone": None, "email": "jordan@example.com", "nationality": "Irish", "date_of_birth": None,
    "education": [{"years": "2004–2008", "degree": "MBA", "institution": "Eastmoor College"},
                  {"years": "1998–2002", "degree": "BSc Physics", "institution": "Northbrook University"}],
    "languages": [{"language": "English", "level": "native"}, {"language": "German", "level": "fluent"},
                  {"language": "French", "level": "basic"}],
    "career": [{"period": "2019–present", "employer": "Alpha", "role_title": "COO"},
               {"period": "2012–2019", "employer": "Beta", "role_title": "Head of Operations"},
               {"period": "2008–2012", "employer": "Gamma", "role_title": "Planner"}],
}


def table_rows(data: bytes) -> list[list[str]]:
    doc = docx.Document(io.BytesIO(data))
    return [[[c.text for c in r.cells] for r in t.rows] for t in doc.tables]


def test_table_spec_is_valid():
    spec = TemplateSpec.model_validate(TABLE_SPEC)
    assert validate_spec(spec, read_paragraphs(table_template())) == []


def test_lists_as_table_rows_and_label_rows():
    out = render(table_template(), TemplateSpec.model_validate(TABLE_SPEC), DATA)
    personal, education, career = table_rows(out)
    # label/value table: the Telephone row is removed (remove_line), Date of birth kept blank
    assert personal == [["Full name", "Jordan Example"], ["E-mail", "jordan@example.com"],
                        ["Nationality", "Irish"], ["Date of birth", ""]]
    # one cloned row per item, the header row untouched
    assert education == [["Years", "Degree", "Institution"],
                         ["2004–2008", "MBA", "Eastmoor College"],
                         ["1998–2002", "BSc Physics", "Northbrook University"]]
    assert [r[1] for r in career] == ["Employer", "Alpha", "Beta", "Gamma"]
    text = [p.text for p in read_paragraphs(out)]
    assert "Shortlisted for the role of Chief Operating Officer at Contoso." in text
    assert "Confidential – prepared for Contoso" in text
    assert [t for t in text if " – " in t and t[0] != "C"] == [
        "English – native", "German – fluent", "French – basic"]


def test_cloned_rows_keep_the_table_formatting():
    out = LoadedDocx(render(table_template(), TemplateSpec.model_validate(TABLE_SPEC), DATA))
    rows = list(out.document.tables[1]._tbl.iter(ox.TR))
    assert len(rows) == 3
    first, second = rows[1], rows[2]
    strip = lambda el: [c.tag for c in el.iter()]  # noqa: E731 - same structure, other text
    assert strip(first) == strip(second)


def test_empty_table_list_removes_its_rows_and_heading():
    data = dict(DATA, career=[])
    out = render(table_template(), TemplateSpec.model_validate(TABLE_SPEC), data)
    career = table_rows(out)[2]
    assert career == [["Period", "Employer", "Role"]]  # header kept, example rows gone
    assert "Career history" not in [p.text for p in read_paragraphs(out)]


BULLETS_SPEC = {
    "fields": [
        f("candidate_name", "Candidate"),
        f("client", "Client", source="hiring_company"),
        f("report_date", "Date", source="report_date", date_format="%d %B %Y"),
        f("current_role", "Current role"),
        f("current_employer", "Current employer"),
        f("location", "Location", missing="remove_line"),
        f("notice_period", "Notice period", missing="remove_line"),
        f("career", "Career", "list", fields=[
            f("company", "Company"), f("period", "Period"),
            f("roles", "Roles", "list", fields=[f("title", "Title"), f("period", "Period"),
                                                f("achievement", "Achievement")])]),
        f("education", "Education", "list", fields=[f("degree", "Degree"), f("institution", "Institution"),
                                                    f("year", "Year")]),
    ],
    "fills": [
        {"id": "document:1", "slots": [slot("candidate_name", "____________")]},
        {"id": "document:2", "slots": [slot("client", "____________"), slot("report_date", "DD Month YYYY")]},
        {"id": "document:4", "slots": [slot("current_role", mode="append")], "primary_field": "current_role"},
        {"id": "document:5", "slots": [slot("current_employer", mode="append")], "primary_field": "current_employer"},
        {"id": "document:6", "slots": [slot("location", mode="append")], "primary_field": "location"},
        {"id": "document:7", "slots": [slot("notice_period", mode="append")], "primary_field": "notice_period"},
    ],
    "repeats": [
        {"field": "career", "region": [f"document:{i}" for i in range(10, 16)], "variants": [{"elements": [
            {"id": "document:10", "slots": [slot("company", "Company Name"), slot("period", "YYYY–YYYY")]},
            {"type": "repeat", "field": "roles", "region": ["document:11", "document:12"], "variants": [{"elements": [
                {"id": "document:11", "slots": [slot("title", "Role title"), slot("period", "YYYY–YYYY"),
                                                slot("achievement", "key achievement")]}]}]},
        ]}]},
        {"field": "education", "region": ["document:17", "document:18"], "variants": [{"elements": [
            {"id": "document:17", "slots": [slot("degree", "Degree"), slot("institution", "Institution"),
                                            slot("year", "YYYY")]}]}]},
    ],
    "remove": ["document:9"],
}


def test_nested_bullets_keep_their_levels():
    spec = TemplateSpec.model_validate(BULLETS_SPEC)
    assert validate_spec(spec, read_paragraphs(bullets_template())) == []
    data = {
        "candidate_name": "Jordan Example", "client": "Contoso", "report_date": "3 March 2026",
        "current_role": "COO", "current_employer": "Alpha", "location": None, "notice_period": "3 months",
        "career": [{"company": "Alpha", "period": "2019–present", "roles": [
            {"title": "COO", "period": "2021–present", "achievement": "Cut costs by 12%"},
            {"title": "VP Operations", "period": "2019–2021", "achievement": "Opened two plants"}]}],
        "education": [{"degree": "MBA", "institution": "Eastmoor College", "year": "2008"}],
    }
    paras = read_paragraphs(render(bullets_template(), spec, data))
    by_text = {p.text: p for p in paras}
    assert "Candidate: Jordan Example" in by_text
    assert "Prepared for Contoso on 3 March 2026" in by_text
    assert "Notice period: 3 months" in by_text
    assert not any(t.startswith("Location:") for t in by_text)  # remove_line
    assert by_text["COO, 2021–present: Cut costs by 12%"].style == "ListBullet2"
    assert by_text["Alpha (2019–present)"].style is None
    assert "MBA, Eastmoor College (2008)" in by_text
    assert not any("Most recent employer first" in t for t in by_text)


def test_report_date_follows_the_template_example():
    day = date(2026, 3, 3)
    assert format_date(day, None) == "3 March 2026"  # the template shows no format
    assert format_date(day, "%B %Y") == "March 2026"
    assert format_date(day, "%d %B %Y") == "3 March 2026"
    assert format_date(day, "%d/%m/%Y") == "03/03/2026"


def test_missing_value_takes_its_punctuation_with_it():
    spec = TemplateSpec.model_validate(BULLETS_SPEC)
    data = {
        "candidate_name": "Jordan Example", "client": "Contoso", "report_date": "3 March 2026",
        "current_role": "COO", "current_employer": "Alpha", "location": "London", "notice_period": None,
        "career": [{"company": "Alpha", "period": None, "roles": [
            {"title": "Planner", "period": "2005–2011", "achievement": None},
            {"title": "Analyst", "period": None, "achievement": "Built the model"}]}],
        "education": [{"degree": "MBA", "institution": "Eastmoor College", "year": None}],
    }
    text = [p.text for p in read_paragraphs(render(bullets_template(), spec, data))]
    assert "Planner, 2005–2011" in text
    assert "Analyst: Built the model" in text
    assert "Alpha" in text  # "(YYYY–YYYY)" removed with its brackets
    assert "MBA, Eastmoor College" in text


def test_normalisation_fixes_unambiguous_slips():

    raw = dict(BULLETS_SPEC)
    raw["fills"] = [dict(x) for x in BULLETS_SPEC["fills"]]
    raw["fills"][0] = {"id": "document:1", "slots": [slot("candidate_name", "______________")]}  # 14 vs 12
    raw["fills"].append({"id": "document:17", "slots": [slot("education", "Degree")]})  # also a list example
    spec = normalise_spec(TemplateSpec.model_validate(raw), read_paragraphs(bullets_template()))
    assert spec.fills[0].slots[0].match == "____________"
    assert "document:17" not in [pt.id for pt in spec.fills]
    assert validate_spec(spec, read_paragraphs(bullets_template())) == []


def test_an_ongoing_period_ends_the_way_the_template_shows():
    from app.ai.extract import normalise
    from app.docx_engine import FieldSpec

    def period(value, description):
        field = FieldSpec(key="period", label="Period", description=description, kind="text")
        return normalise({"period": value}, [field])["period"]

    years = "Years only: 'YYYY–YYYY', or 'YYYY–' when it has not ended"
    assert period("2019–present", years) == "2019–"
    assert period("2019 to present", years) == "2019–"
    assert period("2019–", years) == "2019–"
    assert period("2019–present", "YYYY–YYYY, or YYYY–present while it continues") == "2019–present"
    assert period("2019–heute", "Nur Jahre: 'YYYY–YYYY'") == "2019–heute"  # its own language
    assert period("2019–2023", years) == "2019–2023"
    assert period("2019–2019", years) == "2019"
    assert period("2019-05–2019-05", years) == "2019-05"
    assert period("2019-05–2019-06", years) == "2019-05–2019-06"
    assert period("2019–present", "e.g. '2019–present'") == "2019–present"  # the template's word


def test_the_line_of_a_missing_value_stays_or_goes_as_the_template_version_says():
    d = docx.Document()
    d.add_paragraph("Private phone: [Phone]")
    d.add_paragraph("Interests: [Interests]")
    buf = io.BytesIO()
    d.save(buf)
    spec = normalise_spec(TemplateSpec.model_validate({
        "fields": [f("phone", "Phone"), f("interests", "Interests", missing="remove_line")],
        "fills": [
            {"id": "document:0", "slots": [slot("phone", "[Phone]")], "primary_field": "phone"},
            {"id": "document:1", "slots": [slot("interests", "[Interests]")],
             "primary_field": "interests"}]}), read_paragraphs(buf.getvalue()))
    data = {"phone": None, "interests": None}
    assert lines(render(buf.getvalue(), spec, data)) == ["Private phone: "]
    spec.fields[0].missing = "remove_line"  # the manager's choice, for any field
    assert lines(render(buf.getvalue(), spec, data)) == []


def test_a_period_without_digits_is_dropped():
    from app.ai.extract import normalise
    from app.docx_engine import FieldSpec

    fields = [FieldSpec(key="other", label="Other", description="", kind="list", fields=[
        FieldSpec(key="period", label="Period", description="", kind="text"),
        FieldSpec(key="description", label="Description", description="", kind="text")])]
    out = normalise({"other": [{"period": "Rachel Nguyen", "description": "Award"},
                               {"period": "2019–present", "description": "Board"}]}, fields)
    assert [i["period"] for i in out["other"]] == [None, "2019–present"]


def lines(data: bytes) -> list[str]:
    return [p.text for p in read_paragraphs(data)]


def test_instructions_of_the_writer_never_reach_the_report():
    doc = docx.Document()
    for line in ("Grey note: delete me", "[Insert 3-5 bullet points]", "[Achievement]",
                 "Board roles (only if any - otherwise delete this section)", "[Board role]",
                 "Salary:\t[amount]", "Comments", "[Write your comments here]"):
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    paragraphs = read_paragraphs(buf.getvalue())
    one = [f("text", "Text")]
    raw = {
        "fields": [f("achievements", "Achievements", "list", fields=one),
                   f("boards", "Boards", "list", missing="remove_line", fields=one),
                   f("salary", "Salary")],
        "fills": [{"id": "document:5", "slots": [slot("salary", mode="append")],
                   "primary_field": "salary"}],
        "repeats": [
            {"field": "achievements", "region": ["document:2"], "variants": [{"elements": [
                {"id": "document:2", "slots": [slot("text", "[Achievement]")]}]}]},
            {"field": "boards", "region": ["document:4"], "heading": ["document:3"],
             "variants": [{"elements": [
                 {"id": "document:4", "slots": [slot("text", "[Board role]")]}]}]}],
    }
    # Left in the report, they are reported so that the model gets a second chance.
    careless = normalise_spec(TemplateSpec.model_validate(raw), paragraphs)
    assert validate_spec(careless, paragraphs) == []
    assert [w.split("'")[1] for w in weak_points(careless, paragraphs)] == \
        ["document:1", "document:3"]
    assert any("looks like an instruction" in w
               for w in unbound_placeholder_warnings(careless, paragraphs))

    note = "(only if any - otherwise delete this section)"
    spec = normalise_spec(TemplateSpec.model_validate(raw | {
        "remove": ["document:1"],
        "erase": [{"id": "document:0", "text": "Grey note: delete me"},  # the whole paragraph
                  {"id": "document:3", "text": note},
                  {"id": "document:6", "text": "(not there)"}]}), paragraphs)
    assert validate_spec(spec, paragraphs) == []
    assert weak_points(spec, paragraphs) == []
    data = {"achievements": [{"text": "Grew sales"}], "boards": [{"text": "Trustee"}]}
    assert lines(render(buf.getvalue(), spec, data)) == [
        "Grew sales", "Board roles", "Trustee", "Salary:\t", "Comments",
        "[Write your comments here]"]
    out = lines(render(buf.getvalue(), spec, {"salary": "£100,000"}))
    assert "Salary:\t£100,000" in out
    assert not any("Board roles" in line for line in out)


def test_periods_of_a_company_and_its_positions_agree():
    years = [f("period", "Years"), f("title", "Title")]
    fields = TemplateSpec.model_validate({"fields": [
        f("date_of_birth", "Date of birth"),
        f("education", "Education", "list", fields=years),
        f("career", "Career", "list", fields=[
            f("period", "Years"), f("company", "Company"),
            f("positions", "Positions", "list", fields=years)]),
    ]}).fields

    def career(period, *positions):
        data = {"career": [{"period": period, "company": "Contoso", "positions": [
            {"period": p, "title": f"Job {i}"} for i, p in enumerate(positions)]}]}
        item = normalise(data, fields)["career"][0]
        return item["period"], [p["period"] for p in item["positions"]]

    # The time at a company starts with the first position there.
    assert career("2017–", "2017–", "2012–2017") == ("2012–", ["2017–", "2012–2017"])
    assert career("2017–present", "2017–present", "2012–2017")[0] == "2012–present"
    assert career("2017-03–2020-01", "2016-11–2020-01")[0] == "2016-11–2020-01"
    assert career("2017-03–2020-01", "2017–2020")[0] == "2017-03–2020-01"  # same year, less detail
    assert career("2012–2020", "2017–2020", "2012–2017")[0] == "2012–2020"
    assert career("2012–2020", None) == ("2012–2020", ["2012–2020"])
    # A date of birth is not the date of the only degree.
    one = normalise({"date_of_birth": "1977", "education": [{"title": "MBA"}]}, fields)
    assert one["education"] == [{"period": None, "title": "MBA"}]


def test_the_example_word_of_a_list_line_is_replaced_not_kept():
    doc = docx.Document()
    for line in ("XXXX\tPosition", "XXXX\t", "[Strength]", "[Strength]", "[Strength]"):
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    paragraphs = read_paragraphs(buf.getvalue())

    def jobs(line):
        return normalise_spec(TemplateSpec.model_validate({
            "fields": [f("jobs", "Jobs", "list", fields=[f("period", "Years"), f("title", "Title")])],
            "repeats": [{"field": "jobs", "region": [line], "variants": [{"elements": [
                {"id": line, "slots": [slot("period", "XXXX"), slot("title", mode="append")]}]}]}],
        }), paragraphs)

    data = {"jobs": [{"period": "2019–", "title": "CEO"}]}
    for line in ("document:0", "document:1"):
        spec = jobs(line)
        assert validate_spec(spec, paragraphs) == []
        assert "2019–\tCEO" in lines(render(buf.getvalue(), spec, data))
    # Repeated examples that nobody placed are pointed out to the model, once.
    assert len(weak_points(jobs("document:0"), paragraphs)) == 1


def test_the_comparison_of_versions_ignores_how_a_template_names_the_same_value():
    def labels(*fields):
        return _labels([FieldSpec(**f(k, label, source=source))
                        for k, label, source in fields])

    old = labels(("report_date", "Report date", "report_date"), ("email", "E-mail", "cv"))
    new = labels(("date", "Date", "report_date"), ("mail", "Email", "cv"),
                 ("skills", "Skills", "cv"))
    assert set(new) - set(old) == {"skills"} and not set(old) - set(new)
