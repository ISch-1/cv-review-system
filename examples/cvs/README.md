# Example CVs

Twenty-one invented documents. Every person, address, phone number and e-mail is fictional. To build
them again, with the backend installed: `python examples/cvs/make_cvs.py`.

Create the position **Chief Financial Officer** at **Norvane Trading** first: letters 08 and 09 refer
to it.

| File | What it is | What should happen |
|---|---|---|
| `01-marta-kowalczyk.pdf` | A classic one-page CV | Report ready, with two positions under one company |
| `02-marta-kowalczyk (1).pdf` | An exact copy of 01 | Skipped: already uploaded |
| `03-Kowalczyk_Marta_CV_2026.pdf` | The same person a year later, in two columns | "These two may be the same person" |
| `04-lebenslauf-daniel-weber.pdf` | A CV in German | Report ready, in the CV's own words |
| `05-daniel-weber-cv.pdf` | Another person with the same name as 04 | Possible duplicate, by name only |
| `06-cv-javier-ortega.pdf` | A CV in Spanish, dates such as "ene. 2016 – actualidad" | Dates in the template's format |
| `07-aisha-bello-cv.pdf` | Two pages, board seats, nested bullets | Boards in their own section |
| `08-aisha-bello-cover-letter.pdf` | A cover letter for this position | Needs attention, with a draft reply |
| `09-elena-petrova-letter.pdf` | A letter for another position | Marked as "For another position" |
| `10-norvane-cfo-job-description.pdf` | A job description | Not a CV |
| `11-scan-chen-wei.pdf` | A scan, without text | Read from the image: check it with care |
| `12-lucia-fernandez.pdf` | A CV in Spanish, with accents | Report ready |
| `13-CV Lucia Fernandez (updated).pdf` | The same person, another e-mail, same phone | Possible duplicate, by phone |
| `14-tom-hughes-minimal.pdf` | Almost empty | Blanks, nothing invented |
| `15-cv-password-protected.pdf` | Protected with a password | Refused at upload |
| `16-rafael-costa-with-publications.pdf` | 18 pages | Refused at upload: more than 10 pages |
| `17-cv-broken.pdf` | A text file named `.pdf` | Refused at upload |
| `18-sofia-lindqvist-cv.docx` | A Word CV with nested bullets | Report ready |
| `19-kwame-mensah-europass.docx` | A Word CV built as a table | Report ready |
| `20-cv-mateo-silva.docx` | A Word CV in Spanish | Report ready |
| `21-marta-kowalczyk-cv.docx` | 01 as a Word file | Possible duplicate of 01 |

Only the exact copy and the refused files (02, 15 to 17) cost no call to the model.
