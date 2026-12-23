import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse

from app.checks import check
from app.extractor import ClaudeExtractor, DemoExtractor, ExtractionFailed
from app.models import Review
from app.reader import UnreadableDocument, pdf_picture, read_document
from app.store import NotAllowed, Store

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 10 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.api_key = os.environ["INTAKE_API_KEY"]
    demo = os.environ.get("EXTRACTOR", "claude") == "demo"
    app.state.extractor = DemoExtractor(ROOT / "samples") if demo else ClaudeExtractor()
    app.state.store = Store(os.environ["DATABASE_URL"])
    yield
    app.state.store.close()


def authorised(request: Request, x_api_key: Annotated[str, Header()] = "") -> None:
    if not secrets.compare_digest(x_api_key.encode(), request.app.state.api_key.encode()):
        raise HTTPException(401, "Missing or wrong X-API-Key.")


app = FastAPI(title="Invoice intake", lifespan=lifespan)
Protected = [Depends(authorised)]


@app.get("/", include_in_schema=False)
def page() -> FileResponse:
    return FileResponse(ROOT / "app" / "review.html")


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/invoices", dependencies=Protected)
def receive(request: Request, response: Response, file: Annotated[UploadFile, File()]) -> dict:
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The file is larger than 10 MB.")
    store: Store = request.app.state.store
    if existing := store.by_content(data):
        return existing
    try:
        document = read_document(data)
        result = request.app.state.extractor.extract(document)
    except UnreadableDocument as exc:
        raise HTTPException(415, str(exc)) from exc
    except ExtractionFailed as exc:
        raise HTTPException(502, str(exc)) from exc
    values, problems = check(result.extraction, document)
    response.status_code = 201
    return store.add(Path(file.filename or "document").name[:200], document, result, values, problems)


@app.get("/invoices", dependencies=Protected)
def invoices(request: Request, status: Literal["approved", "needs_review", "rejected"] | None = None,
             limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict]:
    return request.app.state.store.list(status, limit)


@app.get("/invoices/{invoice_id}/document", dependencies=Protected)
def document(request: Request, invoice_id: int) -> Response:
    row = request.app.state.store.file(invoice_id)
    if row is None:
        raise HTTPException(404, "No such invoice.")
    return Response(row["document"], media_type=row["media_type"], headers={"X-Content-Type-Options": "nosniff"})


@app.get("/invoices/{invoice_id}/picture", dependencies=Protected)
def picture(request: Request, invoice_id: int) -> Response:
    row = request.app.state.store.file(invoice_id)
    if row is None:
        raise HTTPException(404, "No such invoice.")
    if row["media_type"] == "application/pdf":
        row = {"document": pdf_picture(row["document"]), "media_type": "image/png"}
    return Response(row["document"], media_type=row["media_type"], headers={"X-Content-Type-Options": "nosniff"})


@app.post("/invoices/{invoice_id}/review", dependencies=Protected)
def review(request: Request, invoice_id: int, body: Review) -> dict:
    try:
        row = request.app.state.store.review(invoice_id, body)
    except NotAllowed as exc:
        raise HTTPException(409, str(exc)) from exc
    if row is None:
        raise HTTPException(404, "No such invoice.")
    return row
