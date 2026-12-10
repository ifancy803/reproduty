from __future__ import annotations

import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from html import unescape
from io import BytesIO
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import Settings
from .llm import LLMClient, get_llm
from .utils import truncate_text


PAPER_TEXT_LIMIT = 160_000
MAX_DOWNLOAD_BYTES = 12 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 30

DATASET_TERMS = (
    "imagenet",
    "cifar",
    "mnist",
    "fashion-mnist",
    "coco",
    "pascal voc",
    "cityscapes",
    "kitti",
    "librispeech",
    "wmt",
    "squad",
    "glue",
    "superglue",
    "wikitext",
    "movielens",
    "pubmed",
    "mimic",
    "openimages",
    "kinetics",
    "audioset",
    "celeba",
    "ffhq",
    "tiny-imagenet",
    "imdb",
    "cifar-10",
    "cifar-100",
)

METRIC_TERMS = (
    "accuracy",
    "top-1",
    "top-5",
    "precision",
    "recall",
    "f1",
    "f1-score",
    "auc",
    "roc-auc",
    "map",
    "bleu",
    "rouge",
    "mae",
    "mse",
    "rmse",
    "psnr",
    "ssim",
    "perplexity",
)


@dataclass
class PaperSource:
    text: str
    source_kind: str
    paper_url: str
    title: str


class PaperError(ValueError):
    pass


def _is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_paper_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise PaperError("论文地址必须是 http(s) URL")
    if parsed.username or parsed.password:
        raise PaperError("论文地址不能包含用户名或密码")
    if parsed.port not in {None, 80, 443}:
        raise PaperError("论文地址只能使用 80/443 端口")
    hostname = parsed.hostname.rstrip(".")
    if not hostname:
        raise PaperError("论文地址缺少主机名")
    try:
        addresses = {
            item[4][0]
            for item in socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        }
    except OSError as exc:
        raise PaperError(f"论文地址无法解析：{hostname}") from exc
    if not addresses:
        raise PaperError("论文地址没有可用的目标地址")
    if any(not _is_public_ip(address) for address in addresses):
        raise PaperError("论文地址指向内网或保留地址，已拒绝")
    return parsed.geturl()


def _strip_html(html: str) -> str:
    for pattern in (
        r"<script[^>]*>.*?</script>",
        r"<style[^>]*>.*?</style>",
        r"<!--.*?-->",
    ):
        html = re.sub(pattern, " ", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<[^>]+>", "\n", html)
    return unescape(html)


def _arxiv_title_and_text(html: str) -> tuple[str, str]:
    title_match = re.search(
        r"<h1[^>]*class=\"title[^\"]*\"[^>]*>(.*?)</h1>",
        html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    title = _strip_html(title_match.group(1)) if title_match else ""
    text = _strip_html(html)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return title.strip(), "\n".join(lines)


def _extract_pdf_text(payload: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency declared in pyproject
        raise PaperError("服务器缺少 PDF 解析组件（pypdf）") from exc
    reader = PdfReader(BytesIO(payload))
    parts: list[str] = []
    for page in reader.pages[:80]:
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        parts.append(page_text)
    return "\n\n".join(parts)


async def fetch_paper(url: str, *, client: httpx.AsyncClient | None = None) -> PaperSource:
    safe_url = validate_paper_url(url)
    owns_client = client is None
    if client is None:
        client = httpx.AsyncClient(
            follow_redirects=False,
            timeout=FETCH_TIMEOUT_SECONDS,
            headers={"User-Agent": "ReproDuty-PaperFetcher/0.1"},
        )
    current = safe_url
    try:
        for _ in range(5):
            response = await client.get(current)
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location:
                    raise PaperError("论文地址返回了无效重定向")
                current = validate_paper_url(str(response.next_request.url.join(location)))
                continue
            response.raise_for_status()
            payload = response.content
            if len(payload) > MAX_DOWNLOAD_BYTES:
                raise PaperError("论文文件超过 12 MB 限制")
            content_type = response.headers.get("content-type", "").lower()
            if "pdf" in content_type or url.lower().endswith(".pdf"):
                return PaperSource(
                    text=truncate_text(_extract_pdf_text(payload), PAPER_TEXT_LIMIT),
                    source_kind="pdf",
                    paper_url=safe_url,
                    title="",
                )
            if "html" in content_type or not content_type:
                decoded = payload.decode("utf-8", errors="replace")
                title, text = _arxiv_title_and_text(decoded)
                return PaperSource(
                    text=truncate_text(text, PAPER_TEXT_LIMIT),
                    source_kind="web",
                    paper_url=safe_url,
                    title=title,
                )
            decoded = payload.decode("utf-8", errors="replace")
            return PaperSource(
                text=truncate_text(decoded, PAPER_TEXT_LIMIT),
                source_kind="text",
                paper_url=safe_url,
                title="",
            )
        raise PaperError("论文地址重定向次数过多")
    except httpx.HTTPError as exc:
        raise PaperError(f"下载论文失败：{exc}") from exc
    finally:
        if owns_client:
            await client.aclose()


def _find_claims(text: str, limit: int = 16) -> list[str]:
    candidates: list[str] = []
    sentences = re.split(r"(?<=[.!?])\s+", text)
    for sentence in sentences:
        cleaned = re.sub(r"\s+", " ", sentence).strip()
        if len(cleaned) < 24 or len(cleaned) > 420:
            continue
        metric_words = "|".join(re.escape(term) for term in METRIC_TERMS)
        if not re.search(
            rf"\d+(?:\.\d+)?\s*(?:%|\b(?:{metric_words})\b)",
            cleaned,
            re.IGNORECASE,
        ):
            continue
        if re.search(
            r"\b(achieve|achieves|obtain|obtains|report|reports|improve|improves|"
            r"outperform|outperforms|reach|reaches|boost|boosts|accuracy|state-of-the-art|sota)\b",
            cleaned,
            re.IGNORECASE,
        ):
            candidates.append(cleaned)
        if len(candidates) >= limit:
            break
    return candidates


def _find_metrics(text: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    pattern = re.compile(
        r"\b(?P<name>acc(?:uracy)?|top-[15]|precision|recall|f1(?:-score)?|"
        r"mae|mse|rmse|bleu|rouge|map|psnr|ssim|auc|perplexity)\b",
        re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        name = match.group("name").lower()
        if name in seen:
            continue
        seen.add(name)
        window = text[match.end() : match.end() + 90]
        value_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:%|\b)", window)
        value = float(value_match.group(1)) if value_match else None
        results.append({"name": name, "value": value, "tolerance": None, "notes": ""})
    return results[:12]


def _find_datasets(text: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    lowered = text.lower()
    for term in DATASET_TERMS:
        if term in lowered:
            found.append({"name": term, "role": "未确认", "notes": "从论文文本中识别", "status": "unverified"})
        if len(found) >= 8:
            break
    return found


def _find_assumptions(text: str) -> list[dict[str, str]]:
    assumptions: list[dict[str, str]] = []
    pattern = re.compile(
        r"[^.\n]*\b(assume|assumption|we set|set to|by default|default|standard setting|"
        r"fixed seed|learning rate|batch size)\b[^.\n]*",
        re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        cleaned = re.sub(r"\s+", " ", match.group(0)).strip(" ,")
        if len(cleaned) >= 8:
            assumptions.append({"text": cleaned, "source": "论文文本"})
        if len(assumptions) >= 10:
            break
    return assumptions


def _fallback_spec(text: str, title: str, source_url: str) -> dict[str, Any]:
    if re.search(r"<[a-zA-Z][^>]*>", text):
        text = _strip_html(text)
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not title:
        for line in text.splitlines():
            candidate = line.strip()
            if 8 <= len(candidate) <= 220 and not candidate.startswith(("http", "arXiv")):
                title = candidate
                break
    requirements: list[dict[str, Any]] = [
        {
            "id": f"req-{index:02d}",
            "kind": kind,
            "claim": claim,
            "section": "",
            "status": "unverified",
            "notes": "规则回退生成，待人工确认",
        }
        for index, (kind, claim) in enumerate(
            [
                ("METHOD", "论文方法在代码仓库中有对应实现"),
                ("DATA", "训练与评测数据可以获取或存在替代数据"),
                ("PROTOCOL", "预处理与训练协议与论文描述一致"),
                ("METRIC", "论文报告的指标可以从运行输出中提取"),
                ("REPRODUCIBILITY", "随机种子、超参数和依赖版本可复现"),
            ],
            start=1,
        )
    ]
    for index, claim in enumerate(_find_claims(text), start=len(requirements) + 1):
        requirements.append(
            {
                "id": f"req-{index:02d}",
                "kind": "CLAIM",
                "claim": claim,
                "section": "",
                "status": "unverified",
                "notes": "自动识别的数值声明",
            }
        )
    summary = cleaned[:800] or "未能从论文提取摘要。"
    return {
        "title": title[:240] or source_url,
        "summary": summary,
        "objective": cleaned[:400] or "待人工确认",
        "datasets": _find_datasets(text),
        "requirements": requirements,
        "metrics": _find_metrics(text),
        "assumptions": _find_assumptions(text),
        "risks": ["自动回退解析的粒度有限，数值声明需要人工核对"],
    }


def _normalise_spec(raw: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return fallback

    def as_text(value: Any, max_len: int) -> str:
        return str(value or "").strip()[:max_len]

    def requirement(item: Any, index: int) -> dict[str, Any]:
        if isinstance(item, str):
            return {
                "id": f"req-{index:02d}",
                "kind": "CLAIM",
                "claim": as_text(item, 500),
                "section": "",
                "status": "unverified",
                "notes": "",
            }
        data = item if isinstance(item, dict) else {}
        return {
            "id": as_text(data.get("id"), 40) or f"req-{index:02d}",
            "kind": as_text(data.get("kind"), 30) or "CLAIM",
            "claim": as_text(data.get("claim"), 500),
            "section": as_text(data.get("section"), 120),
            "status": "unverified",
            "notes": as_text(data.get("notes"), 300),
        }

    requirements = [requirement(item, index) for index, item in enumerate(raw.get("requirements") or [], 1)]
    if not requirements:
        requirements = fallback["requirements"]

    def dataset(item: Any) -> dict[str, Any]:
        data = item if isinstance(item, dict) else {}
        return {
            "name": as_text(data.get("name"), 160),
            "role": as_text(data.get("role"), 160),
            "notes": as_text(data.get("notes"), 400),
            "status": "unverified",
        }

    datasets = [dataset(item) for item in raw.get("datasets") or []]
    if not datasets:
        datasets = fallback["datasets"]

    def metric(item: Any) -> dict[str, Any]:
        data = item if isinstance(item, dict) else {}
        value = data.get("value")
        tolerance = data.get("tolerance")
        try:
            value = None if value is None else float(value)
        except (TypeError, ValueError):
            value = None
        try:
            tolerance = None if tolerance is None else float(tolerance)
        except (TypeError, ValueError):
            tolerance = None
        return {
            "name": as_text(data.get("name"), 80),
            "value": value,
            "tolerance": tolerance,
            "notes": as_text(data.get("notes"), 300),
        }

    metrics = [metric(item) for item in raw.get("metrics") or []]
    if not metrics:
        metrics = fallback["metrics"]

    assumptions: list[dict[str, str]] = []
    for item in raw.get("assumptions") or []:
        if isinstance(item, str):
            assumptions.append({"text": as_text(item, 600), "source": "论文文本"})
        elif isinstance(item, dict):
            assumptions.append(
                {
                    "text": as_text(item.get("text"), 600),
                    "source": as_text(item.get("source"), 200) or "论文文本",
                }
            )
    if not assumptions:
        assumptions = fallback["assumptions"]

    risks = [as_text(item, 500) for item in raw.get("risks") or [] if str(item or "").strip()]
    if not risks:
        risks = fallback["risks"]

    return {
        "title": as_text(raw.get("title"), 240) or fallback["title"],
        "summary": as_text(raw.get("summary"), 2000) or fallback["summary"],
        "objective": as_text(raw.get("objective"), 1000) or fallback["objective"],
        "datasets": datasets,
        "requirements": requirements[:40],
        "metrics": metrics,
        "assumptions": assumptions,
        "risks": risks,
    }


async def build_paper_spec(
    settings: Settings,
    source: PaperSource,
    *,
    llm: LLMClient | None = None,
) -> tuple[dict[str, Any], str]:
    client = llm or get_llm(settings)
    fallback = _fallback_spec(source.text, source.title, source.paper_url)
    try:
        raw = await client.paper_spec(source.text, source.title)
        spec = _normalise_spec(raw, fallback)
        return spec, "llm" if client.mode == "deepseek" else "fallback"
    except Exception:
        return fallback, "fallback"


def paper_spec_payload(
    paper_url: str,
    source_kind: str,
    source_text: str,
    title: str,
    spec: dict[str, Any],
    generated_by: str,
) -> dict[str, Any]:
    return {
        "paper_url": paper_url,
        "paper_title": title or str(spec.get("title") or paper_url),
        "source_kind": source_kind,
        "source_text": truncate_text(source_text, PAPER_TEXT_LIMIT),
        "spec": spec,
        "generated_by": generated_by,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def render_paper_spec_markdown(payload: dict[str, Any]) -> str:
    spec = payload.get("spec") or {}
    lines = [
        f"# 论文要求清单：{payload.get('paper_title') or spec.get('title') or '未命名论文'}",
        "",
        f"- 来源：{payload.get('paper_url') or '手工文本'}",
        f"- 生成方式：{payload.get('generated_by')}",
        "",
        "## 目标",
        "",
        spec.get("objective") or "待确认",
    ]
    for group, key in (("数据集", "datasets"), ("要求", "requirements"), ("指标", "metrics"), ("假设", "assumptions"), ("风险", "risks")):
        items = spec.get(key) or []
        lines.extend(["", f"## {group}", ""])
        if not items:
            lines.append("无。")
            continue
        if key == "requirements":
            for item in items:
                lines.append(f"- [{item.get('status', 'unverified')}] `{item.get('id')}` {item.get('claim', '')}")
        elif key == "datasets":
            for item in items:
                lines.append(f"- {item.get('name', '')}：{item.get('notes', '')}")
        elif key == "metrics":
            for item in items:
                value = item.get("value")
                lines.append(f"- {item.get('name', '')}: {value if value is not None else '未识别'}")
        elif key == "assumptions":
            for item in items:
                lines.append(f"- {item.get('text', '')}")
        else:
            for item in items:
                lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## 说明",
            "",
            "该清单由科研复刻Agent自动生成，发布前需要人工核对数值与章节位置。",
        ]
    )
    return "\n".join(lines)
