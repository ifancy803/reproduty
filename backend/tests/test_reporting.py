from app.reporting import extract_metrics


def test_extracts_metric_within_tolerance():
    result = extract_metrics(
        "training finished\naccuracy=0.934\n",
        {"accuracy": 0.93},
        {"accuracy": 0.01},
    )
    assert result[0]["observed_value"] == 0.934
    assert result[0]["passed"] is True


def test_reports_missing_metric_as_failed():
    result = extract_metrics(
        "training finished without metrics\n",
        {"accuracy": 0.93},
        {"accuracy": 0.01},
    )
    assert result[0]["observed_value"] is None
    assert result[0]["passed"] is False


def test_metric_outside_tolerance_fails():
    result = extract_metrics(
        "accuracy: 0.71\n",
        {"accuracy": 0.93},
        {"accuracy": 0.01},
    )
    assert result[0]["passed"] is False


def test_extracts_multiple_metrics():
    result = extract_metrics(
        "accuracy=0.934\nf1=0.812\nauc: 0.901\n",
        {"accuracy": 0.93, "f1": 0.81, "auc": 0.90},
        {"accuracy": 0.01, "f1": 0.01, "auc": 0.01},
    )
    assert [item["name"] for item in result] == ["accuracy", "f1", "auc"]
    assert all(item["passed"] for item in result)


def test_one_missing_metric_fails_the_metric_but_keeps_others():
    result = extract_metrics(
        "accuracy=0.934\nf1=0.812\n",
        {"accuracy": 0.93, "f1": 0.81, "auc": 0.90},
        {"accuracy": 0.01, "f1": 0.01, "auc": 0.01},
    )
    assert result[0]["passed"] is True
    assert result[1]["passed"] is True
    assert result[2]["observed_value"] is None
    assert result[2]["passed"] is False


def test_extracts_scientific_notation():
    result = extract_metrics(
        "loss=1.25e-3\n",
        {"loss": 0.0012},
        {"loss": 0.0001},
    )
    assert result[0]["observed_value"] == 0.00125
    assert result[0]["passed"] is True


def test_metric_name_is_regex_escaped():
    result = extract_metrics(
        "accuracy@1=0.91\n",
        {"accuracy@1": 0.9},
        {"accuracy@1": 0.02},
    )
    assert result[0]["observed_value"] == 0.91
    assert result[0]["passed"] is True


def test_extracts_metric_from_json_output():
    result = extract_metrics(
        'final summary: {"accuracy": 0.934, "loss": 0.21}',
        {"accuracy": 0.93},
        {"accuracy": 0.01},
    )
    assert result[0]["observed_value"] == 0.934
    assert result[0]["passed"] is True
