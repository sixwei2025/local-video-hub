"""4-level automatic source & AI tool classifier for ~/video-hub."""

from __future__ import annotations

import json
import os
import plistlib
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import bot_registry

ROOT = Path(__file__).resolve().parent
RULES_PATH = ROOT / "data" / "source_rules.json"
_RULES_LOCK = threading.Lock()

# Standard AI video tool labels available in UI and auto-rules
TOOL_PRESETS: list[dict[str, str]] = [
    {"id": "antigravity", "name": "谷歌 / Antigravity", "category": "AI 智能体产线"},
    {"id": "workbuddy", "name": "WorkBuddy", "category": "AI 智能体产线"},
    {"id": "jimeng", "name": "即梦 AI", "category": "AI 视频生成"},
    {"id": "kling", "name": "可灵 AI", "category": "AI 视频生成"},
    {"id": "hailuo", "name": "海螺 AI", "category": "AI 视频生成"},
    {"id": "sora", "name": "Sora / OpenAI", "category": "AI 视频生成"},
    {"id": "runway", "name": "Runway", "category": "AI 视频生成"},
    {"id": "vidu", "name": "Vidu AI", "category": "AI 视频生成"},
    {"id": "luma", "name": "Luma Dream Machine", "category": "AI 视频生成"},
    {"id": "pika", "name": "Pika", "category": "AI 视频生成"},
    {"id": "pixverse", "name": "PixVerse", "category": "AI 视频生成"},
    {"id": "digital_human", "name": "数字人口播工具", "category": "数字人"},
    {"id": "jianying", "name": "剪映 / CapCut", "category": "剪辑合成"},
    {"id": "comfyui", "name": "ComfyUI", "category": "工作流生成"},
    {"id": "motion_code", "name": "代码 / 动效引擎", "category": "代码出片"},
    {"id": "screen_rec", "name": "OBS / 屏幕录制", "category": "实操录屏"},
    {"id": "ai_broll", "name": "AI 无声生成片段", "category": "AI 视频生成"},
]

# Level 2a: macOS kMDItemWhereFroms domain -> tool
WHERE_FROM_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"jimeng\.jianying\.com|dreamina", re.I), "即梦 AI", "AI 视频生成"),
    (re.compile(r"klingai|kling\.kuaishou|kuaishou", re.I), "可灵 AI", "AI 视频生成"),
    (re.compile(r"hailuoai|minimaxi?", re.I), "海螺 AI", "AI 视频生成"),
    (re.compile(r"sora\.com|openai\.com|chatgpt\.com", re.I), "Sora / OpenAI", "AI 视频生成"),
    (re.compile(r"runwayml\.com", re.I), "Runway", "AI 视频生成"),
    (re.compile(r"vidu\.(?:cn|studio|com)", re.I), "Vidu AI", "AI 视频生成"),
    (re.compile(r"lumalabs\.ai", re.I), "Luma Dream Machine", "AI 视频生成"),
    (re.compile(r"pika\.art", re.I), "Pika", "AI 视频生成"),
    (re.compile(r"pixverse", re.I), "PixVerse", "AI 视频生成"),
    (re.compile(r"liblib\.art", re.I), "LiblibAI", "AI 视频生成"),
    (re.compile(r"heygen\.com|chanjing|蝉镜|siliconflow", re.I), "数字人口播工具", "数字人"),
    (re.compile(r"tongyi\.aliyun|wanx|wan\.video", re.I), "通义万相", "AI 视频生成"),
]

# Level 2b: path & filename fingerprints -> (pattern, tool, category)
PATH_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"(?:即梦|jimeng|dreamina)", re.I), "即梦 AI", "AI 视频生成"),
    (re.compile(r"(?:可灵|kling)", re.I), "可灵 AI", "AI 视频生成"),
    (re.compile(r"(?:海螺|hailuo)", re.I), "海螺 AI", "AI 视频生成"),
    (re.compile(r"(?:sora|openai)", re.I), "Sora / OpenAI", "AI 视频生成"),
    (re.compile(r"runway", re.I), "Runway", "AI 视频生成"),
    (re.compile(r"vidu", re.I), "Vidu AI", "AI 视频生成"),
    (re.compile(r"(?:luma|dream[-_ ]?machine)", re.I), "Luma Dream Machine", "AI 视频生成"),
    (re.compile(r"pixverse", re.I), "PixVerse", "AI 视频生成"),
    (re.compile(r"(?:heygen|chanjing|蝉镜|数字人)", re.I), "数字人口播工具", "数字人"),
    (re.compile(r"comfyui", re.I), "ComfyUI", "工作流生成"),
    (re.compile(r"(?:JianyingPro|剪映|capcut)", re.I), "剪映 / CapCut", "剪辑合成"),
    (re.compile(r"workbuddy", re.I), "WorkBuddy", "AI 智能体产线"),
    (re.compile(r"(?:remotion|manim|huashu|介绍视频|auto[-_]?tutorial)", re.I), "代码 / 动效引擎", "代码出片"),
    (re.compile(r"(?:^|[/_\- ])(?:obs|screen[-_ ]?recording|录屏|screencapture)", re.I), "OBS / 屏幕录制", "实操录屏"),
]

# Level 3: MP4/ffprobe metadata & atom token fingerprints
ENCODER_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"jianying|capcut|vesdk", re.I), "剪映 / CapCut", "剪辑合成"),
    (re.compile(r"comfyui", re.I), "ComfyUI", "工作流生成"),
    (re.compile(r"\bobs\b|obs[-_ ]studio", re.I), "OBS / 屏幕录制", "实操录屏"),
    (re.compile(r"screencapturekit|apple screencapture|quicktime screen", re.I), "OBS / 屏幕录制", "实操录屏"),
    (re.compile(r"jimeng|dreamina", re.I), "即梦 AI", "AI 视频生成"),
    (re.compile(r"kling", re.I), "可灵 AI", "AI 视频生成"),
    (re.compile(r"hailuo|minimax", re.I), "海螺 AI", "AI 视频生成"),
    (re.compile(r"sora|openai", re.I), "Sora / OpenAI", "AI 视频生成"),
    (re.compile(r"runway", re.I), "Runway", "AI 视频生成"),
    (re.compile(r"vidu", re.I), "Vidu AI", "AI 视频生成"),
    (re.compile(r"heygen|chanjing", re.I), "数字人口播工具", "数字人"),
    (re.compile(r"remotion|manim", re.I), "代码 / 动效引擎", "代码出片"),
    (re.compile(r"\baigc\b|seedance|wanx", re.I), "AI 生成视频", "AI 视频生成"),
]

_DEFAULT_RULES: dict[str, Any] = {
    "work_overrides": {},  # work_id -> {"tool": ..., "category": ...}
    "domain_rules": {},    # domain -> tool
    "encoder_rules": {},   # normalized encoder/comment -> tool
    "dir_rules": {},       # dir prefix -> tool
}


def _read_rules(rules_path: Path | None = None) -> dict[str, Any]:
    path = rules_path or RULES_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        out = {k: dict(v) for k, v in _DEFAULT_RULES.items()}
        for k in out:
            if isinstance(data.get(k), dict):
                out[k].update(data[k])
        return out
    except Exception:
        return {k: dict(v) for k, v in _DEFAULT_RULES.items()}


def _write_rules(data: dict[str, Any], rules_path: Path | None = None) -> None:
    path = rules_path or RULES_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def parse_zone_identifier_urls(text: str) -> list[str]:
    """Parse ReferrerUrl / HostUrl entries from a Windows NTFS Zone.Identifier ADS payload."""
    urls: list[str] = []
    referrer = ""
    host = ""
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        kl = k.strip().lower()
        val = v.strip()
        if not val.lower().startswith(("http://", "https://")):
            continue
        if kl == "referrerurl" and not referrer:
            referrer = val
        elif kl == "hosturl" and not host:
            host = val
        elif kl in ("url", "originurl") and val not in urls:
            urls.append(val)
    # Prioritize ReferrerUrl (the app page e.g. jimeng.jianying.com) before raw CDN HostUrl
    out: list[str] = []
    for cand in [referrer, host, *urls]:
        if cand and cand not in out:
            out.append(cand)
    return out


def _read_zone_identifier(path: str) -> list[str]:
    """Read Windows NTFS Alternate Data Stream `<file>:Zone.Identifier` safely."""
    if not path:
        return []
    ads_path = f"{path}:Zone.Identifier"
    try:
        with open(ads_path, "r", encoding="utf-8", errors="ignore") as fh:
            return parse_zone_identifier_urls(fh.read(8192))
    except Exception:
        return []


def read_where_froms(path: str) -> list[str]:
    """Read download origin URLs via macOS kMDItemWhereFroms or Windows NTFS Zone.Identifier."""
    if not path:
        return []
    urls: list[str] = []
    if hasattr(os, "getxattr"):
        try:
            raw = os.getxattr(path, "com.apple.metadata:kMDItemWhereFroms")
            items = plistlib.loads(raw)
            if isinstance(items, list):
                urls.extend(str(u).strip() for u in items if u)
        except Exception:
            pass
    if not urls and (os.name == "nt" or os.path.exists(f"{path}:Zone.Identifier")):
        urls.extend(_read_zone_identifier(path))
    return urls


def read_mp4_atom_hints(path: str, chunk_bytes: int = 96 * 1024) -> str:
    """Fast scan of MP4 header/tail atoms for encoder/AIGC brand strings when ffprobe tags are absent."""
    if not path or not os.path.isfile(path):
        return ""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            head = fh.read(chunk_bytes)
            tail = b""
            if size > chunk_bytes:
                fh.seek(max(chunk_bytes, size - chunk_bytes))
                tail = fh.read(chunk_bytes)
        blob = (head + tail).decode("latin-1", errors="ignore")
        hits = []
        for rx, _, _ in ENCODER_RULES:
            m = rx.search(blob)
            if m:
                hits.append(m.group(0))
        return " ".join(hits)
    except Exception:
        return ""


def _tool_category(tool: str) -> str:
    for p in TOOL_PRESETS:
        if p["name"] == tool:
            return p["category"]
    if "操盘手" in tool or "负责人" in tool or "谷歌" in tool or "Antigravity" in tool:
        return "AI 智能体产线"
    return "外部/本地视频"


def _normalize_producer_tool(producer_bot: str) -> str:
    pb = (producer_bot or "").strip()
    if not pb:
        return ""
    legacy_aliases = {
        "psych": "短视频操盘手1·心理科普",
        "心理科普": "短视频操盘手1·心理科普",
        "wenzhe": "短视频操盘手 2·文哲类",
        "短视频操盘手2·文哲": "短视频操盘手 2·文哲类",
        "promo": "短视频操盘手 6·宣传片",
        "实验室": "短视频部门负责人·实验室",
    }
    if pb in legacy_aliases:
        return legacy_aliases[pb]
    try:
        canon = bot_registry.canonical(pb)
    except Exception:
        canon = pb
    if canon == "谷歌":
        return "谷歌 / Antigravity"
    return canon


def _extract_signals(path: str, probe_meta: dict[str, Any] | None = None) -> dict[str, Any]:
    urls = read_where_froms(path)
    domains = [urlparse(u).netloc.lower() for u in urls if urlparse(u).netloc]
    tags_text = ""
    if probe_meta:
        tags_text = " ".join(
            str(probe_meta.get(k) or "")
            for k in ("encoder", "comment", "handler_name", "major_brand")
        ).strip()
    if not tags_text:
        tags_text = read_mp4_atom_hints(path)
    return {
        "urls": urls,
        "domains": domains,
        "tags_text": tags_text,
        "parent_dir": os.path.dirname(path) if path else "",
        "probe_meta": probe_meta or {},
    }


def classify_video(
    path: str,
    *,
    work_id: str = "",
    producer_bot: str = "",
    manual_source_tool: str = "",
    line: str = "",
    probe_meta: dict[str, Any] | None = None,
    rules_path: Path | None = None,
) -> dict[str, Any]:
    """Classify a video's originating AI/editing tool across 4 deterministic + learned levels."""
    rules = _read_rules(rules_path)
    norm_producer = _normalize_producer_tool(producer_bot)

    # 0. Explicit manual override on the work or in source_rules.json
    saved_override = (rules.get("work_overrides") or {}).get(work_id) if work_id else None
    if manual_source_tool.strip():
        t = manual_source_tool.strip()
        return {"source_tool": t, "source_category": _tool_category(t), "confidence": "high", "reason": "人工指定来源"}
    if isinstance(saved_override, dict) and saved_override.get("tool"):
        t = str(saved_override["tool"])
        return {
            "source_tool": t,
            "source_category": str(saved_override.get("category") or _tool_category(t)),
            "confidence": "high",
            "reason": "已应用人工纠偏记录",
        }

    # 1. Explicit agent producer (from hub.py submit / works.producer_bot)
    if norm_producer:
        return {
            "source_tool": norm_producer,
            "source_category": _tool_category(norm_producer),
            "confidence": "high",
            "reason": f"作品已登记出品方：{norm_producer}",
        }

    sig = _extract_signals(path, probe_meta)

    # 1b. Learned rules from prior user corrections (domain / encoder / directory)
    for dom in sig["domains"]:
        if dom in rules["domain_rules"]:
            t = rules["domain_rules"][dom]
            return {"source_tool": t, "source_category": _tool_category(t), "confidence": "high", "reason": f"已记忆下载域：{dom}"}
    norm_enc = sig["tags_text"].strip().lower()
    if norm_enc:
        for pat, t in rules["encoder_rules"].items():
            if pat in norm_enc:
                return {"source_tool": t, "source_category": _tool_category(t), "confidence": "high", "reason": f"已记忆编码签名：{pat}"}
    if sig["parent_dir"]:
        for prefix, t in sorted(rules["dir_rules"].items(), key=lambda kv: -len(kv[0])):
            if sig["parent_dir"].startswith(prefix):
                return {"source_tool": t, "source_category": _tool_category(t), "confidence": "high", "reason": "已记忆目录规则"}

    # 2a. macOS WhereFroms download domain
    for u in sig["urls"]:
        for rx, tool, cat in WHERE_FROM_RULES:
            if rx.search(u):
                dom = urlparse(u).netloc or u[:32]
                return {"source_tool": tool, "source_category": cat, "confidence": "high", "reason": f"下载源追踪命中：{dom}"}

    # 2b. Path & filename fingerprints
    if path:
        for rx, tool, cat in PATH_RULES:
            if rx.search(path):
                return {"source_tool": tool, "source_category": cat, "confidence": "medium", "reason": "目录/文件名特征匹配"}

    # 3. Container encoder metadata / atom hints + A/V shape heuristics
    if sig["tags_text"]:
        for rx, tool, cat in ENCODER_RULES:
            if rx.search(sig["tags_text"]):
                return {"source_tool": tool, "source_category": cat, "confidence": "medium", "reason": "视频容器编码签名识别"}

    pm = sig["probe_meta"]
    dur = float(pm.get("duration") or 0)
    has_audio = pm.get("has_audio")
    if has_audio is False and 0 < dur <= 16:
        return {"source_tool": "AI 无声生成片段", "source_category": "AI 视频生成", "confidence": "medium", "reason": f"无音轨且时长 {dur:.1f}s，判定为 AI 视频片段"}

    # Map known internal desktop production lines cleanly when unbranded locally
    line_defaults = {
        "workbuddy": ("WorkBuddy", "AI 智能体产线"),
        "map3d": ("代码 / 动效引擎", "代码出片"),
    }
    if line in line_defaults:
        t, c = line_defaults[line]
        return {"source_tool": t, "source_category": c, "confidence": "medium", "reason": f"按产线「{line}」归类"}

    return {"source_tool": "本地 / 外部工具", "source_category": "待细化来源", "confidence": "low", "reason": "未检出特定指纹，可手动指定一次自动记忆"}


def learn_rule(
    *,
    work_id: str,
    path: str,
    tool: str,
    remember: bool = True,
    rules_path: Path | None = None,
) -> dict[str, Any]:
    """Save work-level override and optionally generalize domain/encoder/directory rule."""
    clean_tool = (tool or "").strip()
    if not clean_tool:
        return {"ok": False, "learned": []}
    cat = _tool_category(clean_tool)
    learned: list[str] = []
    with _RULES_LOCK:
        rules = _read_rules(rules_path)
        if work_id:
            rules["work_overrides"][work_id] = {"tool": clean_tool, "category": cat}
        if remember and path:
            sig = _extract_signals(path)
            for dom in sig["domains"]:
                rules["domain_rules"][dom] = clean_tool
                learned.append(f"下载域名:{dom}")
            if sig["tags_text"]:
                tok = sig["tags_text"].strip().lower()[:60]
                if tok:
                    rules["encoder_rules"][tok] = clean_tool
                    learned.append(f"容器签名:{tok}")
            if not learned and sig["parent_dir"]:
                # Only learn sub-folders under desktop/home rather than generic root dirs
                base = os.path.basename(sig["parent_dir"])
                if base and base not in ("Desktop", "Downloads", "Movies"):
                    rules["dir_rules"][sig["parent_dir"]] = clean_tool
                    learned.append(f"目录:{base}")
        _write_rules(rules, rules_path)
    return {"ok": True, "source_tool": clean_tool, "source_category": cat, "learned": learned}


def list_rules(rules_path: Path | None = None) -> dict[str, Any]:
    rules = _read_rules(rules_path)
    return {
        "presets": TOOL_PRESETS,
        "domain_rules": rules["domain_rules"],
        "encoder_rules": rules["encoder_rules"],
        "dir_rules": rules["dir_rules"],
        "override_count": len(rules["work_overrides"]),
    }
