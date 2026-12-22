import io
import zipfile

import docx
import pytest
from lxml import etree

from app.docx_engine import (
    FieldSpec,
    LoadedDocx,
    TemplateSpec,
    read_paragraphs,
    render,
    unbound_placeholder_warnings,
    validate_spec,
)
from app.docx_engine import ooxml as ox
from app.docx_engine.spec import Slot, normalise_spec

PLACEHOLDER_RESIDUE = [
    "[Years]", "[Candidate name]", "[Role]", "[Company]", "[Job title]", "[Date]", "[Reviewer]",
    "What the company does", "Responsibilities and results", "YYYY", "Company name",
    "Robin Ashdown", "Halden Labs", "March 2025", "oldest to newest",
]


def texts(data: bytes) -> list[str]:
    return [p.text for p in read_paragraphs(data)]


def c14n(el) -> bytes:
    return etree.tostring(el, method="c14n")


# ------------------------------------------------------------------------- reader

def test_reader_indexes_body_header_and_footer(template_bytes):
    paras = read_paragraphs(template_bytes("standard"))
    ids = [p.id for p in paras]
    assert ids[0] == "document:0"
    assert "header1:0" in ids and "footer1:0" in ids
    by_id = {p.id: p for p in paras}
    assert by_id["document:6"].text == "Phone:\t"
    assert by_id["header1:0"].text == "Candidate profile\t[Candidate name]"


# --------------------------------------------------------------------- validation

@pytest.mark.parametrize("name", ["standard", "compact"])
def test_reference_specs_are_valid(name, template_bytes, spec_for):
    assert validate_spec(spec_for(name), read_paragraphs(template_bytes(name))) == []


def test_validation_reports_wrong_text_and_unknown_field(template_bytes, spec_for):
    spec = spec_for("standard")
    spec.fills[0].slots[0] = Slot(field="candidate_name", mode="replace", match="Nope")
    spec.fills[1].slots[0] = Slot(field="no_such_field", mode="replace", match="[Role]")
    errors = validate_spec(spec, read_paragraphs(template_bytes("standard")))
    assert any("'Nope' not found" in e for e in errors)
    assert any("no_such_field" in e for e in errors)


def test_review_warns_about_untouched_placeholders(template_bytes, spec_for):
    spec = spec_for("standard")
    spec.fills = [f for f in spec.fills if f.id != "document:4"]
    warnings = unbound_placeholder_warnings(spec, read_paragraphs(template_bytes("standard")))
    assert any("[Company]" in w for w in warnings)


# ---------------------------------------------------------------------- rendering

@pytest.mark.parametrize("name", ["standard", "compact"])
def test_report_has_data_and_no_placeholders(name, template_bytes, spec_for, candidate):
    out = render(template_bytes(name), spec_for(name), candidate)
    docx.Document(io.BytesIO(out))  # opens as a valid package
    body = "\n".join(texts(out))
    for value in ["Jordan Example", "Chief Operating Officer", "Contoso Pharma",
                  "December 2026", "jordan@example.com", "Lean Six Sigma Black Belt",
                  "Logistics Director", "Beta Traders"]:
        assert value in body
    for residue in PLACEHOLDER_RESIDUE:
        assert residue not in body, residue


def test_header_is_filled(template_bytes, spec_for, candidate):
    out = render(template_bytes("standard"), spec_for("standard"), candidate)
    header = [p.text for p in read_paragraphs(out) if p.part == "header1"]
    assert header == ["Candidate profile\tJordan Example"]


def test_missing_value_policies(template_bytes, spec_for, candidate):
    out = texts(render(template_bytes("standard"), spec_for("standard"), candidate))
    assert "Phone:\t" in out  # keep_label: label kept, value blank
    assert not any(t.startswith("Interests:") for t in out)  # remove_line
    assert "Boards and volunteering" not in out  # empty list, heading gone
    assert "Additional information" not in out
    assert "Education" in out


def test_nested_list_and_layout_variants(template_bytes, spec_for, candidate):
    out = texts(render(template_bytes("standard"), spec_for("standard"), candidate))
    career = out[out.index("Experience") + 1: out.index("Education")]
    assert career == [
        "2011–2019\tBeta Traders",
        "Food importer.",
        "2011–2015\tLogistics Manager",
        "Built the planning team.",
        "2015–2019\tLogistics Director",
        "Reported to the CEO.\nCut costs by 10%.",
        # one position: single-line variant; no description, so that line is dropped
        "2019–present\tHead of Operations at Alpha Corp",
        "Leads 140 people.",
    ]


def test_a_single_layout_for_every_company(template_bytes, spec_for, candidate):
    """Without the one-position variant, every company goes above its positions."""
    spec = spec_for("standard")
    career = next(rb for rb in spec.repeats if rb.field == "career")
    career.variants = career.variants[-1:]
    template = template_bytes("standard")
    assert validate_spec(spec, read_paragraphs(template)) == []
    out = texts(render(template, spec, candidate))
    lines = out[out.index("Experience") + 1: out.index("Education")]
    assert lines[-3:] == ["2019–present\tAlpha Corp", "2019–present\tHead of Operations",
                          "Leads 140 people."]
    assert "[Write your notes here]" in out  # what a person writes later is left alone


def test_items_the_template_asks_to_stress_are_bold(template_bytes, spec_for, candidate):
    """'Highest degree in bold': a field of the item says which one it is."""
    spec = spec_for("compact").model_copy(deep=True)
    education = next(f for f in spec.fields if f.key == "education")
    education.fields.append(FieldSpec(key="main", label="Highest", kind="text",
                                      description="'yes' for the highest degree"))
    block = next(rb for rb in spec.repeats if rb.field == "education")
    for slot in block.variants[0].elements[0].slots:
        slot.bold_if = "main"
    template = template_bytes("compact")
    assert validate_spec(spec, read_paragraphs(template)) == []
    data = dict(candidate, education=[
        {"period": "1994–1998", "description": "B.Sc. Physics", "main": None},
        {"period": "1998–2003", "description": "Ph.D. Physics", "main": "yes"}])
    report = LoadedDocx(render(template, spec, data))

    def bold_text(line):
        p = next(p for p in report.paragraphs.values() if line in ox.paragraph_text(p))
        return "".join(pc.text for pc in ox.paragraph_pieces(p)
                       if "bold" in ox.run_format(pc.run) and pc.text != "\t")

    assert bold_text("Ph.D. Physics") == "1998–2003Ph.D. Physics"
    assert bold_text("B.Sc. Physics") == ""


def test_a_template_can_repeat_company_in_position_line(template_bytes, spec_for, candidate):
    out = texts(render(template_bytes("compact"), spec_for("compact"), candidate))
    assert "2011–2015\tLogistics Manager, Beta Traders" in out
    assert not any("oldest to newest" in t for t in out)


def test_filled_value_keeps_placeholder_formatting(template_bytes, spec_for, candidate):
    template = LoadedDocx(template_bytes("standard"))
    before = ox.paragraph_runs(template.paragraphs["document:1"])[0].find(ox.RPR)
    report = LoadedDocx(render(template_bytes("standard"), spec_for("standard"), candidate))
    p = report.paragraphs["document:1"]
    assert ox.paragraph_text(p) == "Jordan Example"
    assert c14n(ox.paragraph_runs(p)[0].find(ox.RPR)) == c14n(before)


@pytest.mark.parametrize("name", ["standard", "compact"])
def test_untouched_content_is_identical(name, template_bytes, spec_for, candidate):
    """Every paragraph the spec does not touch appears unchanged, in the same order."""
    spec = spec_for(name)
    touched = {pt.id for pt in spec.fills} | set(spec.remove)
    for rb in spec.repeats:
        touched |= set(rb.region) | set(rb.heading)
    template = LoadedDocx(template_bytes(name))
    expected = [c14n(p) for pid, p in template.paragraphs.items() if pid not in touched]
    report = LoadedDocx(render(template_bytes(name), spec, candidate))
    actual = [c14n(p) for p in report.paragraphs.values()]
    it = iter(actual)
    assert all(any(e == a for a in it) for e in expected)


@pytest.mark.parametrize("name", ["standard", "compact"])
def test_other_package_parts_unchanged(name, template_bytes, spec_for, candidate):
    src = zipfile.ZipFile(io.BytesIO(template_bytes(name)))
    out = zipfile.ZipFile(io.BytesIO(render(template_bytes(name), spec_for(name), candidate)))
    assert set(src.namelist()) == set(out.namelist())
    for part in src.namelist():
        if part in ("word/document.xml", "word/header1.xml"):
            continue
        a, b = src.read(part), out.read(part)
        if part.endswith((".xml", ".rels")):
            a = etree.tostring(etree.fromstring(a), method="c14n")
            b = etree.tostring(etree.fromstring(b), method="c14n")
        assert a == b, part


def test_placeholder_split_across_runs():
    """Word often splits text into several runs; replacement must still work."""
    d = docx.Document()
    p = d.add_paragraph()
    first = p.add_run("Name of ")
    first.bold = True
    p.add_run("comp")
    p.add_run("any here")
    buf = io.BytesIO()
    d.save(buf)
    loaded = LoadedDocx(buf.getvalue())
    el = loaded.paragraphs["document:0"]
    ox.replace_span(el, 0, len("Name of company"), "Contoso")
    assert ox.paragraph_text(el) == "Contoso here"
    assert ox.run_format(ox.paragraph_runs(el)[0]) == ["bold"]


def test_validation_reports_a_field_that_is_never_placed(template_bytes, spec_for):
    spec = spec_for("standard")
    proto = spec.repeats[0].variants[0].elements[0]
    proto.slots = [s for s in proto.slots if s.field != "description"]
    errors = validate_spec(spec, read_paragraphs(template_bytes("standard")))
    assert any("'education.description' is defined but never placed" in e for e in errors)


def test_normalise_drops_removals_that_overlap_another_role(template_bytes, spec_for):
    from app.docx_engine.spec import normalise_spec

    spec = spec_for("standard")
    spec.remove = ["document:24", "document:25", "document:1"]  # heading, example, filled
    assert normalise_spec(spec).remove == []
    assert validate_spec(spec, read_paragraphs(template_bytes("standard"))) == []


def test_list_fields_named_with_the_list_in_front_are_still_filled(template_bytes, spec_for,
                                                                     candidate):
    """A model sometimes writes "education.period" inside the education list instead of
    "period". The validator accepts both; the report must not come out blank."""
    from app.docx_engine.spec import iter_paragraph_templates, normalise_spec

    expected = texts(render(template_bytes("standard"), spec_for("standard"), candidate))
    spec = spec_for("standard")

    def prefix(rb):
        for v in rb.variants:
            for el in v.elements:
                if hasattr(el, "slots"):
                    for slot in el.slots:
                        slot.field = f"{rb.field}.{slot.field}"
                else:
                    el.field = f"{rb.field}.{el.field}"
                    prefix(el)

    for rb in spec.repeats:
        prefix(rb)
    assert any("." in s.field for rb in spec.repeats for v in rb.variants
               for pt in iter_paragraph_templates(v.elements) for s in pt.slots)
    paragraphs = read_paragraphs(template_bytes("standard"))
    assert validate_spec(spec, paragraphs) == []
    # Stored specs render correctly as they are, and new ones are normalised.
    assert texts(render(template_bytes("standard"), spec, candidate)) == expected
    assert texts(render(template_bytes("standard"), normalise_spec(spec), candidate)) == expected


def test_an_example_value_is_replaced_everywhere_it_is_named(template_bytes, spec_for, candidate):
    """The cover says 'Halden Labs' and so does the confidentiality text: a spec that
    forgets the second would show one client's name in another client's report."""
    spec = spec_for("compact").model_copy(deep=True)
    spec.fills = [pt for pt in spec.fills if pt.id not in ("document:5", "header1:0")]
    template = template_bytes("compact")
    spec = normalise_spec(spec, read_paragraphs(template))
    assert validate_spec(spec, read_paragraphs(template)) == []
    out = "\n".join(texts(render(template, spec, candidate)))
    assert "Halden Labs" not in out and "Robin Ashdown" not in out
    assert "Written for Contoso Pharma only" in out


def test_a_label_is_not_taken_for_an_example_value():
    d = docx.Document()
    for line in ("Job Title", "Job Title:\t", "We present this person for the role of Job Title, and Job Title only."):
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    paragraphs = read_paragraphs(buf.getvalue())
    spec = normalise_spec(TemplateSpec.model_validate({
        "fields": [{"key": "role", "label": "Role", "description": "", "kind": "text",
                    "source": "position_title"}],
        "fills": [{"id": "document:0",
                   "slots": [{"field": "role", "mode": "replace", "match": "Job Title"}]}]}),
        paragraphs)
    assert [(pt.id, len(pt.slots)) for pt in spec.fills] == [("document:0", 1), ("document:2", 2)]
    assert validate_spec(spec, paragraphs) == []
    out = texts(render(buf.getvalue(), spec, {"role": "COO"}))
    assert out == ["COO", "Job Title:\t", "We present this person for the role of COO, and COO only."]
    assert any("Job Title:" in w for w in unbound_placeholder_warnings(spec, paragraphs))
