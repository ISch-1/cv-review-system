"""Builds the test templates in this folder: run it with the backend's Python.

    python examples/templates/make_templates.py

Each one probes a different way of writing a Word template for people, not for software (see
README.md for what to expect from each). They are invented; no real company is meant.
"""

from __future__ import annotations

import copy
import io
import sys
from pathlib import Path

import docx
import pymupdf
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "backend"))

from evals.template_factory import standard_template  # noqa: E402


# ---------------------------------------------------------------------------- helpers

def new_doc(font: str = "Calibri", size: float = 10.5) -> docx.Document:
    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = font
    style.font.size = Pt(size)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    for s in d.sections:
        s.left_margin = s.right_margin = Cm(2.2)
        s.top_margin = s.bottom_margin = Cm(2)
    return d


def para(d, text: str = "", *, bold=False, italic=False, size=None, color=None,
         align=None, space_after=4, style=None):
    p = d.add_paragraph(style=style)
    if text:
        r = p.add_run(text)
        r.bold, r.italic = bold, italic
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
    if align:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    return p


def heading(d, text: str, color: str, size: float = 13, rule: bool = True):
    p = para(d, text, bold=True, size=size, color=color, space_after=6)
    p.paragraph_format.space_before = Pt(12)
    if rule:
        bottom_border(p, color)
    return p


def bottom_border(p, color: str):
    ppr = p._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    for k, v in {"w:val": "single", "w:sz": "4", "w:space": "1", "w:color": color}.items():
        b.set(qn(k), v)
    borders.append(b)
    ppr.append(borders)


def label_line(d, label: str, value: str = "", tab_cm: float = 4.5):
    p = d.add_paragraph()
    p.paragraph_format.tab_stops.add_tab_stop(Cm(tab_cm), WD_TAB_ALIGNMENT.LEFT)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(f"{label}\t")
    r.bold = True
    if value:
        p.add_run(value)
    return p


def shade(cell, fill: str):
    tcpr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), fill)
    tcpr.append(sh)


def table(d, header: list[str], rows: int, fill: str, widths: list[float] | None = None):
    t = d.add_table(rows=rows + 1, cols=len(header))
    t.style = "Table Grid"
    for i, h in enumerate(header):
        cell = t.rows[0].cells[i]
        cell.text = ""
        r = cell.paragraphs[0].add_run(h)
        r.bold = True
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        shade(cell, fill)
    if widths:
        for row in t.rows:
            for cell, w in zip(row.cells, widths, strict=False):
                cell.width = Cm(w)
    return t


def header_footer(d, header: str, footer: str, color: str = "6B7280"):
    for s in d.sections:
        hp = s.header.paragraphs[0]
        hp.text = header
        for r in hp.runs:
            r.font.size, r.font.color.rgb = Pt(8), RGBColor.from_string(color)
        fp = s.footer.paragraphs[0]
        fp.text = footer
        for r in fp.runs:
            r.font.size, r.font.color.rgb = Pt(8), RGBColor.from_string(color)


def content_control(p, tag: str, placeholder: str = "Click or tap here to enter text."):
    """A plain-text Word content control, the way corporate templates often mark fields."""
    sdt = OxmlElement("w:sdt")
    pr = OxmlElement("w:sdtPr")
    alias = OxmlElement("w:alias")
    alias.set(qn("w:val"), tag)
    t = OxmlElement("w:tag")
    t.set(qn("w:val"), tag)
    showing = OxmlElement("w:showingPlcHdr")
    text = OxmlElement("w:text")
    pr.extend([alias, t, showing, text])
    content = OxmlElement("w:sdtContent")
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    col = OxmlElement("w:color")
    col.set(qn("w:val"), "808080")
    rpr.append(col)
    wt = OxmlElement("w:t")
    wt.text = placeholder
    run.extend([rpr, wt])
    content.append(run)
    sdt.extend([pr, content])
    p._p.append(sdt)


def page_number(p):
    run = p.add_run()
    for kind, val in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), kind)
            run._r.append(fc)
        else:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = val
            run._r.append(it)


# -------------------------------------------------------------------------- templates

def t01_table_layout():
    """Everything in tables: details as a two-column grid, career and education as tables."""
    d = new_doc("Calibri")
    teal = "0F766E"
    para(d, "TESSEL PARTNERS", bold=True, size=16, color=teal, space_after=0)
    para(d, "Executive Candidate Profile", size=11, color="6B7280", space_after=14)
    heading(d, "Candidate", teal)
    t = d.add_table(rows=5, cols=2)
    t.style = "Table Grid"
    for row, label in zip(t.rows, ["Full name", "Current role", "Location", "Email",
                                   "Phone"], strict=True):
        row.cells[0].text = label
        row.cells[0].paragraphs[0].runs[0].bold = True
        shade(row.cells[0], "E6F2F1")
    heading(d, "Career history", teal)
    table(d, ["Period", "Company", "Role", "Key achievements"], 4, teal, [2.5, 3.5, 3.5, 6.5])
    heading(d, "Education", teal)
    table(d, ["Year", "Institution", "Degree"], 2, teal, [2.5, 6, 7.5])
    heading(d, "Languages", teal)
    table(d, ["Language", "Level"], 3, teal, [6, 10])
    heading(d, "Reviewer's assessment", teal)
    para(d, "")
    return d


def t02_curly_placeholders():
    """A one-page template with {{mustache}} placeholders and a fixed number of bullets."""
    d = new_doc("Arial", 10)
    para(d, "Contoso Search Group — Shortlist Summary", bold=True, size=14, space_after=12)
    label_line(d, "Candidate:", "{{candidate_name}}")
    label_line(d, "Current title:", "{{current_title}}")
    label_line(d, "Current employer:", "{{current_employer}}")
    label_line(d, "Prepared for:", "{{client_name}} — {{position_title}}")
    para(d, "")
    para(d, "Summary", bold=True, size=11)
    para(d, "{{professional_summary}}")
    para(d, "Three highlights", bold=True, size=11)
    for _ in range(3):
        para(d, "{{highlight}}", style="List Bullet", space_after=2)
    para(d, "Education", bold=True, size=11)
    para(d, "{{highest_degree}}, {{university}} ({{graduation_year}})")
    para(d, "")
    para(d, "Prepared by {{reviewer}} on {{date}}", italic=True, size=8, color="808080")
    return d


def t03_brackets_and_notes():
    """Square-bracket instructions, reviewer notes to remove, and data no CV contains."""
    d = new_doc("Georgia", 10.5)
    green = "14532D"
    para(d, "WOODGROVE TALENT", bold=True, size=15, color=green, space_after=0)
    para(d, "Confidential candidate briefing", italic=True, color="6B7280", space_after=12)
    note = para(d, "Reviewer note: delete every grey note like this one before the report "
                   "leaves the firm.", italic=True, size=9, color="808080")
    note.paragraph_format.space_after = Pt(10)
    heading(d, "Candidate", green)
    para(d, "[Candidate full name], [Current job title] at [Current company]")
    para(d, "Based in [City, Country]. Contact: [email] · [phone]")
    heading(d, "Why we are presenting this candidate", green)
    para(d, "[Two or three sentences on fit for the role. Do not copy the CV.]",
         italic=True, color="808080")
    heading(d, "Key achievements", green)
    para(d, "[Insert 3–5 bullet points of measurable achievements]", italic=True,
         color="808080")
    for _ in range(3):
        para(d, "[Achievement]", style="List Bullet", space_after=2)
    heading(d, "Career", green)
    para(d, "[From – To]   [Company], [Role]")
    para(d, "[One line on scope: team size, budget, reporting line]", italic=True,
         color="808080")
    heading(d, "Board roles (only if any — otherwise delete this section)", green)
    para(d, "[Board / Organisation, role, years]")
    heading(d, "Package and availability", green)
    label_line(d, "Current base salary:", "[£XXX,XXX]")
    label_line(d, "Bonus / LTIP:", "[XX% / details]")
    label_line(d, "Notice period:", "[X months]")
    label_line(d, "Willing to relocate:", "[Yes / No]")
    return d


def t04_spanish():
    """Every label and instruction in Spanish."""
    d = new_doc("Cambria", 10.5)
    plum = "6B2D5C"
    para(d, "Ficha de candidato", size=12, color=plum, space_after=0)
    para(d, "Nombre del candidato", bold=True, size=18, color=plum, space_after=0)
    para(d, "Para el puesto de Cargo — Cliente", space_after=12)
    heading(d, "Datos personales", plum)
    for label in ["Nombre:", "Domicilio:", "Teléfono:", "Correo electrónico:",
                  "Idiomas:"]:
        label_line(d, label)
    heading(d, "Formación", plum)
    for _ in range(2):
        p = label_line(d, "XXXX", "Título — Institución", 2.5)
        p.runs[0].bold = False
    heading(d, "Trayectoria profesional", plum)
    for _ in range(2):
        p = label_line(d, "XXXX", "Nombre de la empresa", 2.5)
        p.runs[0].bold = False
        para(d, "Breve descripción de la empresa", italic=True, color="6B7280")
        p = label_line(d, "XXXX", "Cargo", 2.5)
        p.runs[0].bold = False
        para(d, "Texto libre: responsabilidades, logros, a quién reporta.")
    heading(d, "Comentarios", plum)
    para(d, "[Escriba aquí sus comentarios]", italic=True, color="808080")
    header_footer(d, "Ficha de candidato\tNombre del candidato", "Confidencial")
    return d


def _replace_text(p, new: str):
    runs = p.runs
    runs[0].text = new
    for r in runs[1:]:
        r.text = ""


def t00_standard():
    """The reference template of the tests and the evaluation."""
    return docx.Document(io.BytesIO(standard_template()))


def t05_standard_v2():
    """The standard template, changed the way a team changes it between versions: one
    section renamed, one removed, two added."""
    d = t00_standard()
    paras = list(d.paragraphs)
    texts = [p.text.strip() for p in paras]
    _replace_text(paras[texts.index("Experience")], "Career history")
    for p in paras[texts.index("Certifications and courses"):
                   texts.index("Boards and volunteering")]:
        d.element.body.remove(p._p)
    # Added sections clone existing paragraphs, so they keep the template's formatting.
    notes = paras[texts.index("Reviewer notes")]
    section, line = paras[texts.index("Education")], paras[texts.index("Education") + 1]
    for title, lines in (("Languages", ["Language – level"] * 2),
                         ("Key achievements", ["[Achievement]"] * 3)):
        for source, text in [(section, title), *((line, t) for t in lines)]:
            clone = copy.deepcopy(source._p)
            notes._p.addprevious(clone)
            _replace_text(docx.text.paragraph.Paragraph(clone, notes._parent), text)
    return d


def t06_deep_nesting():
    """Career three levels deep: company, then roles, then bullet achievements per role."""
    d = new_doc("Calibri", 10.5)
    plum = "6B21A8"
    para(d, "Norvane Executive Partners", bold=True, size=15, color=plum, space_after=0)
    para(d, "Candidate dossier: Candidate Name", size=11, space_after=12)
    heading(d, "Experience", plum)
    for _ in range(2):
        p = label_line(d, "Company name", "YYYY – YYYY", 12)
        p.runs[0].font.color.rgb = RGBColor.from_string(plum)
        para(d, "Sector · size · headquarters", italic=True, color="6B7280")
        for _ in range(2):
            p = label_line(d, "    Role title", "YYYY – YYYY", 12)
            para(d, "Achievement", style="List Bullet 2", space_after=1)
            para(d, "Achievement", style="List Bullet 2", space_after=4)
    heading(d, "Education", plum)
    para(d, "Degree, Institution, Year", style="List Bullet")
    return d


def t07_content_controls():
    """Fields as Word content controls ("Click or tap here to enter text.")."""
    d = new_doc("Segoe UI", 10)
    para(d, "Whirligig Leadership — Candidate Report", bold=True, size=14, space_after=12)
    for label, tag in (("Candidate name", "CandidateName"), ("Current position", "CurrentRole"),
                       ("Current company", "CurrentCompany"), ("Nationality", "Nationality"),
                       ("Languages", "Languages")):
        p = label_line(d, f"{label}:", "", 5)
        content_control(p, tag)
    para(d, "")
    para(d, "Career summary", bold=True, size=11)
    content_control(para(d, ""), "CareerSummary")
    para(d, "Education", bold=True, size=11)
    content_control(para(d, ""), "Education")
    return d


def t08_header_footer_and_assessment():
    """Candidate data in the header and footer; the body is mostly the reviewer's own
    assessment, which no CV contains."""
    d = new_doc("Garamond", 11)
    for s in d.sections:
        hp = s.header.paragraphs[0]
        hp.text = "Candidate: Candidate Name  ·  Role: Position Title  ·  Client: Client Name"
        for r in hp.runs:
            r.font.size = Pt(8)
        fp = s.footer.paragraphs[0]
        fp.text = "Report date: DD/MM/YYYY  ·  Page "
        page_number(fp)
        for r in fp.runs:
            r.font.size = Pt(8)
    para(d, "Assessment Report", bold=True, size=16, space_after=12)
    for title in ("Motivation for the move", "Strengths against the brief",
                  "Areas to probe at interview", "References taken"):
        heading(d, title, "374151", 12)
        para(d, "Reviewer to complete.", italic=True, color="808080")
    heading(d, "Career at a glance", "374151", 12)
    para(d, "Period – Company – Role", style="List Bullet")
    para(d, "Period – Company – Role", style="List Bullet")
    return d


def t09_not_a_template():
    """A letter with nothing to fill in: the app should say so instead of inventing fields."""
    d = new_doc("Calibri", 11)
    para(d, "Ninth Street Coffee Ltd", bold=True)
    para(d, "12 High Street, Reading")
    para(d, "")
    para(d, "Dear Ms Adams,")
    para(d, "Thank you for meeting us last week. We were pleased to hear about your plans "
            "for the coming year and look forward to working together on the search.")
    para(d, "Kind regards,")
    para(d, "John Smith, Managing Director")
    return d


def t11_landscape_two_columns():
    """Landscape page, body in two newspaper columns."""
    d = new_doc("Calibri", 10)
    s = d.sections[0]
    s.orientation = WD_ORIENT.LANDSCAPE
    s.page_width, s.page_height = s.page_height, s.page_width
    cols = OxmlElement("w:cols")
    cols.set(qn("w:num"), "2")
    cols.set(qn("w:space"), "708")
    s._sectPr.append(cols)
    orange = "C2410C"
    para(d, "ORRERY SEARCH · CANDIDATE ONE-PAGER", bold=True, size=13, color=orange)
    heading(d, "Profile", orange, 11)
    label_line(d, "Name:")
    label_line(d, "Current role:")
    label_line(d, "Email:")
    heading(d, "Experience", orange, 11)
    for _ in range(3):
        para(d, "YYYY–YYYY  Company — Role", space_after=1)
        para(d, "Scope and results.", italic=True, color="6B7280")
    heading(d, "Education", orange, 11)
    para(d, "YYYY  Degree, University")
    heading(d, "Languages", orange, 11)
    para(d, "Language (level)")
    return d


def t12_logo_and_images():
    """A logo picture in the header and a signature picture in the body: they must survive."""
    d = new_doc("Calibri", 10.5)
    logo = HERE / "_logo.png"
    doc = pymupdf.open()
    page = doc.new_page(width=220, height=50)
    page.draw_rect(pymupdf.Rect(0, 0, 220, 50), color=None, fill=(0.07, 0.24, 0.45))
    page.insert_text((14, 33), "QUILLON", fontsize=22, color=(1, 1, 1))
    page.get_pixmap(dpi=144).save(str(logo))
    hp = d.sections[0].header.paragraphs[0]
    hp.add_run().add_picture(str(logo), width=Cm(4))
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    blue = "123D73"
    para(d, "Candidate Report", bold=True, size=15, color=blue, space_after=8)
    label_line(d, "Candidate:")
    label_line(d, "Position:")
    label_line(d, "Current employer:")
    heading(d, "Professional experience", blue)
    para(d, "Period | Company | Title", style="List Bullet")
    para(d, "Period | Company | Title", style="List Bullet")
    heading(d, "Education", blue)
    para(d, "Degree — Institution — Year", style="List Bullet")
    para(d, "")
    para(d, "Approved by the partner in charge:")
    d.add_picture(str(logo), width=Cm(3))
    logo.unlink()
    return d


TEMPLATES = {
    "00-standard.docx": t00_standard,
    "01-tessel-tables.docx": t01_table_layout,
    "02-contoso-curly-placeholders.docx": t02_curly_placeholders,
    "03-ashgrove-brackets-and-notes.docx": t03_brackets_and_notes,
    "04-spanish.docx": t04_spanish,
    "05-standard-v2.docx": t05_standard_v2,
    "06-norvane-deep-nesting.docx": t06_deep_nesting,
    "07-whirligig-content-controls.docx": t07_content_controls,
    "08-header-footer-assessment.docx": t08_header_footer_and_assessment,
    "09-not-a-template-letter.docx": t09_not_a_template,
    "11-orrery-landscape-columns.docx": t11_landscape_two_columns,
    "12-quillon-logo-images.docx": t12_logo_and_images,
}


def main():
    for name, build in TEMPLATES.items():
        build().save(str(HERE / name))
        print("wrote", name)
    # Not a Word file at all, with a .docx name: the upload must be refused cleanly.
    (HERE / "10-broken-not-really-docx.docx").write_text(
        "This is a plain text file renamed to .docx.", encoding="utf-8")
    print("wrote 10-broken-not-really-docx.docx")


if __name__ == "__main__":
    main()
