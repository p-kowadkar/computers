# 0015. Classifier A, the cutout classifier: Mac-side build and the waiting gate

Date: 2026-11-27. Spec: `.kiro/specs/s12-classifier-a/`. Status: **built and trained on the Mac on weak labels; the gate waits for your gold labels, and the AWS job waits for your go.**

## Done

- 300 more cutouts pulled for training on M44 plates that no gold cutout uses (public API, none failed, about 1.6 GB raw), giving 5,598 crops: weak star 2,437, defect 1,374, blend 332, none 1,455. Training plates (300) and gold plates (144) do not overlap, and the training run refuses to start if they do.
- The shape-column baseline, the probe on frozen ConvNeXt-Tiny features, the last-stage fine-tune and temperature scaling, in the plan's order. The run took under two minutes on the Mac.
- The evaluation harness: PR-AUC for defects and recall at 1% false-positive rate with intervals over plates, per series and decade, calibration error, the held-out-series test. It scores gold automatically when gold labels exist.

## Interim result (weak labels, NOT the gate)

On 742 validation crops from 54 plates: fine-tuned recall at 1% FPR 0.256 (0.136 to 0.430) against 0.146 (0.113 to 0.324) for the shape columns; PR-AUC 0.803 against 0.757. The fine-tune leads on every overall number, and every interval overlaps. That says the image adds something over the columns in reproducing DASCH's flags. It does not say the model finds defects, because the flags themselves are noisy.

## Found on the way

- **A plate-id bug.** Splitting an exposure id at its first `e` broke series names that contain one (`ee02392e0s0` became an empty plate, `dnr` was fine by luck). It made one training plate look like a gold plate. The plate is now read with a pattern, and a test covers `ee` and `dnr`.
- **torchvision's ConvNeXt applies its LayerNorm before flattening.** Reusing the parts in the other order fails; fixed.
- **The validation loss was still falling at epoch 8.** More epochs, or the full fine-tune on AWS, may help. Not tuned here, because tuning on weak labels would fit DASCH's flags.

## Waiting

1. **Your gold labels** (Sprint 11): 1,500 or more in the review UI. Then `computers review labels` and `computers ml classifier-a` judge the gate.
2. **The AWS job** (plan: "first AWS training job"): prepared in `infra/aws/` with the budget alarm first, a least-privilege role, managed spot and a teardown list, estimated under 2 US dollars. It needs your AWS account set up and your go. I have not run anything on AWS and have no AWS credentials.

## Not done

Classifier A is not in the crew's packet (block 5) until the gate passes. Version 2 (neighbour crops from the same plate) waits for v1's errors, as the plan says.
