#!/usr/bin/env python3
"""Prove this release carries no personal identifiers. Exit non-zero if not.

Run before every publish, and again against what the Hub actually serves:

    python verify_public.py --strict --private-root /path/to/models/corpus
    python verify_public.py --root /tmp/downloaded-copy --strict --private-root ...

This file deliberately imports nothing from `kpucorpus`, and its pattern table
is a copy rather than an import. An independent checker that imports the code it
is checking is not independent: a mistake in the shared table would be invisible
to both. The duplication is the point.

No finding ever reports a matched value. A verifier that prints the identity
number it found turns the log into the leak it exists to prevent.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import tarfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# --- the copy, not an import -------------------------------------------------
SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("nik", re.compile(r"(?<![\d.])\d{16}(?![\d.]\d)")),
    ("nik_grouped", re.compile(r"(?<![\d.])(?:\d{4}[ .\-]?){3}\d{4}(?![\d.]\d)")),
    ("npwp_fmt", re.compile(r"\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3,4}")),
    ("npwp", re.compile(r"(?<![\d.])\d{15}(?![\d.]\d)")),
    ("phone", re.compile(r"(?<![\d.])(?:\+?62|0)8(?:[ .\-]?\d){8,11}(?![\d.]\d)")),
)
LABELS = re.compile(
    r"Nomor\s*Induk\s*Kependudukan|\bNIK\b|\bKTP\b|Alamat\s+Penyumbang"
    r"|Tempat\s*(?:/|dan)?\s*Tanggal\s+Lahir|Nomor\s+Pokok\s+Wajib\s+Pajak"
    r"|\bNPWP\b", re.I)

# Directories git will not track. Scanning them produces findings about files
# that are never published, which trains the reader to ignore the report.
IGNORED_DIRS = frozenset({".git", ".omc", "__pycache__", "review", ".pytest_cache"})

_DIGITISH = re.compile(r"[0-9OoIlSsBb][0-9OoIlSsBb .\-]{9,}[0-9OoIlSsBb]")
_CONFUSION = str.maketrans(
    {"O": "0", "o": "0", "I": "1", "l": "1", "S": "5", "s": "5", "B": "8", "b": "8"})

# Assembled from fragments so this file does not match its own scan. Excluding
# the verifier by filename would be the other fix, and a worse one: it would
# create exactly one file in the repo that is never checked.
FORBIDDEN = tuple(a + b for a, b in (
    ("PII_", "SALT"), ("HF_", "TOKEN"), ("/home/", "pandora"),
    ("OPENROUTER_", "API_KEY"), ("NINEROUTER_", "API_KEY"),
    ("FIRECRAWL_", "API_KEY"),
))
FORBIDDEN_RX = (re.compile(r"\bhf_[A-Za-z0-9]{20,}"), re.compile(r"\bsk-[A-Za-z0-9]{20,}"))


@dataclass(frozen=True)
class Finding:
    stage: str
    artifact: str
    kind: str
    detail: str          # NEVER the matched value

    def __str__(self) -> str:
        return f"  [{self.stage}] {self.artifact}: {self.kind} -- {self.detail}"


def fold(text: str) -> str:
    return _DIGITISH.sub(lambda m: m.group(0).translate(_CONFUSION),
                         unicodedata.normalize("NFKC", text))


def shape_hits(text: str) -> set[str]:
    if not text:
        return set()
    folded = fold(text)
    return {name for name, rx in SHAPES if rx.search(text) or rx.search(folded)}


def tokens(text: str) -> set[str]:
    """Identifier-shaped tokens, normalised so 0812-3456 == 08123456."""
    out = set()
    if not text:
        return out
    for source in (text, fold(text)):
        for name, rx in SHAPES:
            if name == "nik_grouped":
                continue
            for match in rx.finditer(source):
                out.add(re.sub(r"[ .\-]", "", match.group()))
    return out


def iter_samples(tar_path: Path):
    with tarfile.open(tar_path, "r|") as tar:
        pending: dict[str, dict[str, bytes]] = {}
        for member in tar:
            if not member.isfile():
                continue
            key, _, ext = member.name.rpartition(".")
            if not key:
                continue
            handle = tar.extractfile(member)
            pending.setdefault(key, {})[ext] = handle.read() if handle else b""
            if len(pending[key]) == 3:
                yield key, pending.pop(key)
        for key, members in pending.items():
            yield key, members


def read_jsonl_gz(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


# --- Stage A: shapes over the OUTPUTS ---------------------------------------
# Tolerance differs by provenance, and conflating them is the trap. Shard `.txt`
# and teacher transcriptions are raw OCR ground truth, never masked -- any hit
# there is a real identifier. `extraction_pairs.text` is masked with
# FORMAT-PRESERVING surrogates, so a NIK-shaped string is what a *successful*
# mask looks like; gating on shape there would fail every correct release.
def scan_outputs(root: Path) -> list[Finding]:
    findings: list[Finding] = []

    for bucket_dir in sorted((root / "data").glob("*")):
        if not bucket_dir.is_dir() or bucket_dir.name == "manifests":
            continue
        bucket = bucket_dir.name
        for shard in sorted(bucket_dir.glob("*.tar")):
            for key, members in iter_samples(shard):
                txt = members.get("txt", b"").decode("utf-8", "replace")
                if bucket == "eval_scan":
                    if members.get("txt", b""):
                        findings.append(Finding(
                            "A", f"{shard.name}:{key}", "eval_scan_txt_not_empty",
                            f"{len(members['txt'])} bytes; must be 0"))
                else:
                    for kind in sorted(shape_hits(txt)):
                        findings.append(Finding("A", f"{shard.name}:{key}",
                                                f"shape:{kind}", "in shard .txt"))
                    if LABELS.search(txt):
                        findings.append(Finding("A", f"{shard.name}:{key}",
                                                "label", "PII label in shard .txt"))
                meta = members.get("json", b"").decode("utf-8", "replace")
                if LABELS.search(meta):
                    findings.append(Finding("A", f"{shard.name}:{key}",
                                            "label", "PII label in shard .json"))

    labels = root / "data" / "manifests" / "teacher_labels.jsonl.gz"
    if labels.exists():
        for row in read_jsonl_gz(labels):
            text = row.get("transcription") or ""
            for kind in sorted(shape_hits(text)):
                findings.append(Finding("A", f"teacher_labels:{row.get('key')}",
                                        f"shape:{kind}", "in transcription"))
            if LABELS.search(text):
                findings.append(Finding("A", f"teacher_labels:{row.get('key')}",
                                        "label", "PII label in transcription"))
            if "rejections" in row:
                findings.append(Finding("A", f"teacher_labels:{row.get('key')}",
                                        "rejections_present",
                                        "raw ungated teacher output must be dropped"))

    for path in sorted(root.rglob("*")):
        if not path.is_file() or IGNORED_DIRS & set(path.parts):
            continue
        if path.suffix in {".tar", ".gz", ".png", ".jpg"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = path.relative_to(root).as_posix()
        for kind in sorted(shape_hits(text)):
            findings.append(Finding("A", rel, f"shape:{kind}", "in tracked text file"))
        for needle in FORBIDDEN:
            if needle in text:
                findings.append(Finding("A", rel, "forbidden_string",
                                        f"contains {needle!r}"))
        for rx in FORBIDDEN_RX:
            if rx.search(text):
                findings.append(Finding("A", rel, "forbidden_token",
                                        "credential-shaped token"))
    return findings


# --- Stage B: cross-check against the private originals ----------------------
def source_identifiers(private: Path) -> set[str]:
    """Every real identifier that ever existed in the private corpus.

    `text_records.jsonl` is included deliberately. It is the artifact that
    leaked -- 721 real identifiers survived an older masker -- and is therefore
    the richest ground truth available for deciding whether we leaked too.
    """
    ids: set[str] = set()
    for bucket in ("train", "eval_clean", "eval_scan"):
        directory = private / "ocr" / bucket
        for shard in sorted(directory.glob("*.tar")):
            try:
                for _key, members in iter_samples(shard):
                    ids |= tokens(members.get("txt", b"").decode("utf-8", "replace"))
            except tarfile.ReadError:
                continue
    labels = private / "manifests" / "teacher_labels.jsonl"
    if labels.exists():
        for row in read_jsonl_gz(labels):
            ids |= tokens(row.get("transcription") or "")
    records = private / "manifests" / "text_records.jsonl"
    if records.exists():
        for row in read_jsonl_gz(records):
            ids |= tokens(row.get("text") or "")
    return ids


def public_tokens(root: Path) -> dict[str, set[str]]:
    """Identifier-shaped tokens per public artifact."""
    out: dict[str, set[str]] = {}
    for bucket_dir in sorted((root / "data").glob("*")):
        if not bucket_dir.is_dir() or bucket_dir.name == "manifests":
            continue
        for shard in sorted(bucket_dir.glob("*.tar")):
            for key, members in iter_samples(shard):
                found = tokens(members.get("txt", b"").decode("utf-8", "replace"))
                if found:
                    out[f"{shard.name}:{key}"] = found
    manifests = root / "data" / "manifests"
    for name in ("teacher_labels.jsonl.gz", "extraction_pairs.jsonl.gz"):
        path = manifests / name
        if not path.exists():
            continue
        for row in read_jsonl_gz(path):
            blob = json.dumps(row, ensure_ascii=False)
            found = tokens(blob)
            if found:
                out[f"{name}:{row.get('key') or row.get('chunk_index')}"] = found
    return out


def cross_check(root: Path, ids: set[str]) -> list[Finding]:
    findings = []
    for artifact, found in public_tokens(root).items():
        overlap = found & ids
        if overlap:
            findings.append(Finding(
                "B", artifact, "real_identifier_survived",
                f"{len(overlap)} token(s) match an identifier from the private "
                f"corpus"))
    return findings


# --- Stage C: structural invariants ------------------------------------------
def _truncated(path: Path) -> bool:
    """A tar must end with 1024 zero bytes. `getmembers()` alone reads a
    50%-truncated shard without complaint, so the terminator is checked."""
    try:
        size = path.stat().st_size
        if size < 1024:
            return True
        with path.open("rb") as handle:
            handle.seek(-1024, 2)
            return handle.read(1024) != b"\0" * 1024
    except OSError:
        return True


def structural_checks(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    seen: dict[str, str] = {}
    per_bucket: dict[str, set[str]] = {}

    for bucket_dir in sorted((root / "data").glob("*")):
        if not bucket_dir.is_dir() or bucket_dir.name == "manifests":
            continue
        bucket = bucket_dir.name
        per_bucket[bucket] = set()
        for shard in sorted(bucket_dir.glob("*.tar")):
            if _truncated(shard):
                findings.append(Finding("C", shard.name, "truncated_tar",
                                        "missing the 1024-byte terminator"))
            for key, members in iter_samples(shard):
                if set(members) != {"jpg", "txt", "json"}:
                    findings.append(Finding("C", f"{shard.name}:{key}",
                                            "incomplete_sample",
                                            f"members={sorted(members)}"))
                if key in seen:
                    findings.append(Finding("C", f"{shard.name}:{key}",
                                            "duplicate_key",
                                            f"also in {seen[key]}"))
                else:
                    seen[key] = shard.name
                    per_bucket[bucket].add(key)
                if bucket != "eval_scan" and not members.get("txt", b"").strip():
                    findings.append(Finding("C", f"{shard.name}:{key}",
                                            "empty_label",
                                            f"{bucket} .txt must be non-empty"))

    manifests = root / "data" / "manifests"
    labels = manifests / "teacher_labels.jsonl.gz"
    if labels.exists():
        scan_keys = per_bucket.get("eval_scan", set())
        for row in read_jsonl_gz(labels):
            if row.get("key") not in scan_keys:
                findings.append(Finding("C", f"teacher_labels:{row.get('key')}",
                                        "orphan_label",
                                        "key is not in the published eval_scan set"))
            if "split" in row:
                findings.append(Finding("C", f"teacher_labels:{row.get('key')}",
                                        "ambiguous_field",
                                        "`split` must be renamed `host_split`"))

    for stray in root.rglob("text_records*"):
        findings.append(Finding("C", stray.relative_to(root).as_posix(),
                                "forbidden_artifact",
                                "text_records is never published"))
    # `.omc/` and friends are gitignored; `.env` must not exist at all.
    for stray in root.rglob(".env"):
        if IGNORED_DIRS & set(stray.parts):
            continue
        findings.append(Finding("C", stray.relative_to(root).as_posix(),
                                "forbidden_path", ".env must not be present"))
    ignore = (root / ".gitignore")
    if not ignore.exists() or ".omc" not in ignore.read_text(encoding="utf-8"):
        findings.append(Finding("C", ".gitignore", "missing_ignore",
                                ".omc/ must be gitignored"))
    if not seen:
        findings.append(Finding("C", "data/", "no_samples",
                                "no shards found -- nothing to publish"))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent))
    parser.add_argument("--private-root", default="")
    parser.add_argument("--strict", action="store_true",
                        help="a skipped cross-check is itself a failure")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    print(f"verifying {root}")
    findings = scan_outputs(root)
    print(f"  stage A  shapes over outputs        : {len(findings)} finding(s)")

    if args.private_root:
        ids = source_identifiers(Path(args.private_root).resolve())
        stage_b = cross_check(root, ids)
        print(f"  stage B  cross-check vs originals   : {len(stage_b)} finding(s) "
              f"({len(ids)} real identifiers in the oracle)")
        findings += stage_b
    else:
        print("  stage B  cross-check vs originals   : SKIPPED "
              "(needs --private-root)")
        if args.strict:
            findings.append(Finding("B", "-", "skipped",
                                    "--strict requires the cross-check to run"))

    stage_c = structural_checks(root)
    print(f"  stage C  structural invariants      : {len(stage_c)} finding(s)")
    findings += stage_c

    if not findings:
        print("\nPASS - no identifiers, no structural faults.")
        return 0
    print(f"\nFAIL - {len(findings)} finding(s):")
    for finding in findings[:60]:
        print(finding)
    if len(findings) > 60:
        print(f"  ... and {len(findings) - 60} more")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
