# iseval — shared Icelandic eval harness

`iseval` is a small, pure-stdlib Python package that machine-scores the quality
of Icelandic text pipelines across the Metill estate (frettasafn, esbvaktin,
althingi). It is designed to be a shared git-dependency: each product implements
one thin adapter and gets reproducible, diffable quality numbers.

## Why

The estate has no machine-scored quality eval. Pipelines that correct, classify,
or generate Icelandic text are tuned by hand and eyeball. `iseval` gives every
product the same scoreboard so regressions are caught and improvements are
measurable.

## The three-family vision

`iseval` will eventually score three families of metric:

1. **correction-correctness** — does the correction pipeline flag real errors
   without flagging good text? (precision/recall, false-positive rate on
   goldens). **This is the only family implemented in Phase 0.**
2. **classification quality** *(future)* — agreement of pipeline labels (verdicts,
   priorities, entity types) against a labelled set.
3. **generation quality** *(future)* — judged quality of generated Icelandic
   (naturalness, register, faithfulness), ultimately via an LLM judge.

## Phase 0 scope

The thinnest end-to-end slice:

- **One family**: correction-correctness.
- **One metric**: `fp_rate` on goldens — the fraction of known-good ("golden")
  Icelandic sentences that the pipeline wrongly flags. A golden has no real
  errors by definition, so *any* flag on a golden is a false positive.
- **One product wired**: esbvaktin (its local correction layers).
- **No LLM, no external datasets, no CI.** The LLM judge is explicitly deferred,
  so there is no `anthropic` dependency. `iseval` has **zero third-party runtime
  dependencies** — only the stdlib — which sidesteps the package-cooldown policy.

## The adapter seam

Products stay decoupled from `iseval`. Each implements the `PipelineAdapter`
protocol:

```python
class PipelineAdapter(Protocol):
    product: str
    def flags_for_sentence(self, text: str) -> list[PipelineFlag]: ...
```

`iseval` runs the adapter over each golden sentence, collects the
`PipelineFlag`s it raises, and scores them. `iseval` never imports a product;
the product brings its own (heavy) dependencies behind the adapter.

## Data model

- `Error(category, start, end, original, corrected)` — one ground-truth error.
- `ErrorAnnotation(text, errors, source)` — a sentence with its known errors.
  Goldens carry `errors=[]`.
- `PipelineFlag(category, start, end, message, layer)` — one thing the pipeline
  flagged, attributed to the correction `layer` that produced it.

## How to run

Install `iseval` for local dev (editable) wherever the adapter lives:

```bash
uv pip install -e ~/iseval
```

Then run an eval, pointing `--adapter` at the product's adapter class:

```bash
python -m iseval run \
    --product esbvaktin \
    --family correction \
    --adapter eval.iseval_adapter:EsbvaktinAdapter \
    --golden ~/esbvaktin/eval/golden \
    --out ~/esbvaktin/eval/baseline.json
```

This loads goldens, runs the adapter over each sentence, computes `fp_rate`, and
writes `baseline.json` (with `ensure_ascii=False`, so Icelandic is verbatim).
The headline number is printed to stdout and stored under `metrics.fp_rate`.

### baseline.json

```json
{
  "schema_version": 1,
  "product": "esbvaktin",
  "family": "correction",
  "generated_at_placeholder": "TODO-set-real-timestamp-at-commit",
  "pipeline_git_sha": "<git rev-parse HEAD of the adapter's repo, or 'unknown'>",
  "n_goldens": 60,
  "metrics": { "n_goldens": 60, "n_flagged_goldens": 5, "n_flags_total": 7, "fp_rate": 0.083 },
  "flagged_examples": [ { "sentence": "...", "source": "...", "flags": [ ... ] } ]
}
```

`flagged_examples` lists the false positives for inspection — the goldens that
drew a flag, with the offending flags attached.

## Phase 1: labelled datasets

Phase 1 keeps everything above and adds optional scoring against three real
Icelandic datasets. They are **cloned, not committed** (separately licensed,
large) into a gitignored `data/` dir:

```bash
python scripts/eval_fetch_datasets --inspect
```

clones (`git clone --depth 1`):

- **iceErrorCorpus** (antonkarl) — TEI-XML, error-annotated → span
  precision/recall/F1.
- **mideind/gec-test-set** — original/corrected document pairs (Type2/IC3) →
  detection coverage.
- **mideind/icelandic-inflection-all-flat** — JSONL inflection table → per-case
  accuracy (incl. the tricky **accusative-plural**, `case=þf number=ft`).

A failed clone is reported and skipped; the rest still land.

### New loaders (`iseval.loaders`)

```python
load_iceerrorcorpus(path) -> list[ErrorAnnotation]
    # TEI-XML file or dir. Reconstructs each <s> sentence from its <w>/<c>
    # tokens + revision <original> sides; each <revision> yields one Error per
    # <error xtype=...>, with start/end char offsets into the sentence text.

load_gec_test_set(path) -> list[dict]
    # .tsv (original<TAB>corrected) OR a dir of *_original.txt / *_corrected.txt
    # pairs. Returns [{"original", "corrected", "source"}, ...].

load_inflection_set(path) -> list[dict]
    # .jsonl (noun_phrase/plurality/case/inflection) OR .tsv (lemma<TAB>tag<TAB>
    # inflected). Returns [{"lemma","number","case","tag","inflected",
    # "category","source"}, ...] where tag is "<number>|<case>".
```

### New metrics (`iseval.metrics`)

```python
compute_precision_recall(annotations, flags_by_text) -> dict
    # {precision, recall, f1, tp, fp, fn}. TP = a flag overlapping an unclaimed
    # gold span AND category-compatible; FP = unmatched flag; FN = unflagged
    # gold error. Greedy one-flag-per-error.

_categories_compatible(flag_category, gold_category) -> bool
    # Normalises GreynirCorrect codes (S###->spelling, p_*->grammar,
    # N###->punctuation) to coarse buckets; lenient default (match) when a code
    # cannot be classified.

compute_inflection_accuracy(predictions, gold_records) -> dict
    # predictions: {(lemma, number, case): predicted_form}.
    # {n, n_correct, accuracy, by_case, by_tag} — by_tag keys are "<case>|<number>"
    # so accusative-plural reads as "þf|ft".
```

### Running with a dataset

`--family correction` still computes `fp_rate`-on-goldens exactly as in Phase 0.
Add `--dataset <name>:<path>` (repeatable) to *also* score a dataset on a
bounded `--sample` (default 300), nested under `metrics.datasets.<name>`:

```bash
python -m iseval run \
    --product esbvaktin --family correction \
    --adapter eval.iseval_adapter:EsbvaktinAdapter \
    --golden ~/esbvaktin/eval/golden \
    --dataset iceerrorcorpus:data/iceErrorCorpus/data/essays \
    --dataset inflection:data/icelandic-inflection-all-flat/train.jsonl \
    --sample 300 \
    --out ~/esbvaktin/eval/baseline.json
```

Inflection scoring requires the adapter to expose
`inflect(lemma, number, case) -> str`; correction-only adapters get a documented
`skipped` block rather than a crash.

> **TODO (optional, deferred):** a synthetic accusative-plural seed generator
> from BÍN/íslenska is *not* needed — `icelandic-inflection-all-flat` already
> ships 300 real accusative-plural records, surfaced directly via
> `by_tag["þf|ft"]`. Revisit only if a hand-curated adversarial seed is wanted.

## Gating (CI)

`iseval gate` re-runs the eval and compares it to a committed `baseline.json`,
exiting non-zero if any gated metric regresses beyond its tolerance band:

```bash
python -m iseval gate \
    --product esbvaktin --family correction \
    --adapter eval.iseval_adapter:EsbvaktinAdapter \
    --golden eval/golden \
    --baseline eval/baseline.json \
    --gate-config eval/gate.json
```

Add `--dataset iceerrorcorpus:<path> --dataset gec:<path>` to also gate the
corpus families (these need the datasets fetched — see `scripts/eval_fetch_datasets`).
Only metrics present in the fresh run are gated, so the per-push job omits
`--dataset` (gates `fp_rate`; the `voice` family is wired in a later milestone)
and the nightly job includes it.

**Re-baseline rule:** if a change legitimately moves a number, re-run
`iseval run …` and commit the new `baseline.json` *in the same PR*, with the
delta explained in the commit message. The gate then passes against the new
reference.

## Development

```bash
uv run --group dev python -m pytest -q
```

Tests are TDD-first and cover the Phase 0 loader/metrics/baseline/run flow plus
the Phase 1 loaders (TEI, TSV, paired files, JSONL), metrics
(precision/recall/F1, category compatibility, per-case inflection accuracy), and
the `--dataset` run integration — all with small in-repo fixtures under
`tests/fixtures/` (generated by `make_fixtures.py`).
