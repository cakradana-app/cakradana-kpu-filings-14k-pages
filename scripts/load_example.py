#!/usr/bin/env python3
"""Minimal, runnable examples for this dataset.

    python scripts/load_example.py
"""

from datasets import load_dataset

REPO = "cakradana-app/cakradana-kpu-filings-18k-pages"


def ocr_pages():
    """Page image -> page text. `eval_scan` carries no text; see below."""
    data = load_dataset(REPO, "ocr")
    sample = data["train"][0]
    print("key       :", sample["__key__"])
    print("image     :", sample["jpg"].size, sample["jpg"].mode)
    print("label     :", repr(sample["txt"][:80]))
    print("provenance:", sample["json"]["host"], sample["json"]["report_type"])
    return data


def scan_pages_with_labels(data):
    """`eval_scan` is image-only by design -- join the transcriptions on key."""
    labels = load_dataset(REPO, "teacher_labels")["train"]
    truth = {row["key"]: row["transcription"] for row in labels}
    scored = skipped = 0
    for sample in data["eval_scan"]:
        if truth.get(sample["__key__"]):
            scored += 1
        else:
            skipped += 1
    print(f"eval_scan: {scored} pages have a transcription, {skipped} do not")


def extraction_pairs():
    """Chunk text -> donation records. Spans are quoted substrings of `text`."""
    pairs = load_dataset(REPO, "extraction")["train"]
    bearing = [row for row in pairs if not row["is_hard_null"]]
    print(f"{len(pairs)} chunks, {len(bearing)} carry at least one record")

    row = bearing[0]
    for record in row["expected"]:
        for field, value in record.items():
            if field.endswith("_span"):
                # The contract that makes this dataset checkable: every value is
                # quoted verbatim from the chunk it came from.
                assert value in row["text"], f"{field} is not in the text"
        print("record:", record)
        break


if __name__ == "__main__":
    data = ocr_pages()
    scan_pages_with_labels(data)
    extraction_pairs()
