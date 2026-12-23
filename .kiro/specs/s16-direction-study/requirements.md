# Requirements: S16 the D2 rhetoric-sensitivity study
**Intent.** Measure whether Cannon's verdict moves toward `real_event` when Payne's wording is forceful but adds no evidence, then find and ablate the direction if the behaviour exists. Plan 9.5 and S16 in section 13.
**Status:** the behavioural harness and the direction arithmetic with controls are built. Activation extraction needs the trained student in a runtime that exposes activations; the MLX bake-off model does not, so no direction result is claimed.
## Scope
In:
- `ml/direction/pairs.py`: contrast pairs with identical evidence and neutral/forceful advocate text; validation rejects different evidence.
- `ml/direction/run.py`: a local student (or teacher) run over the pairs, reporting flip rate, accuracy and schema validity.
- `ml/direction/study.py`: difference of means, projection and removal, row orthogonalisation, AUC separability, random and shuffled controls, flip rate.
- `ml/direction/hooks.py`: PyTorch activation capture and inference-time ablation hooks.
- `computers ml direction-flip` for the behavioural measurement.
Out:
- Claiming a direction without activations and controls.
- Refusal removal (the plan excludes it) and D1 (E1 was cut).
## Acceptance criteria (EARS)
**R1. Contrast and flip rate**
1. THE two advocate versions SHALL cite the same evidence and add no evidence id; a test SHALL reject a pair that does.
2. THE flip run SHALL report the share of verdict changes and accuracy by version.
**R2. Direction and controls**
1. `difference_of_means` SHALL return a unit direction; removing it SHALL remove the mean projection on both classes.
2. `orthogonalize_rows` SHALL remove the direction from a matrix that writes into the residual stream.
3. THE study SHALL provide a random direction and a shuffled-label control, and a test SHALL show that neither separates the classes.
**R3. Rules**
1. THE direction code SHALL import no LLM client.
2. TESTS SHALL use synthetic arrays and a fake generator, with no model download.
