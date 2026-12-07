"""静态前端入口契约。视图模型由独立的采集和计算管线构建。"""
from html import escape
from json import dumps
from typing import Mapping


def render_dashboard_html(view_model: Mapping) -> str:
    """把同一 JSON 模型嵌入中文 HTML，供前端通过 mfc-view-model 读取。"""
    title = escape(str(view_model["title_zh"]))
    summary = next((module["data"]["summary_zh"] for module in view_model["modules"]
                    if module["id"] == "key-takeaway"), "")
    payload = dumps(view_model, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # JSON script 中的尖括号不能终止标签，即使上游异常含 HTML。
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return (
        '<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{title}</title></head><body>"
        f'<main id="dashboard"><h1>{title}</h1><p>{escape(view_model["mode_label_zh"])}</p>'
        f'<p>{escape(summary)}</p><p>{escape(view_model["disclaimer_zh"])}</p></main>'
        f'<script id="mfc-view-model" type="application/json">{payload}</script>'
        "</body></html>\n"
    )
