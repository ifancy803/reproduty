from __future__ import annotations

from typing import Any


FIXTURES: dict[str, dict[str, Any]] = {
    "success": {
        "title": "成功复现：指标在容差内",
        "description": "示例程序输出 accuracy=0.934，与论文值一致。",
        "fixture_key": "success",
        "repo_url": "fixture://success",
        "paper_url": "https://example.org/paper/success",
        "expected_metrics": {"accuracy": 0.93},
        "metric_tolerances": {"accuracy": 0.01},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 10,
    },
    "metric-mismatch": {
        "title": "指标不一致：结果低于论文值",
        "description": "示例程序正常运行，但 accuracy=0.71，明显低于论文值。",
        "fixture_key": "metric-mismatch",
        "repo_url": "fixture://metric-mismatch",
        "paper_url": "https://example.org/paper/metric-mismatch",
        "expected_metrics": {"accuracy": 0.93},
        "metric_tolerances": {"accuracy": 0.01},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 10,
    },
    "dependency-failure": {
        "title": "依赖缺失：需要人工处理",
        "description": "示例程序引用了缺失依赖，用于展示自动归因与转人工。",
        "fixture_key": "dependency-failure",
        "repo_url": "fixture://dependency-failure",
        "paper_url": "https://example.org/paper/dependency-failure",
        "expected_metrics": {"accuracy": 0.88},
        "metric_tolerances": {"accuracy": 0.01},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 10,
    },
    "timeout": {
        "title": "执行超时：进程被终止",
        "description": "示例程序模拟长时间运行，用于展示超时和人工接管。",
        "fixture_key": "timeout",
        "repo_url": "fixture://timeout",
        "paper_url": "https://example.org/paper/timeout",
        "expected_metrics": {"accuracy": 0.90},
        "metric_tolerances": {"accuracy": 0.02},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 2,
    },
    "cv-deep-learning": {
        "title": "简单 CV 深度学习：TinyVision CNN",
        "description": "在合成 16×16 图像上训练一个小型卷积神经网络并验证分类精度。",
        "fixture_key": "cv-deep-learning",
        "repo_url": "fixture://cv-deep-learning",
        "paper_url": "https://example.org/paper/tinyvision-cnn",
        "expected_metrics": {"accuracy": 0.95},
        "metric_tolerances": {"accuracy": 0.1},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 30,
    },
    "time-series-forecasting": {
        "title": "多指标时间序列：季节性 AR 预测",
        "description": "拟合含趋势、季节项的自回归模型，并用 MAE 与 RMSE 验证复现结果。",
        "fixture_key": "time-series-forecasting",
        "repo_url": "fixture://time-series-forecasting",
        "paper_url": "https://example.org/paper/seasonal-ar-forecasting",
        "expected_metrics": {"mae": 0.019, "rmse": 0.022},
        "metric_tolerances": {"mae": 0.002, "rmse": 0.002},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 20,
    },
}


def fixture_payload(fixture_key: str) -> dict[str, Any]:
    try:
        return dict(FIXTURES[fixture_key])
    except KeyError as exc:
        raise ValueError(f"未知演示样例：{fixture_key}") from exc
