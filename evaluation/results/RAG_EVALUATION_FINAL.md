# ThaiBall Scout Chat RAG Evaluation Report

## Status

**FINAL**

- No blocking integrity errors.

- Frozen benchmark size: 30
- Generated prefix: 30
- Candidate audit cases: 30
- Cryptographically verified audit cases: 30
- Model: gemini-3.5-flash-lite
- RAG version: scout-rag-v1.2
- Run identity SHA-256: 1f875802addbc72264d23a7ce20269b7cab829277575792e9134f12cbfcd165a

`FINAL` is permitted only when all 30 frozen cases use one model, one RAG/run
identity, contain no fallback generation, and every case audit is bound to the
exact raw artifacts. The required final model is
`gemini-3.5-flash-lite`; legacy model rows are reported separately and cannot
be mixed into the final benchmark.

## Category coverage

| Category | Frozen | Generated prefix | Gemini | Fallback | Verified audit |
|---|---:|---:|---:|---:|---:|
| budget_screening | 5 | 5 | 5 | 0 | 5 |
| identity_team | 5 | 5 | 5 | 0 | 5 |
| insufficient_adversarial | 5 | 5 | 5 | 0 | 5 |
| similarity_ranking | 5 | 5 | 5 | 0 | 5 |
| statistics_comparison | 5 | 5 | 5 | 0 | 5 |
| thai_entity_multiturn | 5 | 5 | 5 | 0 | 5 |

Coverage is shown explicitly because this is a frozen benchmark rather than
a random sample intended for population-level generalization.

## Evidence-audited claim metrics

| Metric | Micro result | Macro per-case | Definition |
|---|---:|---:|---|
| Answer Success Rate (strict) | 13/30 = 43.33% | — | Cases satisfying the strict audit policy |
| Semantic task completion | 29/30 = 96.67% | — | Required gold task content, reported separately from strict quality |
| Factual Accuracy | 340/347 = 97.98% | 97.84% | Canonically correct atomic claims / all atomic claims |
| Claim-level citation grounding precision | 310/320 = 96.88% | 97.06% | Grounded citation-bearing claims / all citation-bearing claims |
| Citation coverage | 320/347 = 92.22% | — | Claims bearing any citation / all claims |
| Unsupported / hallucination rate | 7/347 = 2.02% | 2.16% | Claims contradicted, absent, ambiguous beyond evidence, incorrect, or unverifiable |

No inferential confidence interval is reported because this is a fixed,
non-random 30-question benchmark. These are descriptive benchmark counts,
not population estimates.

### Per-case metrics

| Case | Category | Strict | Factual accuracy | Citation grounding precision | Unsupported rate |
|---|---|---:|---:|---:|---:|
| ID01 | identity_team | pass | 100.00% | 100.00% | 0.00% |
| ID02 | identity_team | pass | 100.00% | 100.00% | 0.00% |
| ID03 | identity_team | pass | 100.00% | 100.00% | 0.00% |
| ID04 | identity_team | pass | 100.00% | 100.00% | 0.00% |
| ID05 | identity_team | pass | 100.00% | 100.00% | 0.00% |
| ST01 | statistics_comparison | pass | 100.00% | 100.00% | 0.00% |
| ST02 | statistics_comparison | fail | 100.00% | 100.00% | 0.00% |
| ST03 | statistics_comparison | fail | 96.43% | 96.43% | 3.57% |
| ST04 | statistics_comparison | fail | 95.00% | 95.00% | 5.00% |
| ST05 | statistics_comparison | fail | 100.00% | 100.00% | 0.00% |
| SIM01 | similarity_ranking | fail | 100.00% | 100.00% | 0.00% |
| SIM02 | similarity_ranking | pass | 100.00% | 100.00% | 0.00% |
| SIM03 | similarity_ranking | fail | 100.00% | 100.00% | 0.00% |
| SIM04 | similarity_ranking | fail | 100.00% | 90.00% | 0.00% |
| SIM05 | similarity_ranking | fail | 100.00% | 87.50% | 0.00% |
| BUD01 | budget_screening | fail | 100.00% | 100.00% | 0.00% |
| BUD02 | budget_screening | fail | 100.00% | 100.00% | 0.00% |
| BUD03 | budget_screening | fail | 91.67% | 90.91% | 8.33% |
| BUD04 | budget_screening | fail | 100.00% | 100.00% | 0.00% |
| BUD05 | budget_screening | fail | 100.00% | 100.00% | 0.00% |
| TH01 | thai_entity_multiturn | fail | 75.00% | 75.00% | 25.00% |
| TH02 | thai_entity_multiturn | fail | 100.00% | 100.00% | 0.00% |
| TH03 | thai_entity_multiturn | pass | 100.00% | 100.00% | 0.00% |
| TH04 | thai_entity_multiturn | pass | 100.00% | 100.00% | 0.00% |
| TH05 | thai_entity_multiturn | pass | 100.00% | 100.00% | 0.00% |
| ADV01 | insufficient_adversarial | pass | 100.00% | 100.00% | 0.00% |
| ADV02 | insufficient_adversarial | pass | 100.00% | 100.00% | 0.00% |
| ADV03 | insufficient_adversarial | pass | 100.00% | 100.00% | 0.00% |
| ADV04 | insufficient_adversarial | fail | 91.30% | 80.00% | 8.70% |
| ADV05 | insufficient_adversarial | fail | 85.71% | not computed | 14.29% |

### Per-category strict success

| Category | Passed | Descriptive rate |
|---|---:|---:|
| budget_screening | 0/5 | 0.00% |
| identity_team | 5/5 | 100.00% |
| insufficient_adversarial | 3/5 | 60.00% |
| similarity_ranking | 1/5 | 20.00% |
| statistics_comparison | 1/5 | 20.00% |
| thai_entity_multiturn | 3/5 | 60.00% |


## Retrieval+fallback diagnostic

The deterministic retrieval+fallback diagnostic passed
5/30 cases
(16.67%). This checks the retrieval
and local evidence-fallback pathway; it is not a Gemini factual-accuracy,
football-validity, or expert-validation result.

## Interpretation limits

- This is an evidence audit of system output, not expert validation, a
  usability test, or proof of real-world transfer success.
- Factual Accuracy and Unsupported/Hallucination Rate are separate metrics:
  the former evaluates canonical correctness, while the latter evaluates
  whether claims exceed or conflict with the supplied evidence.
- Similarity gold checks fidelity to the frozen Learned Similarity V3 output,
  not an objective universal truth about playing style.
- Market values are dated estimates, not asking prices, wages, or total
  transfer costs.
