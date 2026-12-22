"""Synthetic CVs for evaluating extraction, each built around a specific difficulty.

Every person, company, phone number and address here is invented (fictional company
names, +44 7700 900xxx / 555-01xx phone ranges, example.com addresses). `expected` is the
correct extraction for the standard template (evals/template_factory.py), written in the
format its field descriptions ask for: periods as years ("2019–present").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

TEXT_FIELDS = ["candidate_name", "phone", "email", "location", "current_position_title",
               "current_company", "languages", "interests"]
LIST_FIELDS = ["education", "courses", "boards", "additional", "career"]


def expect(**values: Any) -> dict[str, Any]:
    data: dict[str, Any] = {k: None for k in TEXT_FIELDS} | {k: [] for k in LIST_FIELDS}
    data.update(values)
    return data


def item(period: str | None, description: str) -> dict[str, Any]:
    return {"period": period, "description": description}


def company(period: str | None, name: str, about: str | None, *positions) -> dict[str, Any]:
    return {"period": period, "company": name, "company_description": about,
            "positions": list(positions)}


def role(period: str | None, title: str, description: str | None = None) -> dict[str, Any]:
    return {"period": period, "title": title, "description": description}


@dataclass
class Case:
    id: str
    difficulty: str
    html: str
    expected: dict[str, Any] | None  # None: the document is not a CV and must be rejected
    scan: bool = False
    sidebar: str | None = None  # two-column layout: this goes in a shaded left column
    header: str | None = None
    css: str = ""
    tags: list[str] = field(default_factory=list)


CASES: list[Case] = []


def case(**kw) -> None:
    CASES.append(Case(**kw))


# ------------------------------------------------------------------------------- 01
case(
    id="c01_classic_months",
    difficulty="Standard reverse-chronological CV; dates with months ('Jan 2018 – Present').",
    html="""
<h1>Daniel Okafor</h1>
<p>14 Harbour Lane, Bristol BS1 4XX, United Kingdom · +44 7700 900 101 · daniel.okafor@example.com</p>
<h2>Experience</h2>
<h3>Ashgrove Bank, London — Jan 2018 – Present</h3>
<p class="muted">Retail and commercial bank with 9,000 employees.</p>
<p><b>Chief Risk Officer</b> (Mar 2021 – Present)</p>
<ul><li>Reports to the CEO; leads a team of 60.</li><li>Rebuilt the credit risk framework after the 2022 audit.</li></ul>
<p><b>Head of Credit Risk</b> (Jan 2018 – Feb 2021)</p>
<ul><li>Cut non-performing loans by 30%.</li></ul>
<h3>Contoso Financial, Manchester — Sep 2011 – Dec 2017</h3>
<p><b>Risk Manager</b></p>
<ul><li>Built the bank's first stress-testing model.</li></ul>
<h3>Broadgate Insurance, Leeds — Jul 2008 – Aug 2011</h3>
<p><b>Graduate Analyst</b></p>
<h2>Education</h2>
<p>MSc Financial Mathematics, Northbrook University (2007 – 2008)</p>
<p>BSc Economics, University of Eastmoor (2004 – 2007)</p>
<h2>Languages</h2><p>English (native), French (B2)</p>
<h2>Interests</h2><p>Rowing, jazz piano</p>
<h2>Personal</h2><p>Born 2 May 1986 · Married</p>
""",
    expected=expect(
        candidate_name="Daniel Okafor",
        location="14 Harbour Lane, Bristol BS1 4XX, United Kingdom",
        phone="+44 7700 900 101", email="daniel.okafor@example.com", languages="English (native), French (B2)",
        interests="Rowing, jazz piano",
        current_position_title="Chief Risk Officer", current_company="Ashgrove Bank",
        education=[item("2007–2008", "MSc Financial Mathematics, Northbrook University"),
                   item("2004–2007", "BSc Economics, University of Eastmoor")],
        career=[
            company("2018–present", "Ashgrove Bank", "Retail and commercial bank with 9,000 employees.",
                    role("2021–present", "Chief Risk Officer",
                         "Reports to the CEO; leads a team of 60. Rebuilt the credit risk framework after the 2022 audit."),
                    role("2018–2021", "Head of Credit Risk", "Cut non-performing loans by 30%.")),
            company("2011–2017", "Contoso Financial", None,
                    role("2011–2017", "Risk Manager", "Built the bank's first stress-testing model.")),
            company("2008–2011", "Broadgate Insurance", None, role("2008–2011", "Graduate Analyst")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 02
case(
    id="c02_oldest_first",
    difficulty="Career listed oldest first; the report must keep the CV's order.",
    html="""
<h1>Marta Kowalczyk</h1>
<p>Phone: +44 7700 900 102 | Email: marta.k@example.com | Kraków, Poland</p>
<h2>Professional history (chronological)</h2>
<p><b>2006 – 2010</b> · Quillon, Kraków · Junior Accountant</p>
<p><b>2010 – 2017</b> · Tessel Inc., Warsaw · Finance Manager — managed the monthly close for 12 entities.</p>
<p><b>2017 – today</b> · Ninth Street Coffee, Warsaw · Finance Director — leads finance, tax and treasury (25 people).</p>
<h2>Education</h2>
<p>2001 – 2006 Master of Economics, Kraków School of Economics</p>
<h2>Languages</h2><p>Polish – mother tongue; English – fluent; German – basic</p>
""",
    expected=expect(
        candidate_name="Marta Kowalczyk", location="Kraków, Poland", phone="+44 7700 900 102",
        email="marta.k@example.com",
        languages="Polish (native), English (fluent), German (basic)",
        current_position_title="Finance Director", current_company="Ninth Street Coffee",
        education=[item("2001–2006", "Master of Economics, Kraków School of Economics")],
        career=[
            company("2006–2010", "Quillon", None, role("2006–2010", "Junior Accountant")),
            company("2010–2017", "Tessel Inc.", None,
                    role("2010–2017", "Finance Manager", "Managed the monthly close for 12 entities.")),
            company("2017–present", "Ninth Street Coffee", None,
                    role("2017–present", "Finance Director", "Leads finance, tax and treasury (25 people).")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 03
case(
    id="c03_two_columns",
    difficulty="Two-column layout with a sidebar: the text layer interleaves both columns.",
    sidebar="""
<h2>Contact</h2>
<p>+44 7700 900 103</p><p>l.berg@example.com</p><p>Uppsala, Sweden</p>
<h2>Languages</h2><p>Swedish — native</p><p>English — fluent</p><p>Finnish — conversational</p>
<h2>Interests</h2><p>Cross-country skiing, ceramics</p>
<h2>Born</h2><p>1979</p>
""",
    html="""
<h1>Linnea Berg</h1><p class="muted">Chief Technology Officer</p>
<h2>Experience</h2>
<h3>Stratus Nine — CTO (2020 – present)</h3>
<p>Cloud services provider, 1,200 employees. Leads 300 engineers; moved the platform to a multi-region design.</p>
<h3>Alpenrose Resorts — VP Engineering (2014 – 2020)</h3>
<p>Built the booking platform used by 40 resorts.</p>
<h3>Whirligig Toys — Software Engineer (2005 – 2014)</h3>
<h2>Education</h2>
<p>MSc Computer Science — Uppsala Institute of Technology, 1999 – 2004</p>
""",
    expected=expect(
        candidate_name="Linnea Berg", location="Uppsala, Sweden", phone="+44 7700 900 103",
        email="l.berg@example.com",
        languages="Swedish (native), English (fluent), Finnish (conversational)",
        interests="Cross-country skiing, ceramics",
        current_position_title="CTO", current_company="Stratus Nine",
        education=[item("1999–2004", "MSc Computer Science, Uppsala Institute of Technology")],
        career=[
            company("2020–present", "Stratus Nine", "Cloud services provider, 1,200 employees.",
                    role("2020–present", "CTO", "Leads 300 engineers; moved the platform to a multi-region design.")),
            company("2014–2020", "Alpenrose Resorts", None,
                    role("2014–2020", "VP Engineering", "Built the booking platform used by 40 resorts.")),
            company("2005–2014", "Whirligig Toys", None, role("2005–2014", "Software Engineer")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 04
case(
    id="c04_table_grid",
    difficulty="Whole CV in label/value tables with MM/YYYY dates and a CEFR language grid.",
    html="""
<h1>Curriculum Vitae</h1>
<table>
<tr><td><b>NAME</b></td><td>Pieter van Dijk</td></tr>
<tr><td><b>ADDRESS</b></td><td>Keizersgracht 210, 1016 DZ Amsterdam, Netherlands</td></tr>
<tr><td><b>MOBILE</b></td><td>+31 6 5555 0104</td></tr>
<tr><td><b>E-MAIL</b></td><td>pieter.vandijk@example.com</td></tr>
<tr><td><b>DATE OF BIRTH</b></td><td>17/09/1975</td></tr>
<tr><td><b>MARITAL STATUS</b></td><td>Divorced</td></tr>
</table>
<h2>Work experience</h2>
<table>
<tr><td>04/2015 – present</td><td><b>Valdoro Vineyard & Winery</b>, Rotterdam<br/>Head of Logistics<br/>Runs three warehouses and a fleet of 80 trucks.</td></tr>
<tr><td>02/2009 – 03/2015</td><td><b>Meridian Importers</b>, Utrecht<br/>Transport Planner</td></tr>
</table>
<h2>Education and training</h2>
<table>
<tr><td>1994 – 1998</td><td>BSc Logistics, Northbrook University of Applied Sciences</td></tr>
<tr><td>2012</td><td>Certified Supply Chain Professional (CSCP)</td></tr>
</table>
<h2>Languages</h2>
<table>
<tr><td></td><td>Listening</td><td>Speaking</td><td>Writing</td></tr>
<tr><td>Dutch</td><td colspan="3">Mother tongue</td></tr>
<tr><td>English</td><td>C1</td><td>C1</td><td>B2</td></tr>
<tr><td>German</td><td>B1</td><td>A2</td><td>A2</td></tr>
</table>
""",
    expected=expect(
        candidate_name="Pieter van Dijk",
        location="Keizersgracht 210, 1016 DZ Amsterdam, Netherlands",
        phone="+31 6 5555 0104", email="pieter.vandijk@example.com", languages="Dutch (native), English (C1), German (B1)",
        current_position_title="Head of Logistics", current_company="Valdoro Vineyard & Winery",
        education=[item("1994–1998", "BSc Logistics, Northbrook University of Applied Sciences")],
        courses=[item("2012", "Certified Supply Chain Professional (CSCP)")],
        career=[
            company("2015–present", "Valdoro Vineyard & Winery", None,
                    role("2015–present", "Head of Logistics", "Runs three warehouses and a fleet of 80 trucks.")),
            company("2009–2015", "Meridian Importers", None, role("2009–2015", "Transport Planner")),
        ],
    ),
)


def _years(period: str) -> str:
    """As the report writes it, without the spaces of the CV."""
    return period.replace(" – ", "–")


# ------------------------------------------------------------------------------- 05
_FILLER = "Additional responsibilities included budgeting, hiring and supplier management."
_long_jobs = [
    ("2021 – present", "Calla Healthcare", "Hospital group with 14 sites.", "Chief Operating Officer",
     "Reports to the CEO; responsible for 6,500 staff. Opened two new surgical centres."),
    ("2017 – 2021", "Tidewell Energy", "Regional energy utility.", "Director of Operations",
     "Led the smart-meter roll-out to 1.2 million homes."),
    ("2014 – 2017", "Skerry Airlines", None, "Head of Ground Operations",
     "Ran ground handling at four airports."),
    ("2011 – 2014", "Marlow Travel", None, "Operations Manager", "Merged two call centres."),
    ("2008 – 2011", "Harrow Couriers", None, "Process Improvement Lead", None),
    ("2005 – 2008", "Van Hollen Ltd", None, "Business Analyst", None),
    ("2003 – 2005", "Halden Labs", None, "Research Assistant", None),
]
case(
    id="c05_long_multipage",
    difficulty="Three pages, seven employers, a repeated page header, publications and awards.",
    header="Curriculum Vitae — Grace Whitfield — Confidential",
    html="""
<h1>Grace Whitfield</h1>
<p>22 Elm Road, Cambridge CB2 1XX, UK · Mobile +44 7700 900 105 · grace.whitfield@example.com</p>
<h2>Profile</h2>
<p>""" + "Operations executive with twenty years in healthcare, energy and aviation. " * 6 + """</p>
<h2>Career</h2>
""" + "".join(
        f"<h3>{c} ({p})</h3>" + (f"<p class='muted'>{a}</p>" if a else "")
        + f"<p><b>{t}</b></p>" + (f"<p>{d}</p>" if d else "")
        + "<p>" + "Additional responsibilities included budgeting, hiring and supplier management. " * 4 + "</p>"
        for p, c, a, t, d in _long_jobs) + """
<h2>Board and advisory roles</h2>
<p>2019 – present: Non-Executive Director, Healthcare Operations Society</p>
<h2>Education</h2>
<p>1999 – 2003: MEng Engineering Science, Cambridge Institute of Technology</p>
<h2>Professional development</h2>
<p>2016: Advanced Management Programme, Eastmoor College</p>
<p>2010: Lean Six Sigma Green Belt</p>
<h2>Awards</h2>
<p>2022: Healthcare Operations Leader of the Year</p>
<h2>Publications</h2>
<p>2020: "Scheduling theatres at scale", Journal of Health Operations</p>
<h2>Personal details</h2>
<p>Year of birth: 1981 · Languages: English (native), Spanish (intermediate) · Interests: hill walking, choir</p>
""",
    expected=expect(
        candidate_name="Grace Whitfield", location="22 Elm Road, Cambridge CB2 1XX, UK",
        phone="+44 7700 900 105", email="grace.whitfield@example.com",
        languages="English (native), Spanish (intermediate)", interests="Hill walking, choir",
        current_position_title="Chief Operating Officer", current_company="Calla Healthcare",
        education=[item("1999–2003", "MEng Engineering Science, Cambridge Institute of Technology")],
        courses=[item("2016", "Advanced Management Programme, Eastmoor College"),
                 item("2010", "Lean Six Sigma Green Belt")],
        boards=[item("2019–present", "Non-Executive Director, Healthcare Operations Society")],
        additional=[item("2022", "Healthcare Operations Leader of the Year"),
               item("2020", "\"Scheduling theatres at scale\", Journal of Health Operations")],
        career=[company(_years(p), c, a,
                        role(_years(p), t, d or _FILLER)) for p, c, a, t, d in _long_jobs],
    ),
    tags=["long"],
)

# ------------------------------------------------------------------------------- 06
case(
    id="c06_scanned",
    difficulty="Scanned CV: an image-only PDF with no text layer.",
    scan=True,
    html="""
<h1>Samuel Adeyemi</h1>
<p>7 Queen Street, Edinburgh EH2 1XX · +44 7700 900 106 · s.adeyemi@example.com</p>
<h2>Experience</h2>
<p><b>2016 – present</b> Institute of Visual Arts — Managing Director</p>
<p>Leads a school with 900 students and 70 staff; doubled enrolment.</p>
<p><b>2009 – 2016</b> Northgate Art School — Head of Admissions</p>
<h2>Education</h2>
<p><b>2003 – 2007</b> BA Fine Art, Edinburgh College of Art</p>
<h2>Other</h2>
<p>Born 1985 · Single · Languages: English, Yoruba</p>
""",
    expected=expect(
        candidate_name="Samuel Adeyemi", location="7 Queen Street, Edinburgh EH2 1XX",
        phone="+44 7700 900 106", email="s.adeyemi@example.com", languages="English, Yoruba",
        current_position_title="Managing Director", current_company="Institute of Visual Arts",
        education=[item("2003–2007", "BA Fine Art, Edinburgh College of Art")],
        career=[
            company("2016–present", "Institute of Visual Arts", None,
                    role("2016–present", "Managing Director",
                         "Leads a school with 900 students and 70 staff; doubled enrolment.")),
            company("2009–2016", "Northgate Art School", None, role("2009–2016", "Head of Admissions")),
        ],
    ),
    tags=["scan"],
)

# ------------------------------------------------------------------------------- 07
case(
    id="c07_promotions_concurrent",
    difficulty="Four positions at one company, including one held in parallel.",
    html="""
<h1>Hannah Schulz</h1>
<p>hannah.schulz@example.com · +49 151 5550 0107 · Munich</p>
<h2>Experience</h2>
<h3>Orrery Corporation, Munich (2009 – present)</h3>
<p class="muted">Industrial automation, 5,000 employees.</p>
<p><b>Chief Financial Officer</b>, 2020 – present. Member of the management board.</p>
<p><b>Interim Head of IT</b>, 2022 – 2023 (in parallel with the CFO role). Led the ERP migration.</p>
<p><b>Head of Controlling</b>, 2014 – 2020.</p>
<p><b>Controller</b>, 2009 – 2014.</p>
<h3>Ashgrove Bank, Frankfurt (2006 – 2009)</h3>
<p><b>Credit Analyst</b></p>
<h2>Education</h2>
<p>Diplom-Kaufmann, Munich School of Management (2001 – 2006)</p>
""",
    expected=expect(
        candidate_name="Hannah Schulz", location="Munich", phone="+49 151 5550 0107",
        email="hannah.schulz@example.com",
        current_position_title="Chief Financial Officer", current_company="Orrery Corporation",
        education=[item("2001–2006", "Diplom-Kaufmann, Munich School of Management")],
        career=[
            company("2009–present", "Orrery Corporation", "Industrial automation, 5,000 employees.",
                    role("2020–present", "Chief Financial Officer", "Member of the management board."),
                    role("2022–2023", "Interim Head of IT",
                         "In parallel with the CFO role. Led the ERP migration."),
                    role("2014–2020", "Head of Controlling"),
                    role("2009–2014", "Controller")),
            company("2006–2009", "Ashgrove Bank", None, role("2006–2009", "Credit Analyst")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 08
case(
    id="c08_roles_without_dates",
    difficulty="Roles at a company listed without their own dates; they must not get invented ones.",
    html="""
<h1>Oliver Grant</h1>
<p>+44 7700 900 108 · oliver.grant@example.com · Leeds</p>
<h2>Experience</h2>
<p><b>Norvane Trading</b>, Leeds, 2012 – 2023</p>
<p>Roles held: Buyer → Senior Buyer → Category Manager</p>
<p>Grew the fresh-produce category by 40%.</p>
<p><b>Greenlane Retail</b>, York, 2008 – 2012 — Assistant Buyer</p>
<h2>Education</h2><p>BA Business Studies, University of Northbrook, 2005 – 2008</p>
""",
    expected=expect(
        candidate_name="Oliver Grant", location="Leeds", phone="+44 7700 900 108",
        email="oliver.grant@example.com",
        current_position_title="Category Manager", current_company="Norvane Trading",
        education=[item("2005–2008", "BA Business Studies, University of Northbrook")],
        career=[
            company("2012–2023", "Norvane Trading", None,
                    role(None, "Buyer"), role(None, "Senior Buyer"),
                    role(None, "Category Manager", "Grew the fresh-produce category by 40%.")),
            company("2008–2012", "Greenlane Retail", None, role("2008–2012", "Assistant Buyer")),
        ],
    ),
    tags=["no-invention"],
)

# ------------------------------------------------------------------------------- 09
case(
    id="c09_odd_dates",
    difficulty="Unusual date formats: quarters, academic years, seasons, 'since', 'class of'.",
    html="""
<h1>Priyanka Desai</h1>
<p>priyanka.desai@example.com · +44 7700 900 109</p>
<h2>Experience</h2>
<p><b>Since March 2021</b> — Head of Product, Quillon</p>
<p><b>Q3 2015 – Q1 2021</b> — Product Manager, Tessel Inc.</p>
<p><b>Summer 2009</b> — Intern, Contoso Ltd</p>
<h2>Education</h2>
<p>MBA, Eastmoor College — 2014/15</p>
<p>BSc Mathematics, University of Northbrook — Class of 2009</p>
""",
    expected=expect(
        candidate_name="Priyanka Desai", phone="+44 7700 900 109",
        email="priyanka.desai@example.com",
        current_position_title="Head of Product", current_company="Quillon",
        education=[item("2014–2015", "MBA, Eastmoor College"),
                   item("2009", "BSc Mathematics, University of Northbrook")],
        career=[
            company("2021–present", "Quillon", None, role("2021–present", "Head of Product")),
            company("2015–2021", "Tessel Inc.", None, role("2015–2021", "Product Manager")),
            company("2009", "Contoso Ltd", None, role("2009", "Intern")),
        ],
    ),
    tags=["dates"],
)

# ------------------------------------------------------------------------------- 10
case(
    id="c10_minimal",
    difficulty="Almost empty CV: nothing may be filled in that the CV does not say.",
    html="""
<h1>Tom Becker</h1>
<p>tom.becker@example.com</p>
<h2>Work</h2>
<p>Sales Manager at Paper Kite Toys (2019 – present)</p>
""",
    expected=expect(
        candidate_name="Tom Becker", email="tom.becker@example.com",
        current_position_title="Sales Manager", current_company="Paper Kite Toys",
        career=[company("2019–present", "Paper Kite Toys", None, role("2019–present", "Sales Manager"))],
    ),
    tags=["no-invention"],
)

# ------------------------------------------------------------------------------- 11
case(
    id="c11_boards_in_experience",
    difficulty="Board and trustee roles listed inside the experience section.",
    html="""
<h1>Elena Rossi</h1>
<p>Via Roma 12, 20121 Milano, Italy · +39 333 555 0111 · elena.rossi@example.com</p>
<h2>Experience</h2>
<p><b>2018 – present</b> Chief Executive Officer, Van Hollen Ltd — fashion retailer with 120 stores.</p>
<p><b>2021 – present</b> Non-Executive Director, Calla Healthcare (board seat)</p>
<p><b>2016 – present</b> Trustee and Treasurer, Milano Children's Charity (voluntary)</p>
<p><b>2010 – 2018</b> Commercial Director, Meridian Importers</p>
<h2>Education</h2>
<p>2003 – 2008 Laurea in Economics, University of Milano</p>
""",
    expected=expect(
        candidate_name="Elena Rossi", location="Via Roma 12, 20121 Milano, Italy",
        phone="+39 333 555 0111", email="elena.rossi@example.com",
        current_position_title="Chief Executive Officer", current_company="Van Hollen Ltd",
        education=[item("2003–2008", "Laurea in Economics, University of Milano")],
        boards=[item("2021–present", "Non-Executive Director, Calla Healthcare"),
                           item("2016–present", "Trustee and Treasurer, Milano Children's Charity")],
        career=[
            company("2018–present", "Van Hollen Ltd", "Fashion retailer with 120 stores.",
                    role("2018–present", "Chief Executive Officer")),
            company("2010–2018", "Meridian Importers", None,
                    role("2010–2018", "Commercial Director")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 12
case(
    id="c12_mixed_education",
    difficulty="Degrees, certifications and short courses mixed in one section.",
    html="""
<h1>James Whitmore</h1>
<p>+44 7700 900 112 · james.whitmore@example.com · London</p>
<h2>Education & certifications</h2>
<p>2019 — Chartered Financial Analyst (CFA) charter</p>
<p>2015 – 2017 — Executive MBA, Eastmoor College</p>
<p>2014 — Project Management Professional (PMP)</p>
<p>2008 – 2011 — BSc Accounting, University of Northbrook</p>
<p>2010 — Excel modelling short course, Institute of Visual Arts</p>
<h2>Experience</h2>
<p><b>Ninth Street Coffee</b> — Head of Finance (2017 – present)</p>
<p><b>Halden Labs</b> — Financial Analyst (2011 – 2017)</p>
""",
    expected=expect(
        candidate_name="James Whitmore", location="London", phone="+44 7700 900 112",
        email="james.whitmore@example.com",
        current_position_title="Head of Finance", current_company="Ninth Street Coffee",
        education=[item("2015–2017", "Executive MBA, Eastmoor College"),
                   item("2008–2011", "BSc Accounting, University of Northbrook")],
        courses=[item("2019", "Chartered Financial Analyst (CFA) charter"),
                 item("2014", "Project Management Professional (PMP)"),
                 item("2010", "Excel modelling short course, Institute of Visual Arts")],
        career=[
            company("2017–present", "Ninth Street Coffee", None, role("2017–present", "Head of Finance")),
            company("2011–2017", "Halden Labs", None, role("2011–2017", "Financial Analyst")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 13
case(
    id="c13_functional_age",
    difficulty="Skills-based CV with one-line employment history and achievements that belong to no job.",
    html="""
<h1>Rachel Nguyen</h1>
<p>rachel.nguyen@example.com · +1 555-0113 · Seattle, WA</p>
<h2>Key skills</h2>
<ul><li>Turnarounds and restructuring</li><li>M&amp;A integration</li><li>Building leadership teams</li></ul>
<h2>Selected achievements</h2>
<ul><li>Returned two loss-making divisions to profit within 18 months.</li></ul>
<h2>Employment history</h2>
<p>Skerry Airlines, Chief Transformation Officer (2020–2024)</p>
<p>Alpenrose Resorts, General Manager (2015–2020)</p>
<p>Whirligig Toys, Operations Manager (2010–2015)</p>
<h2>Personal</h2>
<p>Age: 44 · Two children · Interests: marathon running</p>
""",
    expected=expect(
        candidate_name="Rachel Nguyen", location="Seattle, WA", phone="+1 555-0113",
        email="rachel.nguyen@example.com",
        interests="Marathon running",
        current_position_title="Chief Transformation Officer",
        current_company="Skerry Airlines",
        # A functional CV's achievements belong to no role; "Additional
        # information" is where a reviewer would keep them.
        additional=[item(None, "Returned two loss-making divisions to profit within 18 months.")],
        career=[
            company("2020–2024", "Skerry Airlines", None,
                    role("2020–2024", "Chief Transformation Officer")),
            company("2015–2020", "Alpenrose Resorts", None, role("2015–2020", "General Manager")),
            company("2010–2015", "Whirligig Toys", None, role("2010–2015", "Operations Manager")),
        ],
    ),
    tags=["no-invention"],
)

# ------------------------------------------------------------------------------- 14
case(
    id="c14_unicode_two_phones",
    difficulty="Accents and apostrophes; a home phone and a mobile; birth date as dd.mm.yyyy.",
    html="""
<h1>Zoë Núñez-O'Brien</h1>
<p>Rua de São João 45, 4050-123 Porto, Portugal</p>
<p>Tel. (home): +351 22 555 0114 · Mobile: +351 912 555 014 · zoe.nunez@example.com</p>
<p>Date of birth: 03.04.1981 · Partnered</p>
<h2>Experience</h2>
<p><b>2017 – present</b> Diretora de Operações (Operations Director), Marlow Travel, Porto</p>
<p><b>2010 – 2017</b> Operations Manager, Harrow Couriers, Lisbon</p>
<h2>Education</h2>
<p>2004 – 2009 Mestrado em Engenharia Industrial, Universidade do Porto</p>
<h2>Languages</h2><p>Portuguese (native), Spanish (native), English (C2)</p>
""",
    expected=expect(
        candidate_name="Zoë Núñez-O'Brien", location="Rua de São João 45, 4050-123 Porto, Portugal",
        phone="+351 912 555 014", email="zoe.nunez@example.com", languages="Portuguese (native), Spanish (native), English (C2)",
        current_position_title="Operations Director", current_company="Marlow Travel",
        education=[item("2004–2009", "Mestrado em Engenharia Industrial, Universidade do Porto")],
        career=[
            company("2017–present", "Marlow Travel", None,
                    role("2017–present", "Diretora de Operações (Operations Director)")),
            company("2010–2017", "Harrow Couriers", None,
                    role("2010–2017", "Operations Manager")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 15
case(
    id="c15_narrative",
    difficulty="A CV written as prose: dates and roles are inside sentences.",
    html="""
<h1>Catherine Moreau</h1>
<p>catherine.moreau@example.com · +33 6 55 55 01 15 · Lyon, France</p>
<h2>Biography</h2>
<p>Catherine has been Chief Operating Officer of Stratus Nine since 2019, where she runs
operations across eight countries. Before that she spent six years, from 2013 to 2019, at
Calla Healthcare as Director of Operations, after starting her career in 2006 as a
consultant at Halden Labs, where she stayed until 2013.</p>
<p>She holds an engineering degree from the École Centrale de Lyon (2001–2006) and completed
the Executive Leadership Programme at Eastmoor College in 2018. She is a board member of the
Lyon Chamber of Commerce since 2020. She speaks French and English.</p>
""",
    expected=expect(
        candidate_name="Catherine Moreau", location="Lyon, France", phone="+33 6 55 55 01 15",
        email="catherine.moreau@example.com", languages="French, English",
        current_position_title="Chief Operating Officer", current_company="Stratus Nine",
        education=[item("2001–2006", "Engineering degree, École Centrale de Lyon")],
        courses=[item("2018", "Executive Leadership Programme, Eastmoor College")],
        boards=[item("2020–present", "Board member, Lyon Chamber of Commerce")],
        career=[
            company("2019–present", "Stratus Nine", None,
                    role("2019–present", "Chief Operating Officer",
                         "Runs operations across eight countries.")),
            company("2013–2019", "Calla Healthcare", None,
                    role("2013–2019", "Director of Operations")),
            company("2006–2013", "Halden Labs", None, role("2006–2013", "Consultant")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 16
case(
    id="c16_reference_letter",
    difficulty="A reference letter about a candidate: not a CV, must be rejected.",
    html="""
<p>Meridian Importers · Human Resources</p>
<p>London, 3 October 2026</p>
<h1>Letter of reference</h1>
<p>To whom it may concern,</p>
<p>I am pleased to confirm that Mr Aaron Blake worked at Meridian Importers from 2015 to
2026, most recently as Head of Procurement. During that time he led a team of twelve buyers
and renegotiated our main freight contracts.</p>
<p>We recommend him without reservation.</p>
<p>Yours faithfully,<br/>Susan Clarke, HR Director</p>
""",
    expected=None,
    tags=["not-cv"],
)

# ------------------------------------------------------------------------------- 17
case(
    id="c17_cover_letter_then_cv",
    difficulty="One PDF with a cover letter on page 1 and the CV on page 2: extract the CV.",
    html="""
<p>Dear hiring team,</p>
<p>Please find my CV attached for the Chief Commercial Officer position. I have led sales
teams for fifteen years and would welcome a conversation.</p>
<p>Kind regards,<br/>Noah Fischer</p>
<p style="page-break-after: always;"></p>
<h1 style="page-break-before: always;">Noah Fischer</h1>
<p>Bahnhofstrasse 5, 8001 Zürich, Switzerland · +41 79 555 01 17 · noah.fischer@example.com</p>
<h2>Experience</h2>
<p><b>2018 – present</b> Chief Sales Officer, Valdoro Vineyard &amp; Winery</p>
<p><b>2011 – 2018</b> Head of Sales DACH, Paper Kite Toys</p>
<h2>Education</h2>
<p><b>2004 – 2009</b> MSc Marketing, University of St. Northbrook</p>
<h2>Personal</h2>
<p>Born 1983 · Married · German (native), English (fluent), French (good)</p>
""",
    expected=expect(
        candidate_name="Noah Fischer", location="Bahnhofstrasse 5, 8001 Zürich, Switzerland",
        phone="+41 79 555 01 17", email="noah.fischer@example.com", languages="German (native), English (fluent), French (good)",
        current_position_title="Chief Sales Officer", current_company="Valdoro Vineyard & Winery",
        education=[item("2004–2009", "MSc Marketing, University of St. Northbrook")],
        career=[
            company("2018–present", "Valdoro Vineyard & Winery", None,
                    role("2018–present", "Chief Sales Officer")),
            company("2011–2018", "Paper Kite Toys", None, role("2011–2018", "Head of Sales DACH")),
        ],
    ),
)

# ------------------------------------------------------------------------------- 18
case(
    id="c18_company_one_line_roles",
    difficulty="Company and role on one line, with the company's own description in brackets.",
    html="""
<h1>Ahmed Haddad</h1>
<p>+44 7700 900 118 · ahmed.haddad@example.com · 9 Park Row, Nottingham NG1 6XX</p>
<h2>Career</h2>
<p><b>Head of Supply Chain, Norvane Trading</b> (food importer, 800 staff) · 2019 – present</p>
<p>Reports to the COO. Reduced stock-outs by half.</p>
<p><b>Supply Chain Manager, Contoso Pharmaceuticals</b> · 2013 – 2019</p>
<p><b>Planner, Contoso Pharmaceuticals</b> · 2010 – 2013</p>
<h2>Education</h2>
<p>BEng Mechanical Engineering, Northbrook University · 2006 – 2010</p>
<h2>Personal</h2>
<p>Year of birth 1988 · Single · Arabic (native), English (fluent)</p>
""",
    expected=expect(
        candidate_name="Ahmed Haddad", location="9 Park Row, Nottingham NG1 6XX",
        phone="+44 7700 900 118", email="ahmed.haddad@example.com", languages="Arabic (native), English (fluent)",
        current_position_title="Head of Supply Chain", current_company="Norvane Trading",
        education=[item("2006–2010", "BEng Mechanical Engineering, Northbrook University")],
        career=[
            company("2019–present", "Norvane Trading", "Food importer, 800 staff.",
                    role("2019–present", "Head of Supply Chain",
                         "Reports to the COO. Reduced stock-outs by half.")),
            company("2010–2019", "Contoso Pharmaceuticals", None,
                    role("2013–2019", "Supply Chain Manager"), role("2010–2013", "Planner")),
        ],
    ),
    tags=["nesting"],
)

# ------------------------------------------------------------------------------- 19
case(
    id="c19_current_vs_board",
    difficulty="A current executive role plus current board seats: the current position is the job.",
    html="""
<h1>Sofia Lindgren</h1>
<p>+46 70 555 01 19 · sofia.lindgren@example.com · Stockholm</p>
<h2>Board assignments</h2>
<p>2022 – present: Chair of the Board, Calder Robotics</p>
<p>2020 – present: Board member, Northbrook Foundation</p>
<h2>Executive experience</h2>
<p>2017 – present: CEO, Whirligig Toys Nordic — 1,100 employees in four countries.</p>
<p>2012 – 2017: CFO, Whirligig Toys Nordic</p>
<p>2005 – 2012: Senior Manager, Contoso Consulting</p>
<h2>Education</h2>
<p>2000 – 2005: MSc Business and Economics, Stockholm School of Business</p>
""",
    expected=expect(
        candidate_name="Sofia Lindgren", location="Stockholm", phone="+46 70 555 01 19",
        email="sofia.lindgren@example.com",
        current_position_title="CEO", current_company="Whirligig Toys Nordic",
        education=[item("2000–2005", "MSc Business and Economics, Stockholm School of Business")],
        boards=[item("2022–present", "Chair of the Board, Calder Robotics"),
                           item("2020–present", "Board member, Northbrook Foundation")],
        career=[
            company("2005–2012", "Contoso Consulting", None,
                    role("2005–2012", "Senior Manager")),
        ],
    ),
)
# The Whirligig career entry is added here so the case reads top-down as the CV does.
CASES[-1].expected["career"].insert(0, company(
    "2012–present", "Whirligig Toys Nordic", "1,100 employees in four countries.",
    role("2017–present", "CEO"), role("2012–2017", "CFO")))
