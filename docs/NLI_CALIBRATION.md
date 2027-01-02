# AXIOM V4 — NLI Calibration Procedure

Repair proposals and commits require calibrated NLI scores. A configured model alone is not sufficient.

## Environment

Set:
- AXIOM_NLI_MODEL to the exact Hugging Face model identifier.
- AXIOM_NLI_CALIBRATION to the path of the fitted calibration JSON.
- Install the NLI optional dependency extra.

Do not set AXIOM_NLI_CALIBRATED=true merely to bypass calibration. That flag is an explicit trust assertion and is not a substitute for a calibration study.

## Calibration dataset

Create a JSON file with:
- probabilities: one object per example containing entailment, contradiction and neutral probabilities;
- labels: the independently adjudicated gold label for each example, one of entailment, contradiction or neutral.

The calibration examples must be separate from the final test set and should cover paraphrase, factual change, qualifier change, contradiction and ambiguous pairs. Keep class counts and source/template provenance. Do not use the synthetic development fixture as the only calibration source.

## Score raw model outputs

With AXIOM_NLI_MODEL set and AXIOM_NLI_CALIBRATION unset, use the configured NLIValidator to score each manually labelled pair. Save each result's entailment, contradiction and neutral values in the probabilities array, and the adjudicated label in the labels array. Preserve the model identifier and dataset version alongside the file.

## Fit and configure

Use the repository helper:

```python
from axiom.nli import fit_calibration_file

report = fit_calibration_file(
    "nli-calibration-raw.json",
    "nli-temperature-calibration.json",
)
print(report)
```

The helper fits a scalar temperature by grid search over negative log likelihood and writes the temperature, sample count and fit method. Set AXIOM_NLI_CALIBRATION to the generated JSON file for subsequent validator use.

## Verification

Before enabling repair:
1. Verify that NLIValidator.is_calibrated is true.
2. Report calibration sample count, class distribution, model ID and fitted temperature.
3. Measure calibration quality on a separate validation subset (including ECE where appropriate).
4. Confirm that repair proposal and commit tests pass with the configured validator.
5. Keep a human approval step for every repair.

Calibration improves score interpretation; it does not prove that NLI entails a claim in every domain. Continue to abstain on unsupported, contradictory or ambiguous evidence.
