from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .utils import truncate_text


SCAN_CODE_LIMIT = 400_000
SCAN_FILES_LIMIT = 300
CODE_EXTENSIONS = {
    ".py",
    ".sh",
    ".bash",
    ".yml",
    ".yaml",
    ".json",
    ".toml",
    ".cfg",
    ".md",
    ".txt",
    ".ipynb",
}
ENTRYPOINT_HINTS = (
    "main.py",
    "train.py",
    "evaluate.py",
    "eval.py",
    "inference.py",
    "run.sh",
    "run.py",
    "cli.py",
)
DEPENDENCY_FILES = (
    "requirements.txt",
    "environment.yml",
    "environment.yaml",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
)
PROTOCOL_TERMS = (
    "seed",
    "epoch",
    "learning rate",
    "batch size",
    "optimizer",
    "scheduler",
    "lr",
    "train split",
    "test split",
)


def _readable_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in CODE_EXTENSIONS


def scan_repository(root: Path) -> dict[str, Any]:
    root = root.resolve()
    files: list[dict[str, Any]] = []
    code_parts: list[str] = []
    readme_text = ""
    total_bytes = 0
    for path in sorted(root.rglob("*")):
        if path.name == ".git" or ".git" in path.parts:
            continue
        if not path.is_file():
            continue
        if len(files) >= SCAN_FILES_LIMIT:
            break
        relative = path.relative_to(root).as_posix()
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        files.append({"path": relative, "size": size})
        if path.name.lower().startswith(("readme", "README")):
            readme_text += f"\n# {relative}\n"
        if not _readable_file(path):
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if total_bytes < SCAN_CODE_LIMIT:
            code_parts.append(f"\n# {relative}\n{content[:100_000]}")
            total_bytes += len(content)
        if path.name.lower().startswith("readme"):
            readme_text += content

    code_text = truncate_text("\n".join(code_parts), SCAN_CODE_LIMIT)
    tree_text = "\n".join(item["path"] for item in files)
    entrypoints = [
        item["path"]
        for item in files
        if any(item["path"].lower().endswith(hint) for hint in ENTRYPOINT_HINTS)
    ]
    dependencies = [
        item["path"]
        for item in files
        if any(item["path"].lower().endswith(name) for name in DEPENDENCY_FILES)
    ]
    return {
        "files": files,
        "file_count": len(files),
        "tree_text": tree_text,
        "code_text": code_text,
        "readme_text": truncate_text(readme_text, 200_000),
        "entrypoints": entrypoints,
        "dependency_files": dependencies,
        "protocol_hits": _protocol_hits(code_text, readme_text),
    }


def _protocol_hits(code_text: str, readme_text: str) -> list[str]:
    haystack = f"{code_text}\n{readme_text}".lower()
    return [term for term in PROTOCOL_TERMS if term in haystack]


def _tokens(value: str) -> set[str]:
    return {
        token.strip(".,;:()[]{}\"'")
        for token in re.split(r"[^0-9a-zA-Z_.+-]+", value.lower())
        if len(token.strip(".,;:()[]{}\"'")) >= 2
    }


def _claim_numbers(claim: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", claim)


def _metric_names(spec: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for item in spec.get("metrics") or []:
        name = str(item.get("name") or "").strip().lower()
        if name:
            names.add(name)
    for requirement in spec.get("requirements") or []:
        kind = str(requirement.get("kind") or "").upper()
        if kind in {"METRIC", "CLAIM"}:
            names.update(_tokens(str(requirement.get("claim") or "")))
    return names


def match_paper_spec(spec: dict[str, Any], scan: dict[str, Any]) -> dict[str, Any]:
    haystack = f"{scan.get('tree_text', '')}\n{scan.get('code_text', '')}\n{scan.get('readme_text', '')}".lower()
    metric_names = _metric_names(spec)
    updated: list[dict[str, Any]] = []
    findings: list[dict[str, str]] = []
    for requirement in spec.get("requirements") or []:
        kind = str(requirement.get("kind") or "CLAIM").upper()
        claim = str(requirement.get("claim") or "")
        claim_tokens = _tokens(claim)
        numbers = _claim_numbers(claim)

        if kind == "METHOD":
            status = "verified" if scan.get("entrypoints") else "unclear"
        elif kind == "DATA":
            found = any(token in haystack for token in claim_tokens if len(token) > 3)
            status = "verified" if found else "unclear"
        elif kind == "METRIC":
            found = any(name in haystack for name in metric_names) or any(
                token in haystack for token in claim_tokens if len(token) > 3
            )
            status = "verified" if found else "mismatch"
        elif kind == "PROTOCOL":
            found = any(term in haystack for term in PROTOCOL_TERMS)
            status = "verified" if found else "unclear"
        elif kind == "REPRODUCIBILITY":
            found = bool(scan.get("dependency_files")) or bool(scan.get("protocol_hits"))
            status = "verified" if found else "unclear"
        else:
            found_number = any(number in haystack for number in numbers if len(number) > 2)
            found_metric = any(name in haystack for name in metric_names)
            if found_number or found_metric:
                status = "verified"
            elif numbers:
                status = "mismatch"
            else:
                status = "unclear"

        entry = dict(requirement)
        entry["status"] = status
        if status != "verified":
            entry["notes"] = (
                str(entry.get("notes") or "") + "｜仓库扫描未找到对应证据"
            ).strip("｜")
        updated.append(entry)
        findings.append(
            {
                "id": str(entry.get("id") or ""),
                "kind": kind,
                "status": status,
                "claim": claim[:200],
            }
        )

    counts = {"verified": 0, "mismatch": 0, "unclear": 0, "unverified": 0}
    for entry in updated:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    return {
        "requirements": updated,
        "findings": findings,
        "counts": counts,
        "entrypoints": scan.get("entrypoints") or [],
        "dependency_files": scan.get("dependency_files") or [],
        "protocol_hits": scan.get("protocol_hits") or [],
    }


def consistency_summary(result: dict[str, Any]) -> str:
    counts = result.get("counts") or {}
    lines = [
        "论文-代码一致性检查",
        f"已核验 {counts.get('verified', 0)} 项，"
        f"不一致 {counts.get('mismatch', 0)} 项，"
        f"待确认 {counts.get('unclear', 0)} 项。",
    ]
    entrypoints = result.get("entrypoints") or []
    if entrypoints:
        lines.append(f"入口文件：{', '.join(entrypoints[:6])}")
    dependencies = result.get("dependency_files") or []
    if dependencies:
        lines.append(f"依赖文件：{', '.join(dependencies[:6])}")
    for finding in (result.get("findings") or [])[:8]:
        lines.append(f"- [{finding.get('status')}] {finding.get('claim', '')}")
    return "\n".join(lines)
