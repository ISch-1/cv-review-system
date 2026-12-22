"""Report templates used by the tests, the evaluation and examples/templates.

They are invented, and each one marks its data in a different way:

* standard: bracketed placeholders, a company with its positions below it;
* compact: example values written as if they were real, date masks and instructions for
  the writer, the way a firm's older template often looks;
* table: label/value tables and one table row per list item;
* bullets: labelled bullets and nested bullet lists.
"""

from __future__ import annotations

import io
from functools import lru_cache

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

TEAL = RGBColor(0x0F, 0x5E, 0x63)
GREY = RGBColor(0x6B, 0x72, 0x80)


def _save(doc) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _bold_row(row):
    for cell in row.cells:
        for r in cell.paragraphs[0].runs:
            r.bold = True


def table_template() -> bytes:
    """Everything in tables: label/value rows, and lists as one table row per item."""
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Confidential – prepared for [Client]"

    p = d.add_paragraph()
    r = p.add_run("CANDIDATE PROFILE")
    r.bold, r.font.size, r.font.color.rgb = True, Pt(10), TEAL
    p = d.add_paragraph()
    r = p.add_run("[Full name]")
    r.bold, r.font.size = True, Pt(22)
    d.add_paragraph("Shortlisted for the role of [Role] at [Client].")

    d.add_heading("Personal information", level=2)
    t = d.add_table(rows=5, cols=2, style="Table Grid")
    for i, label in enumerate(["Full name", "Telephone", "E-mail", "Nationality", "Date of birth"]):
        t.cell(i, 0).text = label

    d.add_heading("Education", level=2)
    t = d.add_table(rows=2, cols=3, style="Table Grid")
    for i, text in enumerate(["Years", "Degree", "Institution"]):
        t.cell(0, i).text = text
    _bold_row(t.rows[0])
    for i, text in enumerate(["YYYY–YYYY", "Degree", "University"]):
        t.cell(1, i).text = text

    d.add_heading("Languages", level=2)
    d.add_paragraph("Language – level", style="List Bullet")
    d.add_paragraph("Language – level", style="List Bullet")

    d.add_heading("Career history", level=2)
    t = d.add_table(rows=3, cols=3, style="Table Grid")
    for i, text in enumerate(["Period", "Employer", "Role"]):
        t.cell(0, i).text = text
    _bold_row(t.rows[0])
    for row in (1, 2):
        for i, text in enumerate(["YYYY–YYYY", "Company name", "Job title"]):
            t.cell(row, i).text = text

    d.add_heading("Reviewer's assessment", level=2)
    p = d.add_paragraph()
    r = p.add_run("<Assessment to be written by the reviewer>")
    r.italic, r.font.color.rgb = True, GREY
    return _save(d)


def bullets_template() -> bytes:
    """Key facts as labelled bullets and a career as company lines with nested role bullets."""
    d = Document()
    d.sections[0].footer.paragraphs[0].text = "Shortlist summary · strictly confidential"

    d.add_paragraph("Shortlist summary", style="Title")
    d.add_paragraph("Candidate: ____________")
    p = d.add_paragraph("Prepared for ____________ on DD Month YYYY")
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT

    d.add_heading("At a glance", level=1)
    for label in ["Current role: ", "Current employer: ", "Location: ", "Notice period: "]:
        d.add_paragraph(label, style="List Bullet")

    d.add_heading("Career", level=1)
    note = d.add_paragraph()
    r = note.add_run("(Most recent employer first. One line per role, with its key achievement.)")
    r.italic, r.font.color.rgb = True, GREY
    for _ in range(2):
        p = d.add_paragraph()
        r = p.add_run("Company Name (YYYY–YYYY)")
        r.bold = True
        d.add_paragraph("Role title, YYYY–YYYY: key achievement", style="List Bullet 2")
        d.add_paragraph("Role title, YYYY–YYYY: key achievement", style="List Bullet 2")

    d.add_heading("Education", level=1)
    d.add_paragraph("Degree, Institution (YYYY)", style="List Bullet")
    d.add_paragraph("Degree, Institution (YYYY)", style="List Bullet")
    return _save(d)


def _line(d, text: str, *, size: float = 10.5, bold=False, italic=False, color=None, tab=3.5):
    """One paragraph; a label before a tab ("Phone:") is set in bold."""
    p = d.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    label, sep, rest = text.partition("\t")
    if sep:
        p.paragraph_format.tab_stops.add_tab_stop(Cm(tab))
    for part, strong in ((label, bold or label.endswith(":")), (sep + rest, bold)):
        if part:
            r = p.add_run(part)
            r.bold, r.italic, r.font.size = strong, italic, Pt(size)
            if color is not None:
                r.font.color.rgb = color
    return p


def _section(d, text: str):
    p = _line(d, text, size=13, bold=True, color=TEAL)
    p.paragraph_format.space_before = Pt(12)


@lru_cache
def standard_template() -> bytes:
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Candidate profile\t[Candidate name]"
    d.sections[0].footer.paragraphs[0].text = "Confidential"
    _line(d, "CANDIDATE PROFILE", size=9, bold=True, color=GREY)
    _line(d, "[Candidate name]", size=24, bold=True, color=TEAL)
    _line(d, "[Role] at [Company]", size=13)
    _line(d, "Prepared on [Date]", color=GREY)
    _line(d, "Written for [Company]. Please share it only with the people who take part in "
             "this selection.", italic=True, color=GREY)
    _section(d, "Contact")
    for label in ("Phone", "Email", "Location"):
        _line(d, f"{label}:\t")
    _section(d, "At a glance")
    for label in ("Current role", "Current company", "Languages", "Interests"):
        _line(d, f"{label}:\t")
    _section(d, "Experience")
    _line(d, "[Years]\t[Company]", bold=True)
    _line(d, "[What the company does]", italic=True, color=GREY)
    for _ in range(2):
        _line(d, "[Years]\t[Job title]")
        _line(d, "[Responsibilities and results]")
    _line(d, "[Years]\t[Job title] at [Company]", bold=True)
    _line(d, "[What the company does]", italic=True, color=GREY)
    _line(d, "[Responsibilities and results]")
    for title in ("Education", "Certifications and courses", "Boards and volunteering",
                  "Additional information"):
        _section(d, title)
        for _ in range(2):
            _line(d, "[Years]\t")
    _section(d, "Reviewer notes")
    _line(d, "[Write your notes here]", italic=True, color=GREY)
    _line(d, "Prepared by: [Reviewer]", color=GREY)
    return _save(d)


@lru_cache
def compact_template() -> bytes:
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Shortlist\tRobin Ashdown"
    d.sections[0].footer.paragraphs[0].text = "Confidential"
    _line(d, "Shortlist profile", size=10, color=GREY)
    _line(d, "Robin Ashdown", size=20, bold=True)
    _line(d, "Operations Director", size=13)
    _line(d, "Halden Labs", size=13)
    _line(d, "Confidential, March 2025", color=GREY)
    _line(d, "Written for Halden Labs only. Do not forward it outside the selection team.",
          italic=True)
    _section(d, "Details")
    for label in ("Phone", "Second phone", "Email", "Location", "Work permit", "Languages"):
        _line(d, f"{label}:\t")
    _section(d, "Education")
    _line(d, "YYYY–YYYY\tStudies from oldest to newest, highest degree in bold")
    _line(d, "YYYY–YYYY\t")
    _section(d, "Certifications and courses")
    _line(d, "YYYY\tCourses from oldest to newest")
    _line(d, "YYYY\t")
    _section(d, "Boards and volunteering")
    for _ in range(2):
        _line(d, "YYYY–YYYY\t")
    _section(d, "Experience")
    _line(d, "List the jobs from oldest to newest and finish with the current one.",
          italic=True, color=GREY)
    _line(d, "YYYY–YYYY\tCompany name", bold=True)
    _line(d, "What the company does", italic=True)
    for _ in range(2):
        _line(d, "YYYY–YYYY\tJob title, Company name")
        _line(d, "Responsibilities and results")
    _line(d, "YYYY–YYYY\tJob title at Company name", bold=True)
    _line(d, "What the company does", italic=True)
    _line(d, "Responsibilities and results")
    _section(d, "Reviewer notes")
    _line(d, "")
    return _save(d)


TEMPLATES = {"standard": standard_template, "compact": compact_template,
             "table": table_template, "bullets": bullets_template}
