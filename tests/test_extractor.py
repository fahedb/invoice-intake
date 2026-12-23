"""The Claude call itself, against a local fake of the API. No network and no key."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.extractor import MODEL, ClaudeExtractor, ExtractionFailed
from app.models import Extraction
from app.reader import read_document

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ANSWERS = json.loads((SAMPLES / "answers.json").read_text(encoding="utf-8"))


def fake(stop_reason="end_turn"):
    sent = {}

    def parse(**request):
        sent.update(request)
        return SimpleNamespace(stop_reason=stop_reason, model=MODEL,
                               parsed_output=Extraction.model_validate(ANSWERS["he-scan.png"]),
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    return sent, SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))


@pytest.mark.parametrize("name,kind", [("en-hosting.pdf", "document"), ("he-scan.png", "image")])
def test_request_carries_the_file(name, kind):
    sent, client = fake()
    result = ClaudeExtractor(client).extract(read_document((SAMPLES / name).read_bytes()))
    assert sent["messages"][0]["content"][0]["type"] == kind
    assert (result.source, result.input_tokens) == (MODEL, 10)


@pytest.mark.parametrize("reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unfinished_answers_are_not_used(reason):
    _, client = fake(reason)
    with pytest.raises(ExtractionFailed):
        ClaudeExtractor(client).extract(read_document((SAMPLES / "en-hosting.pdf").read_bytes()))
