"""Who a document belongs to, and what to do when it is not a usable CV.

Pure functions, so that they can be tested without the AI:

* `other_position`: does a cover letter talk about a different role or company than the
  position it was uploaded to;
* `reply_draft`: a short message the reviewer can send to ask the person for their CV;
* `identity_keys` and `duplicate_groups`: candidates of one position who are probably the
  same person (same file, same e-mail, same phone number or same name).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

# Words that say nothing about which role or company a text is about.
_STOP = {
    "the", "a", "an", "of", "and", "for", "at", "in", "to", "de", "la", "el", "y",
    "inc", "ltd", "llc", "plc", "gmbh", "sa", "ag", "corp", "corporation", "company", "co",
    "group", "holding", "holdings", "limited", "position", "role",
}
# Common short forms of executive titles, so that "CFO" matches "Chief Financial Officer".
_ACRONYMS = {
    "ceo": "chief executive officer", "cfo": "chief financial officer",
    "coo": "chief operating officer", "cto": "chief technology officer",
    "cio": "chief information officer", "cmo": "chief marketing officer",
    "chro": "chief human resources officer", "cpo": "chief people officer",
    "cso": "chief strategy officer", "md": "managing director", "vp": "vice president",
    "gm": "general manager", "hr": "human resources",
}

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE_KEY = re.compile(r"phone|mobile|tel|cell|contact|móvil|telefono|teléfono", re.I)


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch)).lower()


def _tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    words = re.findall(r"[a-z0-9]+", fold(text))
    out: set[str] = set()
    for w in words:
        out.update(_ACRONYMS.get(w, w).split())
    return out - _STOP


def _same_thing(mentioned: str | None, ours: str | None) -> bool | None:
    """Whether two names of a role (or a company) refer to the same thing; None if unknown."""
    a, b = _tokens(mentioned), _tokens(ours)
    if not a or not b:
        return None
    overlap = len(a & b) / min(len(a), len(b))
    return overlap >= 0.5


@dataclass
class DocumentInfo:
    """What the AI read about a document that is not a CV (all optional)."""

    kind: str  # cover_letter | other
    author_name: str | None = None
    author_email: str | None = None
    role_mentioned: str | None = None
    company_mentioned: str | None = None

    @classmethod
    def from_answer(cls, kind: str, raw: dict[str, Any] | None) -> DocumentInfo:
        raw = raw or {}

        def clean(key: str) -> str | None:
            value = raw.get(key)
            return value.strip()[:300] or None if isinstance(value, str) else None

        email = clean("author_email")
        if email and not EMAIL.fullmatch(email):
            email = None
        return cls(kind=kind, author_name=clean("author_name"), author_email=email,
                   role_mentioned=clean("role_mentioned"),
                   company_mentioned=clean("company_mentioned"))

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def other_position(info: DocumentInfo, job_title: str, hiring_company: str) -> bool:
    """True when the letter clearly names another role or another company."""
    role = _same_thing(info.role_mentioned, job_title)
    company = _same_thing(info.company_mentioned, hiring_company)
    return role is False or company is False


def other_position_text(info: DocumentInfo) -> str:
    what = " at ".join(x for x in (info.role_mentioned, info.company_mentioned) if x)
    return f"It seems to be written for another position ({what})."


def _first_name(name: str | None) -> str | None:
    if not name:
        return None
    return name.split()[0].strip(",.") or None


def reply_draft(*, info: DocumentInfo | None, candidate_name: str | None, filename: str,
                job_title: str, hiring_company: str, reviewer: str,
                for_other_position: bool) -> dict[str, str | None]:
    """A short, discreet message asking for the CV. The hiring company is named only when the
    person's own document named it: a search is often confidential."""
    kind = info.kind if info else "other"
    greeting_name = _first_name((info and info.author_name) or candidate_name)
    names_company = bool(info and _same_thing(info.company_mentioned, hiring_company))
    role = f"the {job_title} position" + (f" with {hiring_company}" if names_company else "")

    lines = [f"Dear {greeting_name}," if greeting_name else "Hello,", ""]
    lines.append(f"Thank you for your interest in {role}.")
    if for_other_position and info:
        what = " at ".join(x for x in (info.role_mentioned, info.company_mentioned) if x)
        lines.append(
            f"The letter we received refers to {what}. If you would like to be considered "
            f"for {role}, could you send us your CV for it? If the letter was meant for "
            "another process, simply let us know.")
    elif kind == "cover_letter":
        lines.append("We have received your cover letter, but to present your application "
                     "we also need your CV. Could you send it to us, ideally as a PDF?")
    else:
        lines.append(f"The document we received ({filename}) does not seem to be a CV. "
                     "Could you send us your CV, ideally as a PDF?")
    lines += ["", "Kind regards,", "", reviewer]
    return {
        "to": info.author_email if info else None,
        "subject": f"Your application: {job_title}",
        "body": "\n".join(lines),
    }


# ------------------------------------------------------------------------- duplicates

def _name_key(name: str | None) -> str | None:
    """Order-insensitive, accent-insensitive name: "García, Ana" == "Ana Garcia"."""
    words = sorted(w for w in re.findall(r"[a-z]+", fold(name or "")) if len(w) > 1)
    return " ".join(words) if len(words) >= 2 else None


def _strings(value: Any, key: str = "") -> list[tuple[str, str]]:
    if isinstance(value, str):
        return [(key, value)]
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _strings(v, str(k))]
    if isinstance(value, list):
        return [p for v in value for p in _strings(v, key)]
    return []


def identity_keys(name: str | None, extracted: dict[str, Any] | None,
                  file_hashes: list[str]) -> dict[str, set[str]]:
    """The values by which two candidates can be recognised as one person, by kind."""
    keys: dict[str, set[str]] = {"file": set(file_hashes), "email": set(), "phone": set(),
                                 "name": set()}
    pairs = _strings(extracted or {})
    for k, v in pairs:
        keys["email"].update(m.lower() for m in EMAIL.findall(v))
        if _PHONE_KEY.search(k):
            digits = re.sub(r"\D", "", v)
            if len(digits) >= 8:
                keys["phone"].add(digits[-9:])
    doc = (extracted or {}).get("document") or {}
    if isinstance(doc, dict) and isinstance(doc.get("author_email"), str):
        keys["email"].add(doc["author_email"].lower())
    if (n := _name_key(name)):
        keys["name"].add(n)
    return keys


REASON_TEXT = {"file": "the same file", "email": "the same e-mail address",
               "phone": "the same phone number", "name": "the same name"}


@dataclass
class DuplicateGroup:
    candidate_ids: list[int]
    reasons: list[str] = field(default_factory=list)


def duplicate_groups(people: list[tuple[int, dict[str, set[str]]]],
                     dismissed: set[frozenset[int]]) -> list[DuplicateGroup]:
    """Candidates linked by any shared key, in groups (A~B and B~C make one group).
    Pairs a user marked as different people are not linked."""
    parent = {cid: cid for cid, _ in people}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    reasons: dict[frozenset[int], set[str]] = {}
    for i, (a, ka) in enumerate(people):
        for b, kb in people[i + 1:]:
            if frozenset((a, b)) in dismissed:
                continue
            shared = {kind for kind in REASON_TEXT if ka.get(kind, set()) & kb.get(kind, set())}
            if shared:
                parent[find(a)] = find(b)
                reasons[frozenset((a, b))] = shared

    groups: dict[int, list[int]] = {}
    for cid, _ in people:
        groups.setdefault(find(cid), []).append(cid)
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue
        kinds = set().union(*(r for pair, r in reasons.items() if pair <= set(members)))
        order = [k for k in REASON_TEXT if k in kinds]
        out.append(DuplicateGroup(sorted(members), [REASON_TEXT[k] for k in order]))
    return out
