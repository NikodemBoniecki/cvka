# RONALDINHO quality comparison

The nine cases contain synthetic CVs, offers and fixed candidate answers.
The same structured evidence and analysis are supplied to both writers. This
isolates final CV generation. It does not evaluate the quality of the
interview or company research.

The runner invokes the real writer code from each backend checkout. It
substitutes the signed-in Codex CLI for CVKA's provider for both generation and
the new factual review. Results therefore apply to this model and these cases.
Run with the production provider as well before drawing conclusions about
production quality.

From the changed backend, with its Python dependencies installed and Codex
CLI signed in, run

```text
python quality/ronaldinho/run.py --baseline PATH_TO_BASELINE_BACKEND --output PATH_TO_RESULTS
python quality/ronaldinho/prepare_blind.py PATH_TO_RESULTS
python quality/ronaldinho/check.py PATH_TO_RESULTS
```

Give the reviewer only `blind.json`. For each offer, ask
“Które CV jest lepsze pod tę ofertę i dlaczego?” The reviewer may also report
a tie. Keep `key.json` away from the reviewer until the verdicts are recorded.
The seeded random order is reproducible. The history and numeric checks flag
items for inspection and cannot establish the truth of every rewritten claim.
Cases with generation errors are excluded from the blind pairs and must be
reported separately.
