"""Bench history (S19): numbers are read from reports with their source, and missing reports stay missing."""
import json

from computers.bench import history as H


def put(tmp_path, name, obj):
    d = tmp_path / "reports"
    d.mkdir(exist_ok=True)
    (d / name).write_text(json.dumps(obj))


def minimal():
    return {
        "bench-l1.json": {"configs": {"raw": {"scatter": {"within": 0.12}, "false_alarms": {"0.3": {"per_1000": 19.4}}, "crossings": []}}},
        "bench-triggers-chosen.json": {"parameters": {"return_points": 5, "return_recovery": 0.25},
                                       "default": {"false_alarms": {"dip": {"survive": 1, "hosts": 361, "per_1000": 2.77}},
                                                   "completeness": {"right_type": {"dip": [10, 20]}}}},
        "bench-l2.json": {"variants": {"plain": {"auc": 0.979}}},
        "topology.json": {"budget": {"selected": 17}, "tiles": {"m44": {"stars_in": 444, "reached_l2": 22, "l1_stops": {"no_trigger": 1}}}},
        "l3bench.json": {"arms": {"judge": {"balanced_accuracy": 0.595, "recall": 0.19, "specificity": 1.0}}},
        "l3bench-judge-v0.json": {"spent_usd": 0.38, "arms": {"judge-v1-no-block-2": {"balanced_accuracy": 0.836, "recall": 0.698, "specificity": 0.973}}},
    }


def test_history_reads_each_report_with_its_source_and_is_deterministic(tmp_path):
    for name, obj in minimal().items():
        put(tmp_path, name, obj)
    h = H.collect(tmp_path)
    by_metric = {r.metric: r for r in h.rows}
    assert by_metric["plain AUC"].value == 0.979 and by_metric["plain AUC"].source == "bench-l2.json"
    assert by_metric["dip false alarms that survive"].note == "1 of 361 hosts"
    assert by_metric["judge-v1-no-block-2 specificity"].value == 0.973
    assert by_metric["m44 L1 stops"].value == '{"no_trigger": 1}'
    assert any("E1 was cut" in n for n in h.notes) and any("debate" in n for n in h.notes)
    assert H.render_markdown(h) == H.render_markdown(H.collect(tmp_path))
    assert "`bench-l2.json`" in H.render_markdown(h) and "not-real" not in H.render_markdown(h)


def test_missing_reports_are_named_and_never_replaced(tmp_path):
    h = H.collect(tmp_path)
    assert h.rows == [] and set(h.missing) == set(H.DATES)
    text = H.render_markdown(h)
    assert "not present" in text and "E1 was cut" in text and "not filled in" in text
