# Model card: classifier-a-v0

**What it is.** A cutout classifier (Track A, plan 9.2): given a 64 by 64 crop of one DASCH detection, the probability that it is a real stellar image rather than a plate defect. ConvNeXt-Tiny with torchvision's ImageNet weights (`IMAGENET1K_V1`), the series kind (narrow, patrol, meteor, unknown) as an 8-dimensional embedding beside the pooled features, and a linear head. Code: `src/computers/ml/cutout_clf/`. Run: `uv run --group ml computers ml classifier-a`.

**Image pipeline (version 1).** The crop's robust z-score (median and 1.4826 times the MAD), clipped to -5 and 200 and squashed by `asinh(z / 3) / asinh(200 / 3)`, one channel repeated to three, resized bilinearly to 128 by 128, ImageNet-normalised. Augmentation in training: rotations by 90 degrees, flips, Gaussian noise of 0.01. No colour jitter.

**Training.** Weak labels only: positive is a weak `star` (BFLAGS `GOOD_STAR`, no rejecting L1 tag), negative a weak `defect` (`SUSPECTED_DEFECT`, `LARGE_DRAD`) or `blend`. 4,143 crops from 300 M44 plates that hold no gold crop, split by plate: 3,401 crops on 246 plates to train, 742 on 54 to validate. In the plan's order:

1. The shape-column baseline: a logistic regression on `fwhm_image`, `ellipticity`, each as a ratio to the plate's stars within 1 mag, and the magnitude offset from them.
2. The probe: a logistic regression on the frozen 768-dimensional features and the series kind.
3. The fine-tune: the last ConvNeXt stage (14.3 million parameters) and the head, AdamW at 1e-4 and 1e-3, class-balanced loss, 8 epochs of about 7 s each on the Mac GPU. The validation loss was still falling at epoch 8 (0.487).
4. Temperature scaling on the validation plates: 0.95 for the fine-tune, 2.44 for the probe.

**Results so far: weak labels only, not the gate.**

| Method | PR-AUC for defects | Recall at 1% FPR | Calibration error |
|---|---|---|---|
| Shape-column baseline | 0.757 (0.707 to 0.817) | 0.146 (0.113 to 0.324) | 0.066 |
| Probe | 0.771 (0.712 to 0.825) | 0.189 (0.122 to 0.270) | 0.061 |
| Fine-tuned | 0.803 (0.745 to 0.864) | 0.256 (0.136 to 0.430) | 0.054 |

742 validation crops (441 weak real, 301 weak defect), 95% intervals over plates. The intervals of the baseline and the fine-tune overlap. These numbers measure agreement with DASCH's own flags, which are noisy by construction, so they cannot show that the model is right.

**The gate (plan 9.2)** is recall at 1% false-positive rate on **gold**, against the baseline, and no collapse on a held-out series. It is not judged yet, because no gold label exists. `computers review labels` then `computers ml classifier-a` scores it.

**Limits.**
- One tile (M44), mostly the cluster and three nearby fields: crowded, and not the T CrB or Tabby skies.
- The weak labels are noisy. A model that learns them well may learn DASCH's flags and not plate defects.
- Per-series validation groups hold 30 to 90 crops, so per-series numbers are noise.
- The full fine-tune (every stage) is the AWS job, prepared and not run (`infra/aws/`).
- The ImageNet weights are torchvision's; their terms are the torchvision model terms.
