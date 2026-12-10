from __future__ import annotations

from pathlib import Path

from app.consistency import consistency_summary, match_paper_spec, scan_repository


def _write_repo(root: Path, *, with_metric: bool = True) -> Path:
    repo = root / "repository"
    repo.mkdir(parents=True)
    (repo / "main.py").write_text(
        "import torch\n"
        "def main():\n"
        "    print('accuracy=0.93' if True else '')\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
        if with_metric
        else "import torch\nprint('hello')\n",
        encoding="utf-8",
    )
    (repo / "requirements.txt").write_text("torch\nnumpy\n", encoding="utf-8")
    (repo / "README.md").write_text(
        "Trained on CIFAR-10 with batch size 128 and fixed seed.\n",
        encoding="utf-8",
    )
    return repo


def _spec() -> dict:
    return {
        "requirements": [
            {"id": "req-01", "kind": "METHOD", "claim": "模型有训练入口", "section": "", "status": "unverified", "notes": ""},
            {"id": "req-02", "kind": "DATA", "claim": "使用 CIFAR-10 数据集", "section": "", "status": "unverified", "notes": ""},
            {"id": "req-03", "kind": "METRIC", "claim": "输出 accuracy 指标", "section": "", "status": "unverified", "notes": ""},
            {"id": "req-04", "kind": "PROTOCOL", "claim": "batch size 128", "section": "", "status": "unverified", "notes": ""},
            {"id": "req-05", "kind": "REPRODUCIBILITY", "claim": "依赖与随机种子可复现", "section": "", "status": "unverified", "notes": ""},
        ],
        "metrics": [{"name": "accuracy", "value": 0.93, "tolerance": 0.01, "notes": ""}],
    }


def test_match_paper_spec_marks_evidence_statuses(tmp_path: Path):
    repo = _write_repo(tmp_path)
    result = match_paper_spec(_spec(), scan_repository(repo))
    by_id = {item["id"]: item["status"] for item in result["requirements"]}
    assert by_id["req-01"] == "verified"
    assert by_id["req-03"] == "verified"
    assert result["counts"]["mismatch"] == 0
    assert result["entrypoints"]


def test_match_paper_spec_flags_missing_metric(tmp_path: Path):
    repo = _write_repo(tmp_path, with_metric=False)
    result = match_paper_spec(_spec(), scan_repository(repo))
    by_id = {item["id"]: item["status"] for item in result["requirements"]}
    assert by_id["req-03"] == "mismatch"
    assert "不一致" in consistency_summary(result)
