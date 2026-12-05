"""Build, and only with --go submit, the SageMaker training job for classifier A's full fine-tune.

Prepared in Sprint 12 and never run. Without --go it prints the request and exits, so a reader can check every field.
It needs boto3 and your AWS credentials in the environment (never in this file). The budget alarm comes first
(infra/aws/README.md step 1).

    python infra/aws/launch_classifier_a.py --bucket my-bucket --role-arn arn:aws:iam::123456789012:role/computers-train
    python infra/aws/launch_classifier_a.py ... --go
"""
from __future__ import annotations

import argparse
import json
import sys
import time

PREFIX = "computers/classifier-a"
# The AWS deep-learning PyTorch training image; check the current tag for your region before running.
IMAGE = "763104351884.dkr.ecr.{region}.amazonaws.com/pytorch-training:2.6-gpu-py312"


def request(bucket: str, role_arn: str, region: str, instance: str, max_hours: float) -> dict:
    name = f"computers-classifier-a-{time.strftime('%Y%m%d-%H%M%S')}"
    return {
        "TrainingJobName": name,
        "RoleArn": role_arn,
        "AlgorithmSpecification": {"TrainingImage": IMAGE.format(region=region), "TrainingInputMode": "File"},
        # The prebuilt PyTorch image runs `sagemaker_program` from the code bundle. The bundle and its entry script are
        # not written yet: they come with your go (README, "Not yet written").
        "HyperParameters": {"sagemaker_program": "train_entry.py", "sagemaker_submit_directory": f"s3://{bucket}/{PREFIX}/code/source.tar.gz",
                            "encoder": "convnext_tiny", "unfreeze": "all", "epochs": "20", "lr_head": "0.001", "lr_body": "0.0001", "seed": "0"},
        "InputDataConfig": [{"ChannelName": "train", "DataSource": {"S3DataSource": {
            "S3DataType": "S3Prefix", "S3Uri": f"s3://{bucket}/{PREFIX}/train/", "S3DataDistributionType": "FullyReplicated"}}}],
        "OutputDataConfig": {"S3OutputPath": f"s3://{bucket}/{PREFIX}/output/"},
        "CheckpointConfig": {"S3Uri": f"s3://{bucket}/{PREFIX}/checkpoints/", "LocalPath": "/opt/ml/checkpoints"},
        "ResourceConfig": {"InstanceType": instance, "InstanceCount": 1, "VolumeSizeInGB": 30},
        "EnableManagedSpotTraining": True,
        "StoppingCondition": {"MaxRuntimeInSeconds": int(max_hours * 3600), "MaxWaitTimeInSeconds": int(max_hours * 3600 * 2)},
        "Tags": [{"Key": "project", "Value": "computers"}, {"Key": "sprint", "Value": "S12"}],
    }  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--role-arn", required=True)
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--instance", default="ml.g5.xlarge")
    ap.add_argument("--max-hours", type=float, default=2.0)
    ap.add_argument("--go", action="store_true", help="actually submit the job (costs money)")
    a = ap.parse_args()
    req = request(a.bucket, a.role_arn, a.region, a.instance, a.max_hours)
    print(json.dumps(req, indent=1))
    if not a.go:
        print("\nNot submitted. Check the request, make sure the budget alarm exists, then add --go.", file=sys.stderr)
        return 0
    import boto3  # imported only when submitting

    boto3.client("sagemaker", region_name=a.region).create_training_job(**req)
    print(f"submitted {req['TrainingJobName']}; watch it in CloudWatch, and run the teardown checklist when it ends", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
