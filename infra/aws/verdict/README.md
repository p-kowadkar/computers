# AWS: the verdict student's LoRA/QLoRA run (S15)
**Status: prepared, not launched.** The owner's AWS session token was expired when this was prepared, and the full teacher dataset does not exist yet. Nothing here creates an endpoint.
## Before --go
1. Gold labels (S11) and a live teacher pass (S13), with a dataset card and a measured teacher error rate.
2. A student chosen in the S14 bake-off, with its licence recorded in `NOTICE`.
3. `computers ml student-dry-run --iters 20` (or the full run) to write `train.jsonl` and `valid.jsonl`.
4. A budget alarm in the account, an S3 bucket, and the least-privilege role from `../iam-policy.json` adapted to the `computers/verdict-student/` prefix.
5. AWS credentials refreshed in the owner's terminal.
## Run
```
python infra/aws/verdict/launch.py --bucket <bucket> --role-arn <role> --account-id <account> \
  --budget-name computers-monthly --data-dir data/runs/student-v0/data
# check the printed request, then append --go
```
The launcher checks the budget, uploads the code bundle and data, and submits a managed-spot job with a 2-hour stop condition and S3 checkpoints. It prints the job name and creates no endpoint.
## Cost
One `ml.g5.xlarge` for about 1 to 2 hours, managed spot: roughly 1 to 3 US dollars, plus cents for S3. The budget alarm is 5 US dollars.
## Teardown
The job ends by itself. Copy `output/model.tar.gz` back, delete `data/` and `checkpoints/` from S3, delete the role when the sprint is done, and keep the budget. The adapter is evaluated locally with `computers ml bakeoff --adapter <path>`.
