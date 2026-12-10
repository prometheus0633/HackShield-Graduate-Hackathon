# Held-out synthetic cases

Eight claims written **after** the rules were developed on the four cases in `../synthetic-dataset/`,
to measure how the pipeline does on files it was never tuned on.

- `expected-results.json` was written from the contract wording
  (`../synthetic-dataset/contracts/auto-policy-synthetic.md`) and committed **before** the pipeline
  was ever run on these claims. Each entry carries its `rationale`. A `null` field is not scored.
- The expected outcomes are not edited to match the system's output. When the system disagrees,
  the disagreement is reported as an error in `results/evaluation-report.json`.
- Every file here is synthetic: invented policies, invented vehicles, no personal data.
- `attachments/` holds new illustrations and estimates. The estimate for CLM-HOLD-001 uses a
  different amount format (`2 400,00 EUR`) on purpose.
