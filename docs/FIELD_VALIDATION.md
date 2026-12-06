# Field validation protocol (proposed)

This protocol is a collection and review plan, not a completed survey or an empirical validation result. The manuscript's candidate identities and Table II definitions remain the reference; a custom criterion configuration is a method change requiring supervisor review.

## Before collection

- Confirm the exact crossing point and label for every candidate, including the A4 naming discrepancy in the manuscript. Record GPS coordinates, source, survey date, and location definition. The generalized HDX/BPS boundary check only establishes geometric containment; it cannot verify the crossing or legal boundary.
- Freeze the active criterion catalogue, unit, direction of priority, definitions, and observation protocol before collecting data. Specify any ordinal rubrics and have the research supervisor or relevant transportation experts approve them.
- Assign comparable observation periods to candidates, identify data collectors and instruments, and retain original evidence in a controlled location outside this public repository. Do not collect identifiable faces, license plates or personal details for the DSS.

## Measurement register

Use the manuscript's actual units and definitions. Record the value, source/instrument, precise period or coverage and candidate ID. For a complete one-hour pedestrian count, retain the four consecutive 15-minute subtotals: C2.1 is their sum, C2.2 is their maximum. The required inequality is ceil(C2.1/4) <= C2.2 <= C2.1. Do not substitute a peak from a different hour. For C1.3 record the vehicle count and matched observation interval. Document calibration before using speed. Record road geometry and usable land through site inspection; verify walking distances, accident records, and cost estimates against the appropriate measured, official, or documented sources rather than inferring them from the landmark pins.

Use [the blank CSV header](../examples/field_measurements_template.csv), or export an empty workspace. Upload the data as field-origin drafts and have a reviewer check each value against original evidence. A checked flag documents a user review, not independent proof. Keep measurement records, observation logs, and supporting evidence separate from synthetic scenarios.

## Expert judgments and assessment

Obtain pairwise judgments for the active criterion groups from qualified reviewers; document their expertise and assessment date outside public demo data. Inspect CR per matrix (implementation threshold 0.10), discuss inconsistencies without inventing replacement judgments, then calculate and retain the baseline snapshot. Report TOPSIS scores as priorities for further study, not construction approval or probabilities.

Repeat matched measurements when possible. Compare baseline and updated ranks, ties, Spearman correlation and sensitivity, and record undefined robustness scenarios rather than converting them to stable results. A rank correlation is not accuracy. Evaluate the resulting ordering with independent expert assessment and documented field evidence before making external claims. The software cannot perform the empirical collection or expert review on the team's behalf.

## Current evidence status

No actual field survey, verified JPO crossing dataset, or expert elicitation records have been supplied to this repository. Generated values are reproducible scenario assumptions with limited external anchors, not estimates calibrated to Jatinangor. The tests validate software behavior only.
