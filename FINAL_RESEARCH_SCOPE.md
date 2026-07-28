# Final Research Scope

Finalized on 28 July 2026 for the academic report, demonstration, and
deployment.

## In scope

1. **Tactical Requirement Fit** — an explainable, role-aware tactical
   alignment index for attacking players and Thai League teams. The headline
   score is Tactical Requirement Fit only; Role Quality, Sample Reliability,
   and Data Confidence are reported separately.
2. **Learned Similarity V3** — a logistic-regression pair classifier over
   Core23 feature differences, evaluated against V2.1 and unweighted baselines
   with temporal and unseen-player tests.
3. **Scout Chat RAG** — structured retrieval of player, team, compatibility,
   and similarity evidence, followed by an evidence-cited explanation.

The system is a recruitment **decision-support system**. Tactical Alignment
and Similarity scores are scouting indices, not probabilities of transfer
success.

## Excluded from the final claim and public demo

- Post-transfer appearance-share, minutes-share, starts-share, and goal
  contribution prediction.
- The `Experimental ML` result tab.
- The `EPL Outlook` navigation item and page.
- Legacy prediction, comparison, recommendation, and EPL experimental API
  routes in the default runtime.

The previous outcome-model code and artifacts are retained only for
reproducibility. They can be enabled deliberately with
`ENABLE_OUTCOME_EXPERIMENTS=true`; this setting must remain `false` for the
final report, usability test, recorded demo, and deployment.

## Work freeze

Do not add another model, another position group, or another research claim
before submission. Remaining work is the final Git release, deployment
evidence, usability testing, and defense rehearsal.
