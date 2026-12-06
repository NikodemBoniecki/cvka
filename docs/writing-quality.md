# CV writing quality checks

CVKA has two writing-quality flows:

- `POST /api/v1/writing/check` runs deterministic checks only. It does not call an AI model.
- `POST /api/v1/writing/improve` runs the deterministic checks, asks the AI critic to review prioritized text, then asks a separate writer to revise the flagged lines. The client previews and applies the returned proposal.

## Deterministic findings

The code checks line-level style and structure, including long dashes, weak openings, stock phrases, long bullets, summary length, grammatical voice and duplicate opening words within a single work-experience role. For repeated openings, the first line is the reference and later lines receive `duplicate_opener` findings. Projects are not grouped as jobs for this rule.

## AI critic findings

The critic receives up to 60 prioritized text units: the summary first, lines interleaved from the two most recent work roles, then other work roles and projects. Role recency is inferred from years; undated roles use their existing order as a fallback. The critic can flag:

- `weak_opener` and `no_outcome`;
- `unsupported_summary_claim`, for a summary claim not evidenced by the supplied experience excerpt;
- `unclear_ownership`, when collective or passive wording obscures the candidate's contribution;
- `split_recommended`, when one line combines unrelated responsibilities;
- `contextual_fluff`, for vague context-specific claims without a concrete practice.

Critic findings are advisory and depend on the supplied excerpt. If the CV has more than 60 units, older roles or projects can be outside the critic's context; the prompt instructs the model to treat missing context as uncertainty.

## Rewrite and fact checks

The writer receives every deterministic finding and critic flag for each selected line, including soft findings, plus a short critic suggestion when available. It is instructed to address all listed issues while retaining the source facts. For a line flagged `split_recommended`, it can return two or three replacement bullets. The backend only accepts that action for a flagged line, checks the combined facts and each new bullet, and keeps the original bullet or plain-text style. The backend also verifies proposed diffs, compares normalized numeric claims (including Polish and English number words and grouped digits), protects names/tools/known skills, rejects newly introduced hard findings and rescans the final text.

This is a single critique-and-rewrite pass. The final report includes deterministic findings and critic findings that were not rewritten; the critic is not automatically run a second time on the rewritten text. Users can run the check again after reviewing the proposal.
