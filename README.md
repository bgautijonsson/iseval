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

## Development

```bash
uv run --group dev python -m pytest -q
```

Tests are TDD-first and cover the loader, both metric functions, the baseline
writer's stable key order, and the end-to-end run flow with a fake adapter.
