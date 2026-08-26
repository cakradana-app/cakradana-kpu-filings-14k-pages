# Redaction

What was removed from this dataset, how it was checked, and what that checking
cannot tell you.

## What was removed

**3,333 of 17,873 pages (18.6%)** are withheld.

| bucket | pages | withheld | published |
|---|---:|---:|---:|
| `train` | 8,727 | 1,132 (13.0%) | 7,595 |
| `eval_clean` | 832 | 144 (17.3%) | 688 |
| `eval_scan` | 8,314 | 2,057 (24.7%) | 6,257 |
| **total** | **17,873** | **3,333** | **14,540** |

A page is withheld if it carries — or sits next to something that carries — a
national identity number (NIK), a mobile number, an NPWP tax number, a home
address or a date of birth.

`text_records.jsonl`, an internal artifact of the build, is **not published at
all**. It was written append-only across several revisions of the masker, so
early rows predate rules added later.

## Why whole pages, and not masking

The identifiers appear in the page **images**, not only in the text. The source
PDFs were not retained, so the word boxes needed to blank a region cannot be
recovered. Masking the text layer would have left the pixels intact and produced
a dataset that *looked* redacted.

Removing the page removes both copies. It costs 18.6% of the corpus, which is
the right trade.

## How a page was judged

A page is published only if **all** of these hold:

1. There is text to judge — the OCR text layer for `train`/`eval_clean`, the
   transcription for `eval_scan`. **A page nothing has ever read is withheld**,
   because there is no evidence about what its image shows. This removed 297
   pages.
2. No identifier *shape* matches: 16-digit runs (contiguous or in four groups),
   15-digit and formatted NPWP, Indonesian mobile patterns — checked both as
   written and after folding common OCR digit confusions (`O`→`0`, `l`→`1`).
3. No identifier *label* appears — `Nomor Induk Kependudukan`, `NIK`, `KTP`,
   `Alamat Penyumbang`, `Tempat/Tanggal Lahir`, `NPWP`, `Telepon`, or the
   annex markers `Fotokopi` and `Surat Pernyataan Penyumbang`. **A label alone
   disqualifies, with no number required**: it means the image shows an
   identity field, whether or not the extractor recovered the digits. A filter
   keyed only on digit shapes would keep precisely the pages where OCR failed.
4. The production PII masker finds nothing it would mask.
5. It is not adjacent to a page caught by rule 3. Identity annexes are
   contiguous, and a photocopied ID page often carries no extractable text at
   all — it would otherwise pass rule 1 by being unreadable. This removed a
   further 509 pages.

## How the result was verified

`verify_public.py` ships in this repository and runs in three stages. It
imports nothing from the pipeline that produced the data — its pattern table is
a deliberate copy, because a checker that shares code with the thing it checks
is not independent.

- **Shapes over the published artifacts**, with tolerance by provenance. Shard
  text and transcriptions are raw OCR and get zero tolerance. `eval_scan` text
  must be exactly zero bytes.
- **Cross-check against the private originals**, in both directions: no real
  identifier from the source corpus may appear in any published file, and no
  published token may collide with one.
- **Structural invariants**: every key exactly once, three members per sample,
  no truncated shards, no credentials, no forbidden artifacts.

No finding ever prints the value it matched.

## What this cannot guarantee

**The filter reads text. The payload is pixels.** A handwritten or stamped
identity number that no extractor ever captured is invisible to every rule
above. The neighbour rule and the unreadable-page rule exist to cover the common
shapes of this, and a random sample of published page images was reviewed by
hand — but the residual is bounded, not zero.

**Donor names are published, deliberately.** They are the extraction target and
KPU publishes them. But name + regency + amount + date is quasi-identifying, and
fourteen thousand pages of it is a searchable donor register that no single KPU
publication constitutes. That aggregation is a real change in kind, and it is
the reason the full corpus is not public.

**`source_url` points at the unredacted original.** Provenance is what makes the
dataset auditable, so it is kept — but it also means this repository indexes
where the un-redacted documents live. Withholding a page here does not withdraw
it from KPU's website.

**Surrogates are not reversible here, but they are surrogates.** Masked
identifiers in `extraction_pairs` are format-preserving and keyed by a salt
generated for this release and then discarded. They are not linkable to the
private corpus and the key no longer exists — but they are shaped like real
identifiers, and should not be mistaken for them.

## Reporting

If you find personal data in this dataset that should not be here, please open
a discussion on the dataset repository or write to
`contact@cakradana.faizath.com`. Include the shard and key — **not** the value.
