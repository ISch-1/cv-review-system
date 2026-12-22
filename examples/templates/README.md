# Example templates

Thirteen invented templates, each written in a different way. No real company is meant. To build them
again, with the backend installed: `python examples/templates/make_templates.py`.

| File | What is different about it | What to look at |
|---|---|---|
| `00-standard` | Bracketed placeholders, companies with their positions below | A good first template |
| `01-tessel-tables` | Everything in tables | One table row per job or degree, as many as the CV has |
| `02-contoso-curly-placeholders` | `{{placeholders}}`, and exactly three highlights | The company and role come from the position, not from the CV |
| `03-ashgrove-brackets-and-notes` | Notes for the writer, salary and notice period | The notes disappear; what a CV does not say stays blank |
| `04-spanish` | Labels in Spanish | The fields are recognised in another language |
| `05-standard-v2` | The standard one with a section renamed, one removed and two added | The review compares it with the version in use |
| `06-norvane-deep-nesting` | Company, roles, achievements: three levels | Achievements stay under their role |
| `07-whirligig-content-controls` | Word content controls | "Click or tap here to enter text." is replaced |
| `08-header-footer-assessment` | Data in the header and footer, the rest is a personal assessment | The assessment is left for a person to write |
| `09-not-a-template-letter` | A plain letter | It is rejected: there is nothing to fill in |
| `10-broken-not-really-docx` | A text file named `.docx` | It is refused at upload, without calling the model |
| `11-orrery-landscape-columns` | Landscape page with two columns | The layout is kept |
| `12-quillon-logo-images` | A logo and a picture | The images are kept |
