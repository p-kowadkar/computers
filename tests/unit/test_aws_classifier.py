"""S12's AWS entry and code bundle are written; the request still has no endpoint."""
import importlib.util
import json
import py_compile
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "infra" / "aws"


def load():
    spec = importlib.util.spec_from_file_location("classifier_launch", ROOT / "launch_classifier_a.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_bundle_has_the_package_and_entry_and_the_request_has_no_endpoint(tmp_path):
    m = load()
    req = m.request("bucket", "arn:role", "us-east-1", "ml.g5.xlarge", 2.0)
    assert "Endpoint" not in json.dumps(req) and req["EnableManagedSpotTraining"] is True
    bundle = m.bundle(tmp_path / "source.tar.gz")
    with tarfile.open(bundle) as tar:
        names = tar.getnames()
    assert "train_entry.py" in names and "computers/ml/cutout_clf/train.py" in names
    assert not any("__pycache__" in n for n in names)
    py_compile.compile(str(ROOT / "classifier_train_entry.py"), doraise=True)
