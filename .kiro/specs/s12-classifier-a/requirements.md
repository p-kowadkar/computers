# Requirements: S12 classifier A, the cutout classifier

**Intent.** Train a model that looks at a 64 by 64 crop of one detection and says how likely it is to be a real stellar image rather than a plate defect, and find out whether it beats DASCH's own shape columns. Plan 9.2: "If the image model doesn't beat that, use the columns."

**Source:** `plan.md` 9.2 (Track A), 10.5 ("Do images add anything over shape columns?"), S12 in section 13; `docs/decisions/0014`. Spec status: **going ahead under the standing instruction for the Mac-side work.** The AWS training job is prepared and **not launched**: it needs your AWS account, and the plan's own rule is a budget alarm before the first job.

## Scope

In:
- **More weak-labelled crops for training**: 300 more M44 cutouts on plates that no gold-pool cutout uses (principle 6: a model that saw a plate in training is not tested on it).
- **The baseline**: a logistic regression on DASCH's shape columns (`fwhm_image`, `ellipticity`, and their ratios to the plate's median for stars of similar brightness, which L1 already computes).
- **The image pipeline**: robust per-crop scaling, one channel repeated to three, resized for the encoder; written down like a sequence spec.
- **The encoder**: a small ImageNet-pretrained ConvNeXt-Tiny from torchvision, with the plate-series kind as a side input.
- **Training in the plan's order**: a linear probe on frozen features (the floor), then the top stage unfrozen at a low learning rate, on the Mac (MPS). Rotations, flips and mild noise as augmentation. Temperature scaling for calibration.
- **The evaluation harness on gold**: precision-recall AUC, recall at 1% false-positive rate, per series and per decade, calibration error, and the held-out-series test.
- **An interim report on weak labels** (held-out plates), clearly marked as not the gate.
- **The AWS job**: a launch script and IAM notes in `infra/aws/`, a cost estimate, not run.
- A model card and a decision record `0015`.

Out:
- The gate decision. It needs your gold labels (Sprint 11). The harness runs the moment they exist.
- Running anything on AWS (needs your account and a go).
- Version 2 with same-plate neighbour context (plan: "don't build v2 until v1's errors show it's needed").
- Feeding classifier A into the crew's packet block 5 (after the gate passes).

## Decisions (defaults, taken)

1. **Classes.** Positive: weak `star`. Negative: weak `defect` or `blend` (the plan's defect list includes blends). Crops with no weak label and non-detections are not training data.
2. **Splits.** Every crop's plate decides its split. Gold-pool plates are never in training. Training plates are split 80/20 into train and validation by a hash of the plate id.
3. **Encoder.** `torchvision.models.convnext_tiny` with ImageNet weights (`IMAGENET1K_V1`), crops resized to 128 by 128. Series kind (narrow, patrol, meteor, unknown) as a learned embedding added before the head.
4. **Where.** The Mac for the probe and the top-stage fine-tune. The full fine-tune is the AWS job, prepared and waiting.
5. **The gate** (from the plan): classifier A beats the shape-column baseline on recall at 1% false-positive rate on gold, and does not collapse on the held-out series. Judged when gold exists.

## Acceptance criteria (EARS)

**R1. Data**
1. THE training set SHALL contain only crops from plates that hold no gold-pool crop. A test SHALL check this on the built set.
2. THE split SHALL be by plate, fixed by the plate id.
3. THE image pipeline SHALL be deterministic for evaluation and SHALL be recorded in the model card.

**R2. Baseline**
1. THE baseline SHALL use only DASCH's columns of the detection (shape and its ratio to the plate's stars of similar brightness), SHALL be fitted on the training split, and SHALL be scored on the same data as the image model.

**R3. Model and training**
1. THE probe SHALL train a logistic head on frozen encoder features. THE fine-tune SHALL unfreeze only the last stage, at a learning rate at most a tenth of the head's.
2. AUGMENTATION SHALL be rotations by 90 degrees, flips and mild Gaussian noise. No colour jitter.
3. THE output SHALL be calibrated by temperature scaling on the validation split.
4. TRAINING SHALL be seeded and resumable, and SHALL write its config, metrics and checkpoints to a run directory, as E1 does.

**R4. Evaluation**
1. THE harness SHALL score the baseline, the probe and the fine-tuned model on gold, with precision-recall AUC and recall at 1% false-positive rate, each with a bootstrap interval over plates, broken out by series and by decade, and with the expected calibration error.
2. THE held-out-series test SHALL train without one plate series and score on that series only.
3. WITHOUT gold, THE report SHALL score on the weak labels of the validation plates, and SHALL say in its first line that this is not the gate.

**R5. AWS**
1. `infra/aws/` SHALL hold the launch script, the IAM policy (least privilege: one S3 prefix, CloudWatch logs, one training job), a budget-alarm step that runs first, a teardown checklist and a cost estimate. NOTHING SHALL be launched in this sprint.

**R6. Rules**
1. `ml/` SHALL import `data` and `l1` only (the existing layer rule). Torch and torchvision SHALL stay in the `ml` group.
2. TESTS SHALL NOT download weights or call the network: they use a tiny random encoder.
