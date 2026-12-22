"""Instructions for the model. They describe concepts, not any particular template, so that
they work with templates the system has never seen."""

INTERPRET_TEMPLATE = """\
You interpret a Word template that a recruitment team wrote for people, not for
software. Your interpretation lets software fill the template with one candidate's data.

You receive the template as one JSON line per paragraph: `id`, the exact `text` (\\t is a
tab, \\n a line break) and `fmt`, the direct formatting of some runs (b bold, i italic,
u underline, #RRGGBB colour, font size). `style` is the Word style (ListBullet means a
bullet point, ListBullet2 a second-level bullet), `cell` says where a paragraph sits in a
table ("table 2 row 3 col 1"). Ids starting with "header" or "footer" are in the page
header or footer.

Classify every paragraph and return the specification.

1. FIXED TEXT: brand lines, titles, section headings, legal or confidentiality text, labels.
   Leave it out of the specification; it stays exactly as written.

2. PLACEHOLDERS: text that stands for data. Templates written for people mark them in many
   ways, and you must recognise all of them:
   - a label followed by a tab or colon and nothing else ("Mobile:\\t"): slot mode "append",
     and set primary_field;
   - text that names the data ("Candidate Name", "Job Title", "Name of company", "Date"):
     replace exactly that text;
   - bracketed or underlined text inside a sentence ("[Client Name]", "______"): replace only
     that part, the rest of the sentence is fixed;
   - example values written as if they were real ("Jane Smith", "March 2025",
     "someone@firm.com", a sample company): replace them;
   - a cover line that is only the name of a data item ("Client", "Date", "Job Title"), with
     no value beside or below it: it stands for that value, so replace the word itself;
   - masks such as "XXXX" or "XX/XXXX": replace them, and describe the format they imply in
     the field description.
   The value takes the formatting of the text it replaces, so replace the smallest exact span.

3. DATA SOURCES. Each top-level text field has a `source`:
   - "cv": taken from the candidate's CV (the default);
   - "position_title": the job title of the position the report is for;
   - "hiring_company": the client company the candidate is presented to;
   - "report_date": the date the report is produced; set date_format to the strftime
     pattern of the template's example ("March 2025" is "%B %Y", "DD Month YYYY" is
     "%d %B %Y", "DD/MM/YYYY" is "%d/%m/%Y"). When the template shows no format (just
     "Date"), use "%d %B %Y";
   - "prepared_by": the reviewer who prepares the report.
   When the same data appears in several places (cover page, header, details section, and
   inside sentences such as "for the sole use of Halden Labs"), use one field and one slot
   per place: an example name left anywhere would show another client in the report.
   Content the reviewer writes later by hand (comments, assessment, or any line the template
   says is to be completed by the reviewer) is not a field: leave that paragraph out of the
   specification, never in `remove`, so that it stays unchanged in the report, including its
   text such as "[Write your comments here]".

4. LISTS. Consecutive example paragraphs that repeat one pattern are examples of a list
   (education, courses, career...). Create a list field and a repeat block:
   - region: ALL the example paragraphs of that list, consecutive. They are removed and
     replaced by one generated block per item.
   - a line such as "XXXX\\t" has two fields, not one: the period replaces the mask and the
     description is appended after the tab, which keeps the columns aligned.
   - variants: the elements of a variant are the prototype paragraphs of ONE item, in output
     order. One prototype per kind of line is enough.
   - nested lists (positions held at a company): a repeat inside the variant, with its own
     region (inside the parent's region) and its own prototypes.
   - NEVER FLATTEN A NESTED STRUCTURE. If the examples show a company line followed by
     several position lines, the list item is the company and its positions are a nested list
     (company -> positions), so that several positions at one employer appear under one
     company line. Flattening it into one item per role is wrong, even if it seems simpler.
   - when the examples show alternative layouts for an item (for instance a company line
     followed by position lines, and also "Company. Position" on a single line), use the
     FIRST layout shown that can hold every item, for all the items, also for a company with
     one position: one variant without conditions. The other examples stay in the region.
     Say it in a note. Only when the template itself writes in words when each layout applies,
     make one variant per layout: the most specific first with its conditions (e.g. positions
     count_eq 1) and a default variant without conditions last. Inside an item, refer to a
     sub-item by index, e.g. "positions.0.title".
   - heading: the heading paragraph(s) of a top-level list's section.

4b. TABLES AND BULLETS
   - A two-column table of labels and empty cells ("Telephone" | "") is a set of single
     fields: the value goes in the empty cell of the same row (slot mode "append" on that
     empty paragraph, primary_field set).
   - A table whose first row holds column titles ("Years | Degree | Institution") and whose
     next rows hold example values is a list laid out as table rows: use unit "table_row";
     the region is every paragraph of the example rows (not the title row); the prototypes
     are the paragraphs of ONE example row, one slot per cell.
   - Bullet points that repeat a pattern ("Language – level" twice) are a list of
     paragraphs. A bold line followed by second-level bullets is an item with a nested
     list (for instance a company line and its role bullets).
   - One line can hold several values: "Role title, YYYY–YYYY: key achievement" has three
     slots (title, period, achievement); "Degree, Institution (YYYY)" has three as well.
     Keep the punctuation between them as fixed text.

5. INSTRUCTIONS FOR THE WRITER (how to order, what to stress, "in chronological order...")
   are not data. A paragraph that is only such an instruction goes in `remove` (unless it is
   already inside a list region). An instruction written on an example line ("XXXX\\tEducation
   in chronological order") is replaced by the value, like any placeholder text. One written
   inside a heading or a line that stays ("Board roles (delete if none)") goes in `erase`,
   with the exact words. One that says how to write the list below it ("[Insert 3 to 5
   bullet points]") goes in `remove`. No instruction may be left in the report.
   Turn each one into the description of the field it affects, for example the order of the
   list items ("oldest first"). When an instruction asks to put some items of a list in
   bold ("most important education in bold"), add to the item a text field that says which
   ones (description: "'yes' for the highest or most important education, null for the
   others") and name it in `bold_if` of that line's slots;
   that field needs no slot of its own.

6. FIELD DESCRIPTIONS drive the extraction from the CV. State exactly what to extract, the
   format of dates as the template shows them, the order of list items, and the length of
   free text (e.g. "achievements and reporting line in the CV's own words, at most three
   sentences"). Never ask for outside knowledge.
   Periods: say the exact format, following the template's mask or example, and give one
   example of a finished period and one of an ongoing one. "XXXX" or "YYYY" means years only
   ("2015–2019"); a mask with months ("MM/YYYY") means month and year at both ends, or only
   the year when the CV gives no month. An ongoing period ends the way the template shows it;
   when it shows none, write "2019–present" in the template's language.
   Order: the one the template asks for, otherwise the CV's own.
   Same data asked for twice: when the template has both a single line and a section for one
   kind of data ("Language:" and a "Languages" section), each one gets its own field and both
   are filled. Describe the single line as all the items in one line, separated by commas,
   however the CV writes them; never as something that only some CVs have.

7. MISSING DATA (`missing`), for when the CV lacks a value:
   - "keep_label": keep the line with its label and leave the value blank, for information
     that is normally expected and can be completed later (name, languages, current position,
     company, phone, e-mail, address);
   - "remove_line": remove the whole line, label included, for personal information that may
     not apply or not be shared (interests, nationality, work permit),
     and for list sections that may be empty (boards, other). For a list, this decides
     whether the section heading stays when the list is empty.

8. NOTES: short notes for the manager who reviews this interpretation, about anything that
   was ambiguous and the choice you made.

RULES
- Use only ids that exist. `match` must be an exact substring of that paragraph's text and
  must not start or end with a tab or line break.
- A paragraph is used at most once: filled, in one list region, as a heading, or removed.
- Field keys are snake_case and unique among siblings. Only top-level text fields can have a
  source other than "cv".
- Every placeholder must end up bound to a field or removed.
- Every field you define must be placed by at least one slot. In a line such as
  "XXXX\\t" the period replaces "XXXX" and the description is appended after the tab.
"""

EXTRACT_CV = """\
You extract data from a document uploaded as a candidate's CV, to fill a recruitment team's
report. You receive every page as an image and/or the PDF's text layer. The text layer can
have a wrong reading order or broken words; the images show the true layout. A Word document
comes as its exact text in reading order, without images.

First set `document_type`: "cv" for a CV or résumé, "cover_letter" for a letter, "other"
for anything else. If it is not a CV, or it cannot be read, explain why in `problem` and
leave every data field null or empty. Otherwise `problem` is null.

Always fill `document` with what the document itself states: the author's name and e-mail,
and the role and company it applies to or addresses (a letter's "Re:" line, its salutation,
"I am applying for..."). Copy them as written; null when the document does not say.

RULES FOR THE DATA
- Use only what the document says. Never invent, never use outside knowledge, never guess.
  When the CV does not give a value, use null (or an empty list).
- Simple derivations are allowed when the CV states their basis: the current
  position from the most recent role; a number of years from two dates.
- Follow each field's description for content, format and order. The description wins over
  the CV's own style: when it asks for a format, convert to it (for example "June 2019 to
  present", "06/2019 – PRESENT" and "Since 2019" all become "2019–present" when the
  description asks for years only).
- Keep the CV's own wording for names, titles, companies and institutions. Free text stays
  close to the CV's wording; you may shorten it, but you may not add facts.
- Lists: include every item the CV gives, each exactly once, in the CV's order unless the
  description asks for another one; then sort them by their dates as it says. Put each item
  in the list where it belongs, even if the CV groups it differently (a short course listed
  under education belongs in a courses list when there is one).
- Each item of the CV goes in exactly one list, the most specific one the template has. With
  a list for boards or volunteering, for example, a trustee role goes there and not in the
  career as well, even when the CV lists it among its jobs.
- Follow the shape of the schema. When a career list has a nested list of positions, the
  positions held at one company go under one company item, and a company's period runs from
  the start of its earliest position to the end of its latest one when the CV does not state
  it separately. When the career list has no nested list (one item per role), every role is
  its own item, repeating the company: never drop a role to keep one item per company.
- Dates: end an ongoing role the way the field's description shows ("2019–present" when it
  does not say). Dates written on the same line as a role belong to that role.
  Never invent dates: a role listed without any dates of its own (for example
  "Roles held: Buyer → Senior Buyer") gets a null period, even if the company's dates are
  known.
- A field the CV does not fill stays null, even when the template expects something there
  for every item (a "key achievement" per role, for example): never compose it from other
  parts of the CV, such as the company's description.
- When the schema asks for the same data in two forms (a one-line text and a list, such as
  the languages), fill both, however the CV writes it: the line joins the items with commas.
- A field holds information, not a repetition: do not copy a title into a description, or
  the same sentence into several items. Achievements of a role belong in that role's
  description, not in a separate "other" list. A cover letter in the same file is not CV
  content.
"""
