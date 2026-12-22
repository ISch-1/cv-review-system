import json
from pathlib import Path

import pytest

from app.docx_engine import TemplateSpec
from evals.template_factory import TEMPLATES

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def template_bytes():
    return lambda name: TEMPLATES[name]()


@pytest.fixture
def spec_for():
    return lambda name: TemplateSpec.model_validate(
        json.loads((FIXTURES / f"spec_{name}.json").read_text(encoding="utf-8"))
    )


@pytest.fixture
def candidate():
    """Synthetic candidate (not taken from any real or sample CV)."""
    return {
        "candidate_name": "Jordan Example",
        "position_title": "Chief Operating Officer",
        "hiring_company": "Contoso Pharma",
        "report_date": "December 2026",
        "prepared_by": "alex.morgan@example.com",
        "phone": None,
        "second_phone": None,
        "email": "jordan@example.com",
        "location": "1 Sample Street, Springfield",
        "work_permit": None,
        "languages": "English (native), German (fluent)",
        "interests": None,
        "education": [
            {"period": "1998–2003", "description": "M.Sc. Engineering, Example University"},
        ],
        "courses": [
            {"period": "2014", "description": "Lean Six Sigma Black Belt"},
            {"period": "2020", "description": "Leadership Programme, Example School"},
        ],
        "current_position_title": "Head of Operations",
        "current_company": "Alpha Corp",
        "boards": [],
        "additional": [],
        "career": [
            {
                "period": "2011–2019",
                "company": "Beta Traders",
                "company_description": "Food importer.",
                "positions": [
                    {"period": "2011–2015", "title": "Logistics Manager",
                     "description": "Built the planning team."},
                    {"period": "2015–2019", "title": "Logistics Director",
                     "description": "Reported to the CEO.\nCut costs by 10%."},
                ],
            },
            {
                "period": "2019–present",
                "company": "Alpha Corp",
                "company_description": None,
                "positions": [
                    {"period": "2019–present", "title": "Head of Operations",
                     "description": "Leads 140 people."},
                ],
            },
        ],
    }
