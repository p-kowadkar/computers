# AWS: the first training job (classifier A full fine-tune)

**Status: prepared, never launched.** Nothing here has been run. It needs your AWS account, your credentials and your go. The plan's rule: a budget alarm before the first job, no endpoints, and everything torn down after.

## What the job is

The full fine-tune of classifier A (all ConvNeXt-Tiny stages unfrozen), on the weak-labelled training crops, as a SageMaker training job with the PyTorch container, on one GPU, with checkpoints in S3 so a spot interruption resumes. The Mac does the probe and the last-stage fine-tune; this job is the third step of plan 9.2, and mainly a way to have built one end to end (plan 9.2 "Where").

## Cost estimate

| Item | Estimate |
|---|---|
| One `ml.g5.xlarge` (1 A10G GPU) for about 1 hour, managed spot | roughly 0.5 to 1.5 US dollars (on-demand is about 1.4 an hour in us-east-1; check the current price in the console) |
| S3: the training crops (about 100 to 300 MB) and checkpoints | cents |
| CloudWatch logs | cents |

Expected total under 2 US dollars. The budget alarm below is set to 5.

## Steps, in order (each by hand once, as plan 9.4 asks)

1. **Budget alarm first.** Billing, Budgets: a monthly cost budget of 5 US dollars with an email alert at 80% (`budget.json` is the shape). Nothing else until it exists.
2. **S3 bucket**, private, in one region: `s3://<your-bucket>/computers/classifier-a/` with `train/`, `checkpoints/` and `output/`.
3. **IAM execution role** for SageMaker with only `iam-policy.json` attached: read `train/`, write `checkpoints/` and `output/` under that prefix, write its own CloudWatch log group. No other bucket, no other service.
4. **Upload the training crops**: `aws s3 sync data/silver/crops/train s3://<your-bucket>/computers/classifier-a/train/crops` plus the `cutouts` table `data/silver/cutouts/tile=train.parquet`. Not the gold crops: they never train the main run.
5. **Launch**: `python infra/aws/launch_classifier_a.py --bucket <your-bucket> --role-arn <role arn>` prints the training-job request and stops. Add `--go` to submit it. It uses managed spot, a 2-hour stop condition and S3 checkpoints.
6. **Watch** the CloudWatch log stream of the job.
7. **Teardown checklist**: the job ends by itself (no endpoint is ever created); delete `train/` and `checkpoints/` from S3 after copying `output/model.tar.gz` back; delete the role when the sprint is done; keep the budget.

## Not yet written

The in-container entry script (`train_entry.py`, which runs `computers.ml.cutout_clf` with every stage unfrozen and checkpoints to `/opt/ml/checkpoints`) and the code bundle it ships in. They are small, and I write them when you give the go, so they match the training code as it stands then.

## Files

| File | What |
|---|---|
| `iam-policy.json` | The execution role's policy, with `<your-bucket>` to fill in |
| `budget.json` | A 5 US dollar monthly budget with an 80% email alert |
| `launch_classifier_a.py` | Builds the SageMaker `CreateTrainingJob` request; `--go` submits it (needs `boto3`, which is not a project dependency until you decide to run it) |
