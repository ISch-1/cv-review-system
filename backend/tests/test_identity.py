"""Recognising one person twice, and letters meant for another position."""

from app.identity import (
    DocumentInfo,
    duplicate_groups,
    identity_keys,
    other_position,
    reply_draft,
)


def test_a_letter_is_for_another_position_only_when_it_says_so():
    def letter(role=None, company=None):
        return DocumentInfo(kind="cover_letter", role_mentioned=role, company_mentioned=company)

    assert not other_position(letter(), "Chief Financial Officer", "Tessel Inc.")
    assert not other_position(letter("CFO", "Tessel"), "Chief Financial Officer", "Tessel Inc.")
    assert not other_position(letter("Chief Financial Officer (CFO)"), "Chief Financial Officer",
                              "Tessel Inc.")
    assert other_position(letter("Head of Sales"), "Chief Financial Officer", "Tessel Inc.")
    assert other_position(letter("CFO", "Ashgrove Bank"), "Chief Financial Officer",
                          "Tessel Inc.")


def test_the_reply_is_discreet_about_the_client():
    info = DocumentInfo(kind="other")
    draft = reply_draft(info=info, candidate_name="Ana Ruiz", filename="photo.pdf",
                        job_title="CFO", hiring_company="Tessel Inc.", reviewer="Carl",
                        for_other_position=False)
    assert draft["body"].startswith("Dear Ana,")
    assert "photo.pdf" in draft["body"] and "Tessel" not in draft["body"]


def test_names_match_whatever_the_order_or_accents():
    a = identity_keys("García, Ana", None, [])
    b = identity_keys("Ana Garcia", None, [])
    assert a["name"] == b["name"] == {"ana garcia"}
    assert identity_keys("Ana", None, [])["name"] == set()  # one word is not enough


def test_contact_details_are_found_in_any_template_shape():
    keys = identity_keys("X Y", {"personal": {"Mobile": "+44 (0)7700 900123"},
                                 "notes": "write to Ana.Ruiz@Example.com"}, ["abc"])
    assert keys["email"] == {"ana.ruiz@example.com"}
    assert keys["phone"] == {"700900123"}
    assert keys["file"] == {"abc"}


def test_groups_are_transitive_and_respect_dismissals():
    people = [
        (1, {"email": {"a@x.com"}, "name": set()}),
        (2, {"email": {"a@x.com"}, "name": {"ana ruiz"}}),
        (3, {"email": set(), "name": {"ana ruiz"}}),
        (4, {"email": set(), "name": {"bo chen"}}),
    ]
    (group,) = duplicate_groups(people, set())
    assert group.candidate_ids == [1, 2, 3]
    assert group.reasons == ["the same e-mail address", "the same name"]
    assert duplicate_groups(people, {frozenset((1, 2)), frozenset((2, 3))}) == []
