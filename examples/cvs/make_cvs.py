"""Fictional CVs and other documents to try the system by hand.

Every person, address, phone number and e-mail is invented (phones in ranges reserved for
drama, e-mails at example.com/.org). Run from the repository root:

    python examples/cvs/make_cvs.py

Writes the files next to this script. Needs pymupdf and python-docx (the backend's venv).
"""

from __future__ import annotations

import io
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import docx
import pymupdf
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

OUT = Path(__file__).parent
A4 = pymupdf.paper_rect("a4")


# ---------------------------------------------------------------- content


@dataclass
class Role:
    title: str
    period: str
    bullets: list[str | tuple[str, list[str]]] = field(default_factory=list)


@dataclass
class Job:
    company: str
    period: str
    roles: list[Role]
    about: str = ""


@dataclass
class Cv:
    name: str
    headline: str
    contact: list[str]
    profile: str = ""
    jobs: list[Job] = field(default_factory=list)
    education: list[tuple[str, str]] = field(default_factory=list)
    courses: list[tuple[str, str]] = field(default_factory=list)
    boards: list[tuple[str, str]] = field(default_factory=list)
    other: list[tuple[str, str]] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    interests: str = ""
    personal: list[str] = field(default_factory=list)
    lang: str = "en"


LABELS = {
    "en": {"profile": "Profile", "experience": "Professional Experience", "education": "Education",
               "courses": "Courses and Certifications", "boards": "Board Memberships",
               "other": "Other", "languages": "Languages", "interests": "Interests",
               "personal": "Personal Details", "contact": "Contact"},
    "es": {"profile": "Perfil", "experience": "Experiencia Profesional", "education": "Formación",
               "courses": "Cursos y Certificaciones", "boards": "Consejos y Cargos",
               "other": "Otros", "languages": "Idiomas", "interests": "Intereses",
               "personal": "Datos Personales", "contact": "Contacto"},
    "de": {"profile": "Profil", "experience": "Berufserfahrung", "education": "Ausbildung",
               "courses": "Weiterbildung", "boards": "Mandate und Ehrenämter",
               "other": "Sonstiges", "languages": "Sprachen", "interests": "Interessen",
               "personal": "Persönliche Daten", "contact": "Kontakt"},
}

MARTA = Cv(
    name="Marta Kowalczyk",
    headline="Group Finance Director",
    contact=["27 Elm Grove, London E3 5XX, United Kingdom", "+44 7700 900123",
             "marta.kowalczyk@example.com"],
    profile="Finance leader with eighteen years in consumer goods and distribution, the last "
            "ten in group roles. Led two refinancings and the finance integration of three "
            "acquisitions. Builds small, strong teams and clear reporting for boards.",
    jobs=[
        Job("Meridian Importers plc", "2015 – present",
            about="Listed distributor of household goods, £1.2bn revenue, 4,000 employees.",
            roles=[
                Role("Group Finance Director", "2019 – present", [
                    "Reports to the CEO; member of the executive committee; team of 45.",
                    "Led the £300m refinancing in 2022, cutting interest cost by 1.1 points.",
                    "Integrated the finance functions of three acquisitions within a year each.",
                ]),
                Role("Head of FP&A", "2015 – 2019", [
                    "Rebuilt budgeting and monthly forecasting; forecast error down from 9% to 3%.",
                    "Introduced rolling twelve-month forecasts for the board.",
                ]),
            ]),
        Job("Tessel Inc.", "2010 – 2015", roles=[
            Role("Finance Manager, UK & Ireland", "2010 – 2015", [
                "Responsible for statutory accounts, tax and treasury of four entities.",
            ]),
        ]),
        Job("Halden Labs LLP", "2004 – 2010", roles=[
            Role("Senior Auditor", "2004 – 2010", [
                "Audits of retail and logistics clients; led teams of up to six.",
            ]),
        ]),
    ],
    education=[("2003 – 2004", "MSc Finance, Ridgeview Business School"),
               ("1998 – 2003", "MA Economics, University of Kraków")],
    courses=[("2008", "ACCA, Association of Chartered Certified Accountants"),
             ("2017", "Executive Programme in Strategic Finance, Ridgeview Business School")],
    boards=[("2018 – present", "Treasurer, Polish Professionals Network London")],
    languages=["Polish (native)", "English (C2)", "German (B1)"],
    interests="Sailing, choir singing, long-distance running",
    personal=["Born 1979", "Married, two children"],
)

# The same person a year later: different file, layout and name order; same e-mail.
MARTA_2026 = Cv(
    name="KOWALCZYK Marta",
    headline="Chief Financial Officer",
    contact=MARTA.contact,
    profile="CFO of a listed distributor. Eighteen years in finance, ten in group roles: "
            "refinancing, acquisitions, investor relations.",
    jobs=[
        Job("Meridian Importers plc", "2015 – present",
            about="Listed distributor of household goods, £1.3bn revenue.",
            roles=[
                Role("Chief Financial Officer", "2025 – present", [
                    "Board member; leads finance, IT and investor relations; team of 60.",
                ]),
                Role("Group Finance Director", "2019 – 2025", [
                    "Led the £300m refinancing in 2022.",
                    "Integrated the finance functions of three acquisitions.",
                ]),
                Role("Head of FP&A", "2015 – 2019", ["Rebuilt budgeting and forecasting."]),
            ]),
        Job("Tessel Inc.", "2010 – 2015", roles=[Role("Finance Manager, UK & Ireland",
                                                       "2010 – 2015")]),
        Job("Halden Labs LLP", "2004 – 2010", roles=[Role("Senior Auditor", "2004 – 2010")]),
    ],
    education=MARTA.education,
    courses=MARTA.courses,
    languages=MARTA.languages,
    personal=["Born 1979"],
)

WEBER_DE = Cv(
    lang="de",
    name="Daniel Weber",
    headline="Geschäftsführer Operations",
    contact=["Kastanienallee 12, 10435 Berlin", "+49 30 23125 501",
             "d.weber@example.de"],
    profile="Operations-Manager mit 25 Jahren Erfahrung in Produktion und Logistik, davon zwölf "
            "Jahre in der Geschäftsführung mittelständischer Industrieunternehmen.",
    jobs=[
        Job("Whirligig Toys GmbH, Nürnberg", "01/2016 – heute",
            about="Hersteller von Holzspielzeug, 850 Mitarbeitende, 140 Mio. EUR Umsatz.",
            roles=[
                Role("Geschäftsführer Operations", "01/2016 – heute", [
                    "Verantwortung für zwei Werke, Einkauf und Logistik; 600 Mitarbeitende.",
                    "Einführung von Lean Management; Liefertreue von 82 % auf 97 % gesteigert.",
                ]),
            ]),
        Job("Larkfield Outdoor AG, Stuttgart", "03/2004 – 12/2015", roles=[
            Role("Werkleiter", "07/2010 – 12/2015", [
                "Leitung des Werks Esslingen mit 380 Mitarbeitenden.",
            ]),
            Role("Leiter Produktionsplanung", "03/2004 – 06/2010", [
                "Aufbau der zentralen Produktionsplanung für drei Standorte.",
            ]),
        ]),
        Job("Contoso Maschinenbau GmbH", "09/1999 – 02/2004", roles=[
            Role("Projektingenieur", "09/1999 – 02/2004"),
        ]),
    ],
    education=[("1993 – 1999", "Diplom-Ingenieur Maschinenbau, Technische Hochschule Aachen")],
    courses=[("2012", "Lean Six Sigma Black Belt"),
             ("2018", "General Management Program, Ridgeview Business School")],
    languages=["Deutsch (Muttersprache)", "Englisch (verhandlungssicher)",
               "Französisch (Grundkenntnisse)"],
    interests="Bergwandern, Jazz, Jugendfußball (Trainer)",
    personal=["Geboren am 14.03.1975 in Kassel", "Verheiratet, zwei Kinder"],
)

# Same name, different person.
WEBER_UK = Cv(
    name="Daniel Weber",
    headline="IT Director",
    contact=["Manchester, United Kingdom", "+44 7700 900456", "danweber.it@example.org"],
    profile="Technology leader in financial services. Moves core systems to the cloud without "
            "drama and builds engineering teams people want to stay in.",
    jobs=[
        Job("Ashgrove Bank", "2018 – present", roles=[
            Role("IT Director, Retail Banking", "2018 – present", [
                "Leads 140 engineers across Manchester and Lisbon.",
                "Moved the mortgage platform to the cloud; run cost down 35%.",
            ]),
        ]),
        Job("Broadgate Insurance", "2011 – 2018", roles=[
            Role("Head of Engineering", "2015 – 2018"),
            Role("Engineering Manager", "2011 – 2015"),
        ]),
        Job("Skerry Airlines", "2006 – 2011", roles=[Role("Software Engineer",
                                                               "2006 – 2011")]),
    ],
    education=[("2002 – 2006", "BSc Computer Science, University of Leeds")],
    courses=[("2020", "AWS Certified Solutions Architect – Professional")],
    languages=["English (native)", "German (fluent)"],
    interests="Cycling, chess",
)

JAVIER = Cv(
    lang="es",
    name="Javier Ortega Ruiz",
    headline="Director Comercial",
    contact=["Calle de Alcalá 214, 28028 Madrid", "+34 600 000 214",
             "javier.ortega@example.es"],
    profile="Director comercial con quince años en bienes de consumo. Ha abierto mercados en "
            "Portugal y Marruecos y dirigido equipos de hasta 120 personas.",
    jobs=[
        Job("Valdoro Winery España S.L.", "ene. 2016 – actualidad",
            about="Bodega con presencia en 30 países, 210 M€ de facturación.",
            roles=[
                Role("Director Comercial Iberia", "ene. 2019 – actualidad", [
                    "Responsable de ventas, trade marketing y key accounts; equipo de 120 personas.",
                    "Crecimiento de ventas del 38 % en cuatro años.",
                ]),
                Role("Key Account Manager Nacional", "ene. 2016 – dic. 2018", [
                    "Negociación con las cinco principales cadenas de distribución.",
                ]),
            ]),
        Job("Ninth Street Coffee Iberia", "sept. 2009 – dic. 2015", roles=[
            Role("Jefe de Ventas Zona Centro", "sept. 2009 – dic. 2015"),
        ]),
    ],
    education=[("2007 – 2008", "MBA, Escuela de Negocios del Valle"),
               ("2000 – 2005", ("Licenciatura en Administración y Dirección de Empresas, "
                               "Universidad Complutense de Madrid"))],
    courses=[("2021", "Programa de Liderazgo Comercial, Escuela de Negocios del Valle")],
    languages=["Español (nativo)", "Inglés (C1)", "Portugués (B2)"],
    interests="Pádel, cocina, viajes por África",
    personal=["Nacido en 1982", "Casado"],
)

AISHA = Cv(
    name="Aisha Bello",
    headline="Chief Executive Officer",
    contact=["14 Harbour Road, Edinburgh EH6 6QD", "+44 7700 900789",
             "aisha.bello@example.com"],
    profile="CEO and board director with twenty-five years in logistics and travel. Has turned "
            "around two businesses, led one IPO and sits on three boards.",
    jobs=[
        Job("Marlow Travel Group", "2017 – present",
            about="Pan-European tour operator, €2.1bn revenue, 9,000 employees, listed in 2021.",
            roles=[
                Role("Chief Executive Officer", "2019 – present", [
                    "Led the group through the pandemic without layoffs of permanent staff.",
                    "Took the company public in 2021; market value has doubled since.",
                    ("Rebuilt the operating model:", [
                        "closed 120 high-street shops and moved sales online;",
                        "centralised purchasing in Lisbon.",
                    ]),
                ]),
                Role("Chief Operating Officer", "2017 – 2019", [
                    "Responsible for operations in eleven countries.",
                ]),
            ]),
        Job("Paper Kite Logistics Ltd", "2008 – 2017",
            about="Contract logistics provider, £600m revenue.",
            roles=[
                Role("Managing Director, UK", "2013 – 2017", [
                    "Turnaround: from a £14m loss to a £22m profit in three years.",
                ]),
                Role("Director of Operations", "2010 – 2013"),
                Role("Head of Network Planning", "2008 – 2010"),
            ]),
        Job("Skerry Airlines", "2003 – 2008", roles=[
            Role("Head of Ground Operations, Northern Europe", "2005 – 2008"),
            Role("Operations Manager", "2003 – 2005"),
        ]),
        Job("Alpenrose Resorts", "1999 – 2003", roles=[
            Role("Graduate Trainee, then Resort Operations Manager", "1999 – 2003"),
        ]),
    ],
    education=[("2006 – 2008", "Executive MBA, Ridgeview Business School"),
               ("1995 – 1999", "MEng Industrial Engineering, University of Strathclyde")],
    courses=[("2016", "Financial Times Non-Executive Director Diploma"),
             ("2012", "Advanced Management Programme, Lakeshore University")],
    boards=[("2022 – present", "Non-executive director, Fenwick Press plc"),
            ("2020 – present", "Trustee, Scottish Youth Orchestra Foundation"),
            ("2015 – 2021", "Board member, European Tour Operators Association")],
    other=[("2023", "Named one of the 50 most influential women in travel"),
           ("since 2010", "Regular speaker on supply-chain resilience")],
    languages=["English (native)", "Hausa (native)", "French (fluent)", "Portuguese (B2)"],
    interests="Hill walking, cello, mentoring young engineers",
    personal=["Born 1977", "Married"],
)

WEI = Cv(
    name="CHEN Wei",
    headline="Head of Supply Chain, Asia-Pacific",
    contact=["Singapore", "+65 8000 0127", "wei.chen@example.com"],
    profile="Supply-chain leader with fifteen years in electronics manufacturing across "
            "China, Vietnam and Singapore.",
    jobs=[
        Job("Quillon Electronics", "2016 – present", roles=[
            Role("Head of Supply Chain, APAC", "2020 – present", [
                "Moved 40% of production from China to Vietnam in eighteen months.",
                "Inventory down by 21 days with no loss of service level.",
            ]),
            Role("Regional Procurement Manager", "2016 – 2020"),
        ]),
        Job("Halden Labs Asia", "2010 – 2016", roles=[Role("Supply Chain Consultant",
                                                              "2010 – 2016")]),
    ],
    education=[("2006 – 2010", "BEng Industrial Engineering, Lakeshore University")],
    languages=["Mandarin (native)", "English (fluent)", "Vietnamese (basic)"],
    personal=["Born 1987"],
)

LUCIA = Cv(
    lang="es",
    name="Lucía Fernández Gómez",
    headline="Directora de Recursos Humanos",
    contact=["Av. Diagonal 410, 08037 Barcelona", "+34 600 000 410",
             "lucia.fernandez@example.es"],
    profile="Directora de RR. HH. con experiencia en empresas industriales y en integraciones "
            "tras adquisiciones.",
    jobs=[
        Job("Larkfield Outdoor Iberia", "2014 – actualidad", roles=[
            Role("Directora de Recursos Humanos", "2018 – actualidad", [
                "Equipo de 25 personas; 2.300 empleados en cinco plantas.",
                "Negoció dos convenios colectivos sin un día de huelga.",
            ]),
            Role("HR Business Partner", "2014 – 2018"),
        ]),
        Job("Whirligig Toys España", "2008 – 2014", roles=[Role("Técnica de Selección",
                                                               "2008 – 2014")]),
    ],
    education=[("2002 – 2007", "Licenciatura en Psicología, Universitat de Barcelona")],
    courses=[("2016", "Máster en Dirección de Personas, Escuela de Negocios del Valle")],
    languages=["Español (nativo)", "Catalán (nativo)", "Inglés (C1)"],
    interests="Teatro, natación",
    personal=["Nacida en 1984"],
)

# The same person, written without accents, with a personal e-mail and the same mobile.
LUCIA_AGAIN = Cv(
    lang="es",
    name="LUCIA FERNANDEZ",
    headline="HR Director",
    contact=["Barcelona", "+34 600 000 410", "luciafg.personal@example.org"],
    profile="HR director in industrial companies. Updated CV, June 2026.",
    jobs=LUCIA.jobs,
    education=LUCIA.education,
    languages=["Spanish (native)", "Catalan (native)", "English (C1)"],
)

SOFIA = Cv(
    name="Sofia Lindqvist",
    headline="Chief Marketing Officer",
    contact=["Strandvägen 7, 114 56 Stockholm, Sweden", "+46 70 000 07 07",
             "sofia.lindqvist@example.se"],
    profile="Marketing leader who has built three consumer brands from local to international.",
    jobs=[
        Job("Ninth Street Coffee AB", "2018 – present",
            about="Nordic coffee roaster and café chain, 400 cafés in six countries.",
            roles=[Role("Chief Marketing Officer", "2018 – present", [
                ("Brand", ["Relaunched the brand in 2020; awareness from 31% to 64%.",
                           "Moved 60% of the budget to digital channels."]),
                ("Team", ["Built an in-house agency of 18 people."]),
            ])]),
        Job("Institute of Visual Arts", "2012 – 2018", roles=[
            Role("Marketing Director", "2015 – 2018"),
            Role("Brand Manager", "2012 – 2015"),
        ]),
    ],
    education=[("2006 – 2011", "MSc Business and Economics, Stockholm School of Commerce")],
    languages=["Swedish (native)", "English (C2)", "Spanish (B2)"],
    interests="Photography, open-water swimming",
    personal=["Born 1985", "Partner, one child"],
)

KWAME = Cv(
    name="Kwame Mensah",
    headline="Chief Operating Officer",
    contact=["Rua das Flores 88, 1200-195 Lisboa, Portugal", "+351 910 000 088",
             "kwame.mensah@example.com"],
    profile="COO with a background in telecoms and fintech in West Africa and Europe.",
    jobs=[
        Job("Ashgrove Payments", "2019 – present", roles=[
            Role("Chief Operating Officer", "2019 – present", [
                "Runs customer service, risk operations and vendor management; 300 people.",
            ]),
        ]),
        Job("Contoso Telecom Ghana", "2009 – 2019", roles=[
            Role("Director of Network Operations", "2014 – 2019"),
            Role("Operations Manager", "2009 – 2014"),
        ]),
    ],
    education=[("2007 – 2009", "MBA, Lakeshore University"),
               ("2000 – 2004", ("BSc Electrical Engineering, Kwame Nkrumah University of "
                               "Science and Technology"))],
    courses=[("2015", "PMP, Project Management Institute")],
    languages=["English (native)", "Twi (native)", "Portuguese (B2)", "French (B1)"],
    interests="Football, jazz guitar",
    personal=["Date of birth: 2 May 1981", "Nationality: Ghanaian and Portuguese"],
)

MATEO = Cv(
    lang="es",
    name="Mateo Silva Pereyra",
    headline="Gerente General",
    contact=["Av. del Libertador 5000, Buenos Aires, Argentina", "+54 9 11 0000 5000",
             "mateo.silva@example.com.ar"],
    profile="Gerente general con veinte años en consumo masivo en el Cono Sur.",
    jobs=[
        Job("Alpine Foods S.A.", "2015 – actualidad", roles=[
            Role("Gerente General Argentina y Uruguay", "2019 – actualidad", [
                "Facturación de 450 M USD; 1.800 empleados.",
                "Lideró la compra y la integración de una láctea regional.",
            ]),
            Role("Director de Finanzas", "2015 – 2019"),
        ]),
        Job("Valdoro Distribución", "2005 – 2015", roles=[Role("Gerente de Planeamiento",
                                                            "2005 – 2015")]),
    ],
    education=[("1999 – 2004", "Contador Público, Universidad de Buenos Aires")],
    languages=["Español (nativo)", "Inglés (avanzado)", "Portugués (intermedio)"],
    personal=["Nacido en 1980", "Casado, tres hijos"],
)

TOM = Cv(
    name="Tom Hughes",
    headline="Finance Manager",
    contact=["tom.hughes@example.co.uk"],
    jobs=[
        Job("Fenwick Press", "2020 – present", roles=[Role("Finance Manager",
                                                                "2020 – present")]),
        Job("Ninth Street Coffee UK", "2016 – 2020", roles=[Role("Management Accountant",
                                                           "2016 – 2020")]),
    ],
    education=[("2012 – 2015", "BA Accounting and Finance")],
)

RAFAEL = Cv(
    name="Rafael Costa",
    headline="Chief Scientific Officer",
    contact=["Porto, Portugal", "+351 910 000 321", "rafael.costa@example.pt"],
    profile="Research director in pharmaceuticals; 140 publications. The list of "
            "publications follows the CV.",
    jobs=[Job("Halden Labs Pharma", "2012 – present", roles=[
        Role("Chief Scientific Officer", "2018 – present"),
        Role("Head of Discovery", "2012 – 2018"),
    ])],
    education=[("2000 – 2004", "PhD Biochemistry, University of Porto")],
    languages=["Portuguese (native)", "English (fluent)"],
)


# ---------------------------------------------------------------- PDF


def _bullets_html(items) -> str:
    out = []
    for b in items:
        if isinstance(b, tuple):
            out.append(f"<li>{b[0]}<ul>{''.join(f'<li>{x}</li>' for x in b[1])}</ul></li>")
        else:
            out.append(f"<li>{b}</li>")
    return f"<ul>{''.join(out)}</ul>" if out else ""


def _dated(items) -> str:
    return "".join(f"<p><b>{p}</b> &nbsp; {d}</p>" for p, d in items)


def main_html(cv: Cv, *, with_header: bool = True) -> str:
    L = LABELS[cv.lang]
    h = []
    if with_header:
        h.append(f"<h1>{cv.name}</h1><p class='head'>{cv.headline}</p>")
        h.append(f"<p class='contact'>{' · '.join(cv.contact)}</p>")
    if cv.profile:
        h.append(f"<h2>{L['profile']}</h2><p>{cv.profile}</p>")
    if cv.jobs:
        h.append(f"<h2>{L['experience']}</h2>")
        for j in cv.jobs:
            h.append(f"<h3>{j.company} <span class='per'>{j.period}</span></h3>")
            if j.about:
                h.append(f"<p class='about'>{j.about}</p>")
            for r in j.roles:
                h.append(f"<p class='role'><i>{r.title}</i>, {r.period}</p>")
                h.append(_bullets_html(r.bullets))
    for key, items in (("education", cv.education), ("courses", cv.courses),
                       ("boards", cv.boards), ("other", cv.other)):
        if items:
            h.append(f"<h2>{L[key]}</h2>{_dated(items)}")
    if with_header:
        if cv.languages:
            h.append(f"<h2>{L['languages']}</h2><p>{', '.join(cv.languages)}</p>")
        if cv.interests:
            h.append(f"<h2>{L['interests']}</h2><p>{cv.interests}</p>")
        if cv.personal:
            h.append(f"<h2>{L['personal']}</h2><p>{'<br/>'.join(cv.personal)}</p>")
    return "".join(h)


def side_html(cv: Cv) -> str:
    L = LABELS[cv.lang]
    h = [f"<h1>{cv.name}</h1><p class='head'>{cv.headline}</p>",
         f"<h2>{L['contact']}</h2><p>{'<br/>'.join(cv.contact)}</p>"]
    if cv.languages:
        h.append(f"<h2>{L['languages']}</h2><p>{'<br/>'.join(cv.languages)}</p>")
    if cv.personal:
        h.append(f"<h2>{L['personal']}</h2><p>{'<br/>'.join(cv.personal)}</p>")
    if cv.interests:
        h.append(f"<h2>{L['interests']}</h2><p>{cv.interests}</p>")
    return "".join(h)


CSS = {
    "classic": """
        body { font-family: serif; font-size: 10.5pt; line-height: 1.3; }
        h1 { font-size: 22pt; margin: 0; color: #222; }
        .head { font-size: 12pt; color: #555; margin: 2pt 0; }
        .contact { font-size: 9.5pt; color: #444; margin-bottom: 10pt; }
        h2 { font-size: 11pt; text-transform: uppercase; color: #8a1c1c;
             margin: 12pt 0 4pt 0; border-bottom: 1px solid #8a1c1c; }
        h3 { font-size: 10.5pt; margin: 8pt 0 1pt 0; }
        .per { font-weight: normal; color: #666; }
        .about { color: #666; font-size: 9.5pt; margin: 0; }
        .role { margin: 3pt 0 1pt 0; }
        p { margin: 2pt 0; } ul { margin: 0 0 2pt 0; }
    """,
    "modern": """
        body { font-family: sans-serif; font-size: 9.5pt; line-height: 1.35; color: #222; }
        h1 { font-size: 18pt; margin: 0; color: #0b5d6b; }
        .head { font-size: 10.5pt; color: #0b5d6b; margin: 2pt 0 10pt 0; }
        h2 { font-size: 9pt; letter-spacing: 1pt; text-transform: uppercase; color: #0b5d6b;
             margin: 12pt 0 3pt 0; }
        h3 { font-size: 10pt; margin: 7pt 0 1pt 0; }
        .per { font-weight: normal; color: #777; font-size: 9pt; }
        .about { color: #777; font-size: 9pt; margin: 0; }
        .role { margin: 2pt 0 1pt 0; }
        p { margin: 2pt 0; } ul { margin: 0 0 2pt 0; }
    """,
}


def _flow(writer: pymupdf.DocumentWriter, story: pymupdf.Story, rect: pymupdf.Rect,
          first_extra=None) -> None:
    more, first = 1, True
    while more:
        dev = writer.begin_page(A4)
        if first and first_extra:
            first_extra(dev)
        more, _ = story.place(rect)
        story.draw(dev)
        writer.end_page()
        first = False


def classic_bytes(cv: Cv, extra_html: str = "") -> bytes:
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    story = pymupdf.Story(html=main_html(cv) + extra_html, user_css=CSS["classic"])
    _flow(writer, story, A4 + (60, 55, -60, -55))
    writer.close()
    return buf.getvalue()


def pdf_classic(cv: Cv, path: Path, extra_html: str = "") -> None:
    path.write_bytes(classic_bytes(cv, extra_html))


def pdf_two_columns(cv: Cv, path: Path) -> None:
    """Sidebar with contact, languages and personal details; the career on the right."""
    side_w = 190
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    side = pymupdf.Story(html=side_html(cv), user_css=CSS["modern"])
    main = pymupdf.Story(html=main_html(cv, with_header=False), user_css=CSS["modern"])

    def draw_side(dev):
        side.place(pymupdf.Rect(25, 45, side_w - 18, A4.height - 40))
        side.draw(dev)

    _flow(writer, main, pymupdf.Rect(side_w + 22, 45, A4.width - 40, A4.height - 45),
          draw_side)
    writer.close()
    doc = pymupdf.open("pdf", buf.getvalue())
    doc[0].draw_rect(pymupdf.Rect(0, 0, side_w, A4.height), color=None,
                     fill=(0.90, 0.95, 0.955), overlay=False)
    doc.save(path, garbage=3, deflate=True)
    doc.close()


def pdf_letter(path: Path, sender: list[str], body: list[str]) -> None:
    html = "<p>" + "<br/>".join(sender) + "</p><p>&nbsp;</p>" + "".join(
        f"<p>{x}</p>" for x in body)
    css = "body{font-family:serif;font-size:11pt;line-height:1.45} p{margin:0 0 8pt 0}"
    writer = pymupdf.DocumentWriter(str(path))
    _flow(writer, pymupdf.Story(html=html, user_css=css), A4 + (70, 70, -70, -70))
    writer.close()


def pdf_scanned(cv: Cv, path: Path) -> None:
    """A photo-copy: pages as images, no text layer."""
    src = pymupdf.open("pdf", classic_bytes(cv))
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=110, colorspace=pymupdf.csGRAY)
        new = out.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, stream=pix.tobytes("jpeg", jpg_quality=70))
    out.save(path, garbage=3, deflate=True)
    src.close()
    out.close()


def pdf_protected(cv: Cv, path: Path) -> None:
    doc = pymupdf.open("pdf", classic_bytes(cv))
    doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="example",
             owner_pw="example-owner")
    doc.close()


def publications(n: int) -> str:
    topics = ["kinase inhibitors", "protein folding", "antibody design", "drug delivery",
              "metabolic pathways", "biomarkers", "clinical pharmacology"]
    rows = [f"<p>{i}. Costa R., et al. ({2000 + i % 25}). New findings on "
            f"{topics[i % len(topics)]}, part {i}. <i>Journal of Example Studies</i> "
            f"{10 + i % 30}: {100 + i}–{110 + i}.</p>" for i in range(1, n + 1)]
    return "<h2>Publications</h2>" + "".join(rows)


# ---------------------------------------------------------------- DOCX


def _doc(font: str) -> docx.Document:
    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name = font
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    for s in d.sections:
        s.left_margin = s.right_margin = Cm(2.2)
        s.top_margin = s.bottom_margin = Cm(2)
    return d


def _p(d, text="", *, bold=False, italic=False, size=None, color=None, style=None,
       space_after=2):
    p = d.add_paragraph(style=style)
    if text:
        r = p.add_run(text)
        r.bold, r.italic = bold, italic
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
    p.paragraph_format.space_after = Pt(space_after)
    return p


def _rule(p, color="2E5597"):
    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", color)):
        b.set(qn(k), v)
    bdr.append(b)
    pPr.append(bdr)


def docx_classic(cv: Cv, path: Path) -> None:
    """A CV as people write it in Word: headings, tab-aligned dates, nested bullets."""
    L = LABELS[cv.lang]
    d = _doc("Calibri")
    _p(d, cv.name, bold=True, size=22, color="1F2937", space_after=0)
    _p(d, cv.headline, size=13, color="2E5597")
    _p(d, " | ".join(cv.contact), size=9.5, color="4B5563", space_after=8)

    def head(t):
        p = _p(d, t.upper(), bold=True, size=11, color="2E5597", space_after=4)
        p.paragraph_format.space_before = Pt(10)
        _rule(p)

    def dated_line(left, right, bold=True):
        p = d.add_paragraph()
        p.paragraph_format.tab_stops.add_tab_stop(Cm(16.5), WD_TAB_ALIGNMENT.RIGHT)
        r = p.add_run(left)
        r.bold = bold
        p.add_run("\t" + right).font.color.rgb = RGBColor.from_string("6B7280")
        p.paragraph_format.space_after = Pt(1)
        return p

    if cv.profile:
        head(L["profile"])
        _p(d, cv.profile)
    head(L["experience"])
    for j in cv.jobs:
        dated_line(j.company, j.period).paragraph_format.space_before = Pt(6)
        if j.about:
            _p(d, j.about, italic=True, size=9.5, color="6B7280")
        for r in j.roles:
            dated_line(r.title, r.period, bold=False).runs[0].italic = True
            for b in r.bullets:
                if isinstance(b, tuple):
                    _p(d, b[0], style="List Bullet", space_after=0)
                    for x in b[1]:
                        _p(d, x, style="List Bullet 2", space_after=0)
                else:
                    _p(d, b, style="List Bullet", space_after=0)
    for key, items in (("education", cv.education), ("courses", cv.courses),
                       ("boards", cv.boards), ("other", cv.other)):
        if items:
            head(L[key])
            for per, desc in items:
                dated_line(desc, per, bold=False)
    if cv.languages:
        head(L["languages"])
        _p(d, ", ".join(cv.languages))
    if cv.interests:
        head(L["interests"])
        _p(d, cv.interests)
    if cv.personal:
        head(L["personal"])
        for x in cv.personal:
            _p(d, x)
    d.save(path)


def docx_table(cv: Cv, path: Path) -> None:
    """Europass-like: every section is a row of a two-column table."""
    L = LABELS[cv.lang]
    d = _doc("Arial")
    t = d.add_table(rows=0, cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER

    def row(label, lines, *, big=False):
        cells = t.add_row().cells
        cells[0].width, cells[1].width = Cm(4.5), Cm(12)
        lp = cells[0].paragraphs[0]
        r = lp.add_run(label)
        r.font.size, r.font.color.rgb = Pt(9), RGBColor.from_string("0E4194")
        first = True
        for line in lines:
            p = cells[1].paragraphs[0] if first else cells[1].add_paragraph()
            first = False
            text, bold = (line, False) if isinstance(line, str) else line
            rr = p.add_run(text)
            rr.bold = bold
            if big:
                rr.font.size = Pt(16)
            p.paragraph_format.space_after = Pt(1)

    row("", [(cv.name, True)], big=True)
    row(L["personal"], cv.contact + cv.personal)
    row("Desired position", [cv.headline])
    for j in cv.jobs:
        lines = [(j.company, True)]
        for r in j.roles:
            lines.append((f"{r.title} ({r.period})", False))
            lines += [f"• {b}" for b in r.bullets if isinstance(b, str)]
        row(f"{L['experience']}\n{j.period}", lines)
    for per, desc in cv.education:
        row(f"{L['education']}\n{per}", [desc])
    for per, desc in cv.courses:
        row(f"{L['courses']}\n{per}", [desc])
    row(L["languages"], cv.languages)
    if cv.interests:
        row(L["interests"], [cv.interests])
    d.add_paragraph()  # Word expects the body to end with a paragraph, not a table
    d.save(path)


# ---------------------------------------------------------------- the set


def main() -> None:
    for f in OUT.iterdir():
        if f.suffix in (".pdf", ".docx"):
            f.unlink()

    pdf_classic(MARTA, OUT / "01-marta-kowalczyk.pdf")
    shutil.copy(OUT / "01-marta-kowalczyk.pdf", OUT / "02-marta-kowalczyk (1).pdf")
    pdf_two_columns(MARTA_2026, OUT / "03-Kowalczyk_Marta_CV_2026.pdf")
    pdf_classic(WEBER_DE, OUT / "04-lebenslauf-daniel-weber.pdf")
    pdf_two_columns(WEBER_UK, OUT / "05-daniel-weber-cv.pdf")
    pdf_classic(JAVIER, OUT / "06-cv-javier-ortega.pdf")
    pdf_classic(AISHA, OUT / "07-aisha-bello-cv.pdf")
    pdf_letter(OUT / "08-aisha-bello-cover-letter.pdf",
               ["Aisha Bello", "14 Harbour Road, Edinburgh EH6 6QD",
                "aisha.bello@example.com", "", "12 December 2026"],
               ["Dear hiring team,",
                ("I am writing to apply for the position of Chief Financial Officer at "
                "Norvane Trading, which your firm is handling."),
                ("Although my current role is chief executive, I began my career in finance "
                "and operations and have led two turnarounds in which the finance function "
                "was central. I believe this mix would be of value to Norvane Trading at "
                "this stage of its growth."),
                ("My CV is attached separately. I would be glad to discuss the role at your "
                "convenience."),
                "Yours sincerely,", "Aisha Bello"])
    pdf_letter(OUT / "09-elena-petrova-letter.pdf",
               ["Elena Petrova", "elena.petrova@example.com", "", "3 December 2026"],
               ["Dear Hiring Manager,",
                ("Please accept this letter as my application for the role of Head of "
                "Marketing at Contoso Retail."),
                ("Over the past twelve years I have led marketing teams in fashion and "
                "home retail, most recently relaunching an e-commerce brand that doubled "
                "its online revenue in two years."),
                "I would welcome the chance to tell you more.",
                "Kind regards,", "Elena Petrova"])
    pdf_letter(OUT / "10-norvane-cfo-job-description.pdf",
               ["NORVANE TRADING", "Job description: Chief Financial Officer"],
               [("<b>About the role.</b> The CFO reports to the CEO and is a member of the "
                "executive board. The role leads finance, treasury, tax and investor "
                "relations for a group with €900m revenue."),
                ("<b>Responsibilities.</b> Financial strategy and planning; capital "
                "structure and refinancing; M&amp;A; risk and controls; a team of 70."),
                ("<b>Profile.</b> Fifteen years in finance, at least five as finance "
                "director or CFO in distribution or consumer goods. Fluent English; "
                "German an advantage."),
                "<b>Location.</b> Hamburg, with regular travel."])
    pdf_scanned(WEI, OUT / "11-scan-chen-wei.pdf")
    pdf_classic(LUCIA, OUT / "12-lucia-fernandez.pdf")
    pdf_two_columns(LUCIA_AGAIN, OUT / "13-CV Lucia Fernandez (updated).pdf")
    pdf_classic(TOM, OUT / "14-tom-hughes-minimal.pdf")
    pdf_protected(TOM, OUT / "15-cv-password-protected.pdf")
    pdf_classic(RAFAEL, OUT / "16-rafael-costa-with-publications.pdf",
                extra_html=publications(420))
    (OUT / "17-cv-broken.pdf").write_text("This is a text file named .pdf, not a PDF.\n")
    docx_classic(SOFIA, OUT / "18-sofia-lindqvist-cv.docx")
    docx_table(KWAME, OUT / "19-kwame-mensah-europass.docx")
    docx_classic(MATEO, OUT / "20-cv-mateo-silva.docx")
    docx_classic(MARTA, OUT / "21-marta-kowalczyk-cv.docx")

    for f in sorted(OUT.iterdir()):
        if f.suffix in (".pdf", ".docx"):
            pages = ""
            if f.suffix == ".pdf" and f.name != "17-cv-broken.pdf":
                with pymupdf.open(f) as doc:
                    pages = "locked" if doc.needs_pass else f"{doc.page_count} p."
            print(f"{f.name:48} {f.stat().st_size // 1024:>5} KB  {pages}")


if __name__ == "__main__":
    main()
