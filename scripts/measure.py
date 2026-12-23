"""Run the real model on the sample invoices and compare each field with the known answer.

    uv run python scripts/measure.py

Uses Claude API credentials and costs money: one request per sample.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.checks import check, normalise
from app.extractor import ClaudeExtractor, ExtractionFailed
from app.models import AMOUNTS, FIELDS, Extraction
from app.reader import read_document

PRICE_IN, PRICE_OUT = 4 / 1_000_000, 20 / 1_000_000  # Claude Opus 5.6, US dollars per token


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    samples = ROOT / "samples"
    answers = {name: {field: found["value"] for field, found in answer.items()}
               for name, answer in json.loads((samples / "answers.json").read_text(encoding="utf-8")).items()}
    harder = json.loads((samples / "harder" / "expected.json").read_text(encoding="utf-8"))
    answers |= {f"harder/{name}": answer for name, answer in harder.items()}
    extractor = ClaudeExtractor()

    def run(name: str):
        document = read_document((ROOT / "samples" / name).read_bytes())
        try:
            return document, extractor.extract(document)
        except ExtractionFailed as exc:
            return document, exc

    right = asked = missed = 0
    cost = 0.0
    with ThreadPoolExecutor(3) as pool:
        for name, (document, result) in zip(answers, pool.map(run, answers), strict=True):
            if isinstance(result, ExtractionFailed):
                print(f"{name}: FAILED, {result}")
                asked += len(FIELDS)
                continue
            values, problems = check(result.extraction, document)
            expected, _ = check(Extraction.model_validate(
                {field: {"value": value, "quote": None} for field, value in answers[name].items()}), document)
            wrong = [f for f in FIELDS if not same(f, values[f], expected[f])]
            right += len(FIELDS) - len(wrong)
            asked += len(FIELDS)
            cost += result.input_tokens * PRICE_IN + result.output_tokens * PRICE_OUT
            print(f"{name}: {len(FIELDS) - len(wrong)}/{len(FIELDS)} right, read by {result.source}")
            missed += sum(field not in {p.field for p in problems} for field in wrong)
            for field in wrong:
                print(f"    wrong {field}: got {values[field]!r}, expected {expected[field]!r}")
            for problem in problems:
                print(f"    flagged {problem.field}: {problem.code}")
                if problem.field in FIELDS:
                    print(f"        {getattr(result.extraction, problem.field)}")
    print(f"\n{right} of {asked} fields right. {missed} wrong values were not flagged. Cost about ${cost:.3f}.")


def same(field: str, got, expected) -> bool:
    if field in AMOUNTS or field == "issue_date" or got is None:
        return got == expected
    return normalise(got) == normalise(expected)


if __name__ == "__main__":
    main()
