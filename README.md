# Invoice intake

Turns invoices in Hebrew, Arabic and English into checked database records. Clear invoices are saved automatically. Anything doubtful goes to a person, with the reason shown.

Personal project. All sample invoices and companies are invented.

One-minute demo: four invoices go through n8n and Claude, and a person corrects one of them. ([Download the video](docs/demo.mp4))

https://github.com/user-attachments/assets/7b533b4e-a883-4085-84d1-bebab96965ba

![Review page: a wrong total is flagged beside the original invoice](docs/review.png)

## How it works

```
file -> n8n webhook -> Python API -> Claude reads the fields
                                  -> code checks every field
                                  -> PostgreSQL: approved or needs review -> review page
```

1. **n8n** receives the file, sends it to the API, and splits the result into "saved" and "ask a person".
2. **Claude** returns eight fields: supplier, tax ID, invoice number, date, currency, amount before VAT, VAT and total. Each comes with the words it was read from.
3. **The checks** are ordinary code. A field passes only when its quoted words are in the PDF and contain the value. The amounts must also add up.
4. **PostgreSQL** keeps the record, the original file and the model's original answer. It refuses a second approved invoice with the same supplier tax ID and invoice number.
5. **The review page** shows the invoice beside the fields. A person corrects, approves or rejects.

| Part | File |
| --- | --- |
| Reading PDF text, including right-to-left lines | `app/reader.py` |
| Claude request and demo mode | `app/extractor.py` |
| Checks | `app/checks.py` |
| Database | `app/store.py`, `sql/schema.sql` |
| API and review page | `app/main.py`, `app/review.html` |
| n8n workflow | `n8n/invoice-intake.json` |

## Run it

Needs [uv](https://docs.astral.sh/uv/). A private PostgreSQL starts with the project, so there is no database to install.

```
uv run python scripts/demo.py
```

Open http://127.0.0.1:8000 and enter the key from `.dev/api-key.txt`. The list is empty until files are sent, through n8n or from http://127.0.0.1:8000/docs.

Demo mode uses stored answers for the files in `samples/` and calls no model. For real extraction:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
uv run python scripts/demo.py --claude
```

Real extraction sends the invoice to the Claude API. The model used, Claude Opus 5.6, requires 30-day data retention. If it declines a request, the API may answer with another Claude model; the record shows which one.

### n8n

Needs Node.js 24 or later. Tested with n8n 2.50.18.

1. Run `npx n8n@2.50.18` and open http://localhost:5678.
2. Import `n8n/invoice-intake.json`.
3. Create a Header Auth credential named `X-API-Key` with the key from `.dev/api-key.txt`. Select it in the first two nodes and publish the workflow.
4. Send a file:

```
curl -H "X-API-Key: YOUR_KEY" -F "file=@samples/he-wrong-total.pdf" http://127.0.0.1:5678/webhook/invoice-intake
```

## Tests

```
uv run pytest
```

They use a real PostgreSQL and replace the Claude API with a local fake.

## Measured accuracy

`uv run python scripts/measure.py` sends every sample to Claude and compares the answers with the known ones. It costs money.

Result on December 22, 2026, with Claude Opus 5.6: **104 of 104 fields right** on 13 invented documents, for about $0.24 in total, or 2 cents a document. The set includes several dates and tax IDs on one page, a discount, two currencies, Arabic month names and digits, a scan, and an instruction planted in an invoice to report a false total. This run called the reading code directly. The demo video shows four of the documents going through n8n as well.

Four of the 13 went to review: the scan, the wrong total, a receipt without VAT, and a month-first date that could be read two ways.

## Limits

- **The accuracy figure comes from one run on a small set of clean, invented documents.** Real invoices will be harder. Measure on a client's own invoices before promising a number.
- Receipts without VAT always go to review. The reviewer fills in the amount before VAT and a VAT of 0.
- Pictures and scans have no text to compare with, so they always go to review.
- The checks prove a value is in the document, not that it has the right role. A customer name returned as the supplier would pass.
- One shared access key and no user accounts. Add accounts and HTTPS before using it outside one computer.
- Email intake is not included. n8n can add it with an email trigger.
