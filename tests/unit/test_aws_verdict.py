"""S15's AWS request: printed by default, budget-gated, spot, checkpointed, and no endpoint."""
import importlib.util
import json
import py_compile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "infra" / "aws" / "verdict"


def load():
    spec = importlib.util.spec_from_file_location("verdict_launch", ROOT / "launch.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_request_is_spot_checkpointed_and_creates_no_endpoint(tmp_path):
    m = load()
    req = m.request("bucket", "arn:aws:iam::123:role/x", "us-east-1", "ml.g5.xlarge", 2.0, "model",
                    "s3://bucket/data/", "s3://bucket/code.tar.gz")
    assert req["EnableManagedSpotTraining"] is True and req["StoppingCondition"]["MaxRuntimeInSeconds"] == 7200
    assert req["CheckpointConfig"]["S3Uri"].endswith("/checkpoints/")
    assert req["HyperParameters"]["sagemaker_program"] == "train_entry.py"
    assert "Endpoint" not in json.dumps(req) and "create_endpoint" not in json.dumps(req)
    bundle = m.bundle(tmp_path / "source.tar.gz")
    import tarfile

    with tarfile.open(bundle) as tar:
        assert set(tar.getnames()) == {"train_entry.py", "requirements.txt"}
    py_compile.compile(str(ROOT / "train_entry.py"), doraise=True)
