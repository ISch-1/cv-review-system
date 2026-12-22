"""Reading CVs uploaded as Word documents, and telling the formats apart."""

import io
import zipfile

import docx
import pymupdf
import pytest
from docx.oxml import parse_xml

from app.ai.cv_file import check_cv, kind_of, load_cv, media_type, word_text
from app.ai.pdf import UnreadableCv

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"')


def save(d: docx.Document) -> bytes:
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def text_box(text: str):
    """A run holding a text box the way Word writes it: once for new readers (mc:Choice)
    and once more for old ones (mc:Fallback)."""
    box = f'<w:txbxContent><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:txbxContent>'
    return parse_xml(f'<w:r {NS}><mc:AlternateContent><mc:Choice Requires="wps">'
                     f'<w:drawing>{box}</w:drawing></mc:Choice>'
                     f'<mc:Fallback><w:pict>{box}</w:pict></mc:Fallback>'
                     f'</mc:AlternateContent></w:r>')


def test_word_text_keeps_reading_order_lists_tables_boxes_and_headers():
    d = docx.Document()
    d.sections[0].header.paragraphs[0].text = "jordan@example.com · +44 7700 900000"
    d.add_paragraph("Jordan Example")
    p = d.add_paragraph("Head of Sales\t2019 – present")
    d.add_paragraph("Grew revenue by 40%", style="List Bullet")
    d.add_paragraph("In three years", style="List Bullet 2")
    dates = d.add_table(rows=1, cols=3)
    for cell, value in zip(dates.rows[0].cells, ["2010–2015", "Alpha Corp", "CFO"], strict=True):
        cell.text = value
    layout = d.add_table(rows=1, cols=2)
    layout.rows[0].cells[0].text = "Languages"
    layout.rows[0].cells[0].add_paragraph("English (native)")
    layout.rows[0].cells[1].text = "Career"
    p._p.append(text_box("Sidebar: Born 1980"))
    deleted = d.add_paragraph()
    deleted._p.append(parse_xml(f'<w:del {NS} w:id="1" w:author="x"><w:r>'
                                f'<w:delText>removed words</w:delText></w:r></w:del>'))

    text = word_text(save(d))

    assert text.index("--- page header ---") < text.index("jordan@example.com")
    assert text.index("jordan@example.com") < text.index("Jordan Example")
    assert "Head of Sales · 2019 – present" in text
    assert "• Grew revenue by 40%\n  • In three years" in text
    assert "2010–2015 | Alpha Corp | CFO" in text
    assert "Languages\nEnglish (native)\nCareer" in text  # a layout table, cell by cell
    assert text.count("Sidebar: Born 1980") == 1  # the text box, not its old-reader copy
    assert text.index("Head of Sales") < text.index("Sidebar") < text.index("Grew revenue")
    assert "removed words" not in text


def test_word_cv_loads_as_text_without_images():
    d = docx.Document()
    d.add_paragraph("Jordan Example")
    cv = load_cv(save(d))
    assert cv.source == "docx" and cv.page_images == [] and "Jordan Example" in cv.text


def test_formats_are_told_apart_by_content_not_name():
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Jordan")
    d = docx.Document()
    d.add_paragraph("Jordan")
    assert kind_of(pdf.tobytes()) == "pdf" and check_cv(pdf.tobytes()) == "pdf"
    assert kind_of(save(d)) == "docx" and check_cv(save(d)) == "docx"
    assert media_type("cvs/abc.docx").endswith("wordprocessingml.document")
    assert media_type("cvs/abc.pdf") == "application/pdf"


def zipped(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


@pytest.mark.parametrize(("data", "message"), [
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100, "old Word file"),
    (zipped({"xl/workbook.xml": b"<x/>"}), "not a PDF or a Word document"),
    (b"PK\x03\x04 broken", "damaged"),
    (zipped({"word/document.xml": b"not xml"}), "damaged"),
    (b"plain text", "not a PDF or a Word document"),
])
def test_files_that_are_not_usable_cvs_are_refused_with_a_reason(data, message):
    with pytest.raises(UnreadableCv, match=message):
        check_cv(data)


def test_a_word_file_without_text_is_refused():
    with pytest.raises(UnreadableCv, match="no text"):
        check_cv(save(docx.Document()))
