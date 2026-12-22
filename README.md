# CV Review

Upload CVs in any layout and get one Word report per candidate, written in **your own Word
template**. When the template changes, upload the new file and check how it was read: no code to
touch.

![A candidate: the report next to the CV it was made from](docs/images/candidate.png)

The model reads documents and returns data. Plain code fills the Word file. So a report keeps the
template's exact wording and design, and every value can be traced to its CV and template version.

## What it does

- **Reads CVs in PDF or Word**: two columns, tables, scans, several languages. The model gets every
  page as an image, together with the text.
- **Learns a template by reading it**: placeholders such as `[Name]`, `{{name}}` or `XXXX`, sample
  values left in the text, tables, nested lists and notes for the writer ("oldest first").
- **Keeps a person in control**: a manager reviews each template, tries it with a real CV and puts it
  in use. Earlier versions can be put back.
- **Does not invent**: what the CV lacks is left blank or its line removed, field by field, as the
  manager decides. Contact details that are not in the CV's text are flagged.
- **Handles real uploads**: exact copies are skipped, possible duplicates are pointed out, and a cover
  letter gets a draft reply asking for the CV.

| | Reviewer | Manager |
|---|---|---|
| Create positions, upload CVs, download reports (one or a ZIP) | Yes | Yes |
| Upload a newer CV, generate a report again, resolve duplicates | Yes | Yes |
| Upload, review, try and activate templates | No | Yes |
| Delete positions and candidates | No | Yes |

![Reviewing how a template was read](docs/images/template.png)

## Architecture

```mermaid
flowchart LR
  user([Reviewer / Manager]) -->|HTTPS| web["web<br/>Next.js"]
  web -->|"/api proxy"| api["api<br/>FastAPI, internal"]
  api --> db[("PostgreSQL<br/>data + job queue")]
  worker["worker<br/>same image as api"] --> db
  api --> files[("File storage<br/>CVs, templates, reports")]
  worker --> files
  worker -->|"strict JSON schema"| llm["Model"]
```

| Part | Where | Responsibility |
|---|---|---|
| Web app | `frontend/` | User interface. Proxies `/api`, so the API is never public |
| API | `backend/app/api`, `services.py` | Permissions, business rules, uploads and downloads |
| Worker | `backend/app/worker.py`, `pipeline.py`, `jobs.py` | Runs the queue: reads templates, prepares reports |
| AI steps | `backend/app/ai`, `backend/app/llm` | Template reading, CV extraction, token budget and retries |
| Word engine | `backend/app/docx_engine` | Checks how a template was read and fills it. No AI |
| Infrastructure | `infra/`, `.github/workflows` | Bicep, deploy scripts, CI |

## How it works

**A new template, once per version**

1. The engine lists every paragraph of the `.docx` with its text, style and position.
2. The model returns a *template specification*: which data the template asks for, where each value
   goes, which lines repeat, and which are instructions to remove.
3. Code checks it against the document: every placeholder is really there, every field has a place,
   nothing overlaps. Problems go back to the model once; if they remain, the template is rejected with
   the reason.
4. A manager reviews it and puts it in use.

**A report, once per CV**

1. The specification becomes a strict JSON schema, so a field that a new template asks for is
   extracted from the next CV without a code change.
2. The model answers with data in that schema, or says that the document is not a CV.
3. Code tidies the dates, drops repetitions and fills a copy of the template. Whatever the template
   does not mark as data stays identical.

## Run it

You need Docker and a key for a model that supports OpenAI's Responses API with images and strict JSON
schemas: OpenAI itself, or Azure OpenAI.

1. Copy `backend/.env.example` to `backend/.env`. Fill in `LLM_API_KEY`, `LLM_MODEL`, a random
   `SESSION_SECRET` of 32 characters or more, and your own passwords in `BOOTSTRAP_USERS`.
2. Start it:

   ```
   docker compose up --build
   ```

3. Open http://localhost:3000 and sign in as the manager. In **Templates**, upload
   [`examples/templates/00-standard.docx`](examples/templates) or your own, review it and put it in use.
4. Create a position and upload some of the [example CVs](examples/cvs/README.md).

The examples are fictional: [13 templates](examples/templates/README.md) and
[21 CVs](examples/cvs/README.md), each made to test something different.

<details>
<summary>Without Docker</summary>

The API uses SQLite and runs the worker in its own process with the settings of `.env.example`.

```
cd backend
pip install -e ".[dev]"
uvicorn app.main:app --port 8000
```

```
cd frontend
npm ci
npm run dev
```

</details>

## Tests

```
cd backend
python -m pytest
```

The tests need no network or key: the model is scripted. They cover permissions, the life of a
template, the queue, duplicates, upload checks, and that everything outside the placeholders stays
identical in the report.

How well a real model reads is measured apart, because it depends on the model you choose. These two
commands call it and use tokens:

| Command | What it measures |
|---|---|
| `python -m evals.run` | 19 synthetic CVs with known answers, each built around one difficulty |
| `python -m evals.interpret_stability 3` | How often four different templates are read correctly |

Run them with your model before using the system with real CVs.

## Deploy to Azure

With the Azure CLI signed in, Docker running and `backend/.env` filled in:

```
./infra/deploy.ps1 -ResourceGroup cv-review-prod -Location northeurope
```

It creates Container Apps, PostgreSQL, Blob Storage and Key Vault from [`main.bicep`](infra/main.bicep),
generates the passwords, builds the images and prints the address. Running it again updates the same
deployment. `infra/setup-github-deploy.ps1` lets GitHub Actions deploy after CI, without storing an
Azure password. These services cost money: `az group delete -n cv-review-prod` removes them.

## Security and privacy

- CVs are personal data. They are stored under random names, each view or download is recorded, and
  deleting a candidate deletes its files.
- CVs are sent to the model service you configure, with storage turned off (`store: false`). Check that
  its terms suit your use.
- Secrets come from environment variables, or from Key Vault in Azure, never from the code.
- Passwords are hashed with Argon2. Sessions use signed `HttpOnly` cookies.
- Uploads are untrusted: the type is decided by content, with limits on size, pages and unzipped size.

## Design decisions

| Decision | Why | Cost |
|---|---|---|
| The model returns a specification, code writes the document | The template's design survives exactly, and the result can be tested | The engine has to support each kind of layout |
| Read a template once, not once per CV | The same result for every candidate, and a person can review it | A review step and stored versions |
| The extraction schema comes from the template | New fields need no development | CVs are read again when the template changes |
| Text and images of every page | Columns and scans are read without a separate OCR service | More tokens per CV |
| The queue lives in PostgreSQL | One service less, and a job is saved together with its data | One worker, unless the token budget is shared |
| Reserve tokens before each call | Avoids most rejections for exceeding the rate limit | CVs wait in a visible queue |
| Suggest duplicates, never merge them alone | Two people can share a name | A person has to decide |

## Limitations

- Extraction is not perfect. Someone has to check each report before it is used.
- It prepares reports. It does not score or rank candidates, on purpose.
- A CV can have up to 10 pages. A long one may not fit a low tokens-per-minute limit; raise
  `LLM_TOKENS_PER_MINUTE` if your account allows it.
- A template that was read wrongly can be cancelled and uploaded again, but not corrected by hand.
- Tables are created at start-up. There are no database migrations yet.
- Accounts come from `BOOTSTRAP_USERS` or `python -m app.cli create-user`; there is no screen for them.

## License

[MIT](LICENSE)
