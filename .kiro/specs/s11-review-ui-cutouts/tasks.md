# Tasks: S11 the review UI and the cutout sets

- [x] 1. Spike: one cutout through the raw API (`scripts/s11_cutout_spike.py`)
- [x] 2. FITS reader and TAN projection (`data/fits.py`), with an astropy parity test
  - _R2_
- [x] 3. The cutout call in the client, cached; format errors not stored
  - _R1_
- [x] 4. Cutout plan and pull (`data/cutouts.py`, `computers pull --stage cutouts`)
  - _R1.3, decision 1_
- [x] 5. Crops, location and weak labels; `cutouts` schema v2
  - _R3, R4.1, R7.1_
- [x] 6. The gold pool
  - _R4.2_
- [x] 7. The review UI and `computers review serve|labels`
  - _R5_
- [x] 8. Pull the real cutouts, build the crops and the pool, write the data card
  - _R6_
- [x] 9. Docs, plan, exit checks, report.
- [ ] 10. **Yours:** label 1,500 or more crops in the review UI, then `computers review labels` and `computers cutouts card`.
