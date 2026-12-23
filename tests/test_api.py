from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from PIL import Image

import app.main
from app.extractor import ExtractionFailed, Result
from app.models import Extraction

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def send(client, name, data=None):
    return client.post("/invoices", files={"file": (name, data or (SAMPLES / name).read_bytes())})


def test_key_is_required(client):
    for path in ("/invoices", "/invoices/1/document", "/invoices/1/picture"):
        assert client.get(path, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/invoices", headers={"X-API-Key": ""}, files={"file": b"x"}).status_code == 401


def test_clear_invoice_is_approved_and_stored(client):
    response = send(client, "ar-catering.pdf")
    assert response.status_code == 201
    row = response.json()
    assert (row["status"], row["supplier_name"], row["total"], row["source"]) == (
        "approved", "مطبخ الزيتون", "2360.00", "demo")
    assert client.get(f"/invoices/{row['id']}/document").content == (SAMPLES / "ar-catering.pdf").read_bytes()


def test_reviewer_gets_the_whole_document_as_a_picture(client):
    pdf, scan = send(client, "ar-catering.pdf").json(), send(client, "he-scan.png").json()
    shown = client.get(f"/invoices/{pdf['id']}/picture")
    assert shown.headers["content-type"] == "image/png"
    width, height = Image.open(BytesIO(shown.content)).size
    assert width == 1200 and 1.38 < height / width < 1.45  # one full A4 page
    assert client.get(f"/invoices/{scan['id']}/picture").content == (SAMPLES / "he-scan.png").read_bytes()
    assert client.get("/invoices/999999/picture").status_code == 404


def test_pictures_and_uploads_at_the_same_moment(client):
    ids = [send(client, n).json()["id"] for n in ("ar-catering.pdf", "en-hosting.pdf", "he-wrong-total.pdf")]
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda i: client.get(f"/invoices/{i}/picture").status_code, ids * 8))
    assert set(answers) == {200}


def test_same_file_twice_creates_one_record(client):
    first, second = send(client, "en-hosting.pdf"), send(client, "en-hosting.pdf")
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert len(client.get("/invoices").json()) == 1


def test_same_file_sent_at_the_same_moment_creates_one_record(client):
    with ThreadPoolExecutor(4) as pool:
        ids = {r.json()["id"] for r in pool.map(lambda _: send(client, "en-hosting.pdf"), range(4))}
    assert len(ids) == 1 and len(client.get("/invoices").json()) == 1


def test_person_corrects_and_approves(client):
    row = send(client, "he-wrong-total.pdf").json()
    assert row["status"] == "needs_review"
    done = client.post(f"/invoices/{row['id']}/review",
                       json={"decision": "approve", "corrections": {"total": "708.00"}, "note": "Supplier confirmed"})
    assert (done.json()["status"], done.json()["total"]) == ("approved", "708.00")
    again = client.post(f"/invoices/{row['id']}/review", json={"decision": "reject"})
    assert again.status_code == 409


def test_scan_of_an_approved_invoice_cannot_be_approved_again(client):
    send(client, "he-office-supplies.pdf")
    scan = send(client, "he-scan.png").json()
    assert scan["status"] == "needs_review"
    assert client.post(f"/invoices/{scan['id']}/review", json={"decision": "approve"}).status_code == 409
    assert client.post(f"/invoices/{scan['id']}/review", json={"decision": "reject"}).json()["status"] == "rejected"


def test_second_file_with_an_approved_number_goes_to_review(client):
    class SameAnswer:
        def __init__(self, inner):
            self.inner = inner

        def extract(self, document):
            answer = next(iter(self.inner.answers.values()))
            return Result(Extraction.model_validate(answer), "demo")

    send(client, "he-office-supplies.pdf")
    app.main.app.state.extractor = SameAnswer(app.main.app.state.extractor)
    # A trailing comment gives the PDF different bytes and the same content.
    copy = (SAMPLES / "he-office-supplies.pdf").read_bytes() + b"\n% copy\n"
    row = send(client, "copy.pdf", copy).json()
    assert row["status"] == "needs_review"
    assert [p["code"] for p in row["problems"]] == ["duplicate"]


def test_failed_extraction_stores_nothing(client):
    class Broken:
        def extract(self, document):
            raise ExtractionFailed("The Claude API could not be reached.")

    app.main.app.state.extractor = Broken()
    assert send(client, "en-hosting.pdf").status_code == 502
    assert client.get("/invoices").json() == []


def test_unsupported_file_is_refused(client):
    assert send(client, "notes.txt", b"hello").status_code == 415
