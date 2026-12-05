# Tasks: S12 classifier A

- [x] 1. Training cutouts on gold-disjoint plates (`computers cutouts plan-train`, `pull --train`, `crops --train`)
  - _R1.1_
- [x] 2. The dataset: weak classes, plate split, the image pipeline (`ml/cutout_clf/data.py`)
  - _R1_
- [x] 3. The shape-column baseline (`ml/cutout_clf/baseline.py`)
  - _R2_
- [x] 4. The model, the probe, the fine-tune and temperature scaling (`ml/cutout_clf/model.py`, `train.py`)
  - _R3_
- [x] 5. The evaluation harness: gold when it exists, weak validation otherwise, held-out series (`ml/cutout_clf/evaluate.py`)
  - _R4_
- [x] 6. Run on the Mac: baseline, probe, fine-tune; the interim report
- [x] 7. The AWS job prepared, not launched (`infra/aws/`)
  - _R5_
- [x] 8. Model card, decision record `0015`, docs, exit checks, report
- [ ] 9. **Yours:** gold labels (Sprint 11), then the gate run; the AWS go
