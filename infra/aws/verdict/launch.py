"""Build, and only with --go submit, the SageMaker LoRA job for Cannon's student (S15).

Nothing runs at import. Without --go it prints the request. It needs boto3 and the owner's AWS credentials in the
environment (never in this file), a budget alarm already created, and the data bundle written by `student-dry-run`.

    python infra/aws/verdict/launch.py --bucket my-bucket --role-arn arn:... --account-id 123456789012 \
        --budget-name computers-monthly --data-dir data/runs/student-v0/data
    python infra/aws/verdict/launch.py ... --go
"""
from __future__ import annotations

import argparse
import json
import sys
import tarfile
import time
from pathlib import Path

PREFIX = "computers/verdict-student"
IMAGE = "763104351884.dkr.ecr.{region}.amazonaws.com/pytorch-training:2.6-gpu-py312"


def request(bucket: str, role_arn: str, region: str, instance: str, max_hours: float, model_id: str,
            data_s3: str, code_s3: str) -> dict:  # fmt: skip
    name = f"computers-verdict-{time.strftime('%Y%m%d-%H%M%S')}"
    return {
        "TrainingJobName": name,
        "RoleArn": role_arn,
        "AlgorithmSpecification": {"TrainingImage": IMAGE.format(region=region), "TrainingInputMode": "File"},
        "HyperParameters": {
            "model_id": model_id, "max_seq_length": "4096", "epochs": "2", "learning_rate": "0.0002",
            "use_qlora": "1", "sagemaker_program": "train_entry.py",
            "sagemaker_submit_directory": code_s3,
        },
        "InputDataConfig": [{"ChannelName": "train", "DataSource": {"S3DataSource": {
            "S3DataType": "S3Prefix", "S3Uri": data_s3, "S3DataDistributionType": "FullyReplicated"}}}],
        "OutputDataConfig": {"S3OutputPath": f"s3://{bucket}/{PREFIX}/output/"},
        "CheckpointConfig": {"S3Uri": f"s3://{bucket}/{PREFIX}/checkpoints/", "LocalPath": "/opt/ml/checkpoints"},
        "ResourceConfig": {"InstanceType": instance, "InstanceCount": 1, "VolumeSizeInGB": 60},
        "EnableManagedSpotTraining": True,
        "StoppingCondition": {"MaxRuntimeInSeconds": int(max_hours * 3600), "MaxWaitTimeInSeconds": int(max_hours * 3600 * 2)},
        "Tags": [{"Key": "project", "Value": "computers"}, {"Key": "sprint", "Value": "S15"}],
    }


def bundle(dest: str | Path) -> Path:
    """The code channel: the entry script and its requirements."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(dest, "w:gz") as tar:
        for name in ("train_entry.py", "requirements.txt"):
            tar.add(Path(__file__).with_name(name), arcname=name)
    return dest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--role-arn", required=True)
    ap.add_argument("--account-id", required=True, help="the account that owns the budget alarm")
    ap.add_argument("--budget-name", required=True, help="an existing budget alarm; create it before the first job")
    ap.add_argument("--data-dir", required=True, help="directory with train.jsonl and valid.jsonl")
    ap.add_argument("--model-id", default="unsloth/gemma-4-E4B-it")
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--instance", default="ml.g5.xlarge")
    ap.add_argument("--max-hours", type=float, default=2.0)
    ap.add_argument("--go", action="store_true", help="actually upload and submit (costs money)")
    a = ap.parse_args()
    data = Path(a.data_dir)
    if not (data / "train.jsonl").is_file():
        print(f"{data} has no train.jsonl; run `computers ml student-dry-run` first", file=sys.stderr)
        return 2
    code = bundle(Path("/tmp") / "computers-verdict-source.tar.gz")
    req = request(a.bucket, a.role_arn, a.region, a.instance, a.max_hours, a.model_id,
                  f"s3://{a.bucket}/{PREFIX}/data/", f"s3://{a.bucket}/{PREFIX}/code/source.tar.gz")
    print(json.dumps(req, indent=1))
    print(f"code bundle {code}; budget {a.budget_name} in account {a.account_id} must exist before --go", file=sys.stderr)
    if not a.go:
        print("Not submitted. Check the request, the budget alarm and the model licence, then add --go.", file=sys.stderr)
        return 0
    import boto3

    boto3.client("budgets", region_name=a.region).describe_budget(AccountId=a.account_id, BudgetName=a.budget_name)
    s3 = boto3.client("s3", region_name=a.region)
    s3.upload_file(str(code), a.bucket, f"{PREFIX}/code/source.tar.gz")
    for name in ("train.jsonl", "valid.jsonl", "test.jsonl"):
        p = data / name
        if p.is_file():
            s3.upload_file(str(p), a.bucket, f"{PREFIX}/data/{name}")
    boto3.client("sagemaker", region_name=a.region).create_training_job(**req)
    print(f"submitted {req['TrainingJobName']}; no endpoint is created; run the teardown checklist when it ends", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
