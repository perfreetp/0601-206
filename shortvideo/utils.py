import re
import os
import sys
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple


def echo_success(msg: str):
    click = _lazy_click()
    click.echo(click.style("[OK] " + msg, fg="green", bold=True))


def echo_error(msg: str):
    click = _lazy_click()
    click.echo(click.style("[ERROR] " + msg, fg="red", bold=True), err=True)


def echo_warning(msg: str):
    click = _lazy_click()
    click.echo(click.style("[WARN] " + msg, fg="yellow"))


def echo_info(msg: str):
    click = _lazy_click()
    click.echo(click.style("[INFO] " + msg, fg="cyan"))


def _lazy_click():
    import click
    return click


def format_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}秒"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m}分{s:02d}秒"
    h, m = divmod(m, 60)
    return f"{h}时{m:02d}分{s:02d}秒"


def format_srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt_time(time_str: str) -> float:
    time_str = time_str.strip()
    h, m, rest = time_str.split(":")
    s, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


COMMON_TYPOS = {
    "的地得": "的/地/得",
    "做为": "作为",
    "好象": "好像",
    "其它": "其他",
    "既使": "即使",
    "既然": "既然",
    "必须": "必须",
    "需要": "需要",
    "那": "那/哪",
    "象": "像/象",
}


def detect_typos(text: str) -> List[Tuple[int, str, str]]:
    issues = []
    for typo, suggestion in COMMON_TYPOS.items():
        for m in re.finditer(re.escape(typo), text):
            issues.append((m.start(), typo, suggestion))
    return issues


def split_into_sentences(text: str) -> List[str]:
    text = re.sub(r"\s+", " ", text.strip())
    parts = re.split(r"(?<=[。！？!?；;])", text)
    return [p.strip() for p in parts if p.strip()]


def split_script_into_points(content: str, target_duration: int = 300) -> List[Dict[str, Any]]:
    sentences = split_into_sentences(content)
    if not sentences:
        return []

    total_chars = sum(len(s) for s in sentences)
    avg_sec_per_char = target_duration / max(total_chars, 1) if total_chars > 0 else 0.2

    points = []
    current_text = ""
    current_start = 0
    current_chars = 0
    idx = 0
    point_target_chars = total_chars / max(5, min(10, len(sentences) // 3 + 1))

    for sent in sentences:
        current_text += sent
        current_chars += len(sent)
        if current_chars >= point_target_chars or sent == sentences[-1]:
            duration = int(current_chars * avg_sec_per_char)
            points.append({
                "index": idx,
                "title": current_text[:20] + ("..." if len(current_text) > 20 else ""),
                "content": current_text,
                "start_time": current_start,
                "end_time": current_start + duration,
                "key_words": extract_keywords(current_text)
            })
            current_start += duration
            current_text = ""
            current_chars = 0
            idx += 1

    return points


def extract_keywords(text: str, top_k: int = 5) -> List[str]:
    stop_words = set("的了是在我有和就不人都一一个上也很到说要去你会着没有看好自己这那他她它我们你们他们什么怎么为什么因为所以可以可能应该".split())
    words = re.findall(r"[\u4e00-\u9fa5]{2,}", text)
    freq: Dict[str, int] = {}
    for w in words:
        if w not in stop_words:
            freq[w] = freq.get(w, 0) + 1
    sorted_words = sorted(freq.items(), key=lambda x: -x[1])
    return [w for w, _ in sorted_words[:top_k]]


def generate_cover_options(title: str, summary: str = "", count: int = 5) -> List[Dict[str, Any]]:
    options = []
    keywords = extract_keywords(title + " " + summary, top_k=3)

    templates = [
        ("{title}", "深度解析，一看就懂"),
        ("{title}", "看完你就明白了"),
        ("{kws}", "{title}"),
        ("{title}", "建议收藏"),
        ("{title}", "99%的人不知道"),
        ("干货 | {title}", ""),
        ("{title}", "实用技巧分享"),
    ]

    from itertools import cycle
    tmpl_iter = cycle(templates)

    for i in range(count):
        tmpl_t, tmpl_s = next(tmpl_iter)
        kw_str = "、".join(keywords) if keywords else title[:10]
        t = tmpl_t.format(title=title, kws=kw_str)
        s = tmpl_s.format(title=title, kws=kw_str)
        options.append({
            "id": f"cover_{i+1}",
            "title": t[:20],
            "subtitle": s[:30],
            "keywords": keywords,
            "style": "default"
        })
    return options


def parse_date(s: str) -> str:
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    if s.lower() == "today":
        return datetime.now().strftime("%Y-%m-%d")
    if s.lower() == "tomorrow":
        return (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    m = re.match(r"^\+(\d+)d$", s.lower())
    if m:
        return (datetime.now() + timedelta(days=int(m.group(1)))).strftime("%Y-%m-%d")
    raise ValueError(f"无法解析日期: {s}")


def parse_time(s: str) -> str:
    for fmt in ("%H:%M", "%H:%M:%S", "%H%M"):
        try:
            return datetime.strptime(s, fmt).strftime("%H:%M")
        except ValueError:
            continue
    raise ValueError(f"无法解析时间: {s}")


def get_table(data: List[List[Any]], headers: List[str]) -> str:
    try:
        from tabulate import tabulate
        return tabulate(data, headers=headers, tablefmt="simple")
    except ImportError:
        cols = [headers] + data
        widths = [max(len(str(c)) for c in col) for col in zip(*cols)]
        lines = []
        for row in cols:
            line = " | ".join(str(c).ljust(w) for c, w in zip(row, widths))
            lines.append(line)
            if row == headers:
                lines.append("-+-".join("-" * w for w in widths))
        return "\n".join(lines)
