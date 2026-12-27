"""One-Click Directive & Artifact Exporter (Faz 20 #3).

Converts any completed CEO directive record into:
- Markdown (.md)
- Excel-friendly UTF-8 BOM CSV (.csv)
- Print-ready HTML (.html — one-click browser Print to PDF)

Zero external dependencies; strictly read-only formatting.
"""

from __future__ import annotations

import csv
import html
import io
import re
from typing import Any


def _safe_slug(text: str, fallback: str = "rapor") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", text).strip("_")
    return cleaned[:48] or fallback


def export_directive_markdown(rec: dict[str, Any]) -> dict[str, str]:
    dir_id = str(rec.get("directive_id", "directive"))
    critic = rec.get("critic_report") or {}
    sec = rec.get("security_scan") or {}
    lines = [
        f"# AI Company OS — Yönetici Direktif Raporu ({dir_id})",
        "",
        f"- **Direktif:** {rec.get('directive', '')}",
        f"- **Öncelik:** {rec.get('priority', 'STRATEGIC')} | **Şablon:** {rec.get('blueprint', 'multi_floor_company')}",
        f"- **Dalga / Kat / Portal Geçişi:** {rec.get('wave_count', 0)} dalga / {len(rec.get('floors_touched', []))} kat / {rec.get('cross_floor_handoff_count', 0)} geçiş",
        f"- **Toplam Token:** {rec.get('total_tokens', 0)} | **Onay Kapısı:** QA + Teknik Kanıt → H01 Onayı (IV N/A)",
    ]
    if critic:
        lines.append(
            f"- **Eleştirmen (Critic) Skoru:** {critic.get('quality_score', '-')}/100 ({critic.get('verdict', 'PASS')})"
        )
    if sec:
        lines.append(
            f"- **KVKK/PII Maskeleme:** {sec.get('total_pii_redactions', 0)} | **Enjeksiyon Uyarısı:** {'EVET' if sec.get('prompt_injection_detected') else 'YOK'}"
        )
    lines.extend(["", "## Dalga ve Ajan Çıktıları", ""])
    for st in rec.get("stages", []):
        lines.append(
            f"### Dalga {st.get('wave', 1)} — {st.get('display_name', st.get('agent_instance_id', 'Ajan'))} ({st.get('role', '')})"
        )
        lines.append(
            f"- Kat/Oda: `{st.get('floor_id', '')}` / `{st.get('room_id', '')}` · Token: {int(st.get('input_tokens', 0)) + int(st.get('output_tokens', 0))} · Süre: {st.get('latency_ms', 0)} ms"
        )
        lines.append("")
        lines.append(str(st.get("output_text", "")))
        lines.append("")
    lines.extend(["## Birleşik Yönetici Özeti", "", str(rec.get("final_report", ""))])
    return {
        "directive_id": dir_id,
        "format": "md",
        "filename": f"aicos_{_safe_slug(dir_id)}.md",
        "media_type": "text/markdown; charset=utf-8",
        "content": "\n".join(lines),
    }


def export_directive_csv(rec: dict[str, Any]) -> dict[str, str]:
    dir_id = str(rec.get("directive_id", "directive"))
    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM for clean Turkish characters in Excel
    writer = csv.writer(buf)
    writer.writerow(
        [
            "directive_id",
            "wave",
            "floor_id",
            "room_id",
            "agent_instance_id",
            "display_name",
            "role",
            "input_tokens",
            "output_tokens",
            "latency_ms",
            "output_text",
        ]
    )
    for st in rec.get("stages", []):
        writer.writerow(
            [
                dir_id,
                st.get("wave", 1),
                st.get("floor_id", ""),
                st.get("room_id", ""),
                st.get("agent_instance_id", ""),
                st.get("display_name", ""),
                st.get("role", ""),
                st.get("input_tokens", 0),
                st.get("output_tokens", 0),
                st.get("latency_ms", 0),
                str(st.get("output_text", "")).replace("\r\n", " ").replace("\n", " "),
            ]
        )
    return {
        "directive_id": dir_id,
        "format": "csv",
        "filename": f"aicos_{_safe_slug(dir_id)}.csv",
        "media_type": "text/csv; charset=utf-8",
        "content": buf.getvalue(),
    }


def export_directive_print_html(rec: dict[str, Any]) -> dict[str, str]:
    dir_id = str(rec.get("directive_id", "directive"))
    critic = rec.get("critic_report") or {}
    stage_rows = []
    for st in rec.get("stages", []):
        stage_rows.append(
            "<tr>"
            f"<td>Dalga {html.escape(str(st.get('wave', 1)))}</td>"
            f"<td><strong>{html.escape(str(st.get('display_name', '')))}</strong><br/><small>{html.escape(str(st.get('role', '')))}</small></td>"
            f"<td>{html.escape(str(st.get('floor_id', '')))} / {html.escape(str(st.get('room_id', '')))}</td>"
            f"<td>{int(st.get('input_tokens', 0)) + int(st.get('output_tokens', 0))}</td>"
            f"<td>{html.escape(str(st.get('output_text', '')))}</td>"
            "</tr>"
        )
    body_html = f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8" />
<title>AI Company OS Raporu — {html.escape(dir_id)}</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; color: #0f172a; margin: 28px; line-height: 1.5; }}
  h1 {{ font-size: 20px; margin: 0 0 6px; }}
  .meta {{ font-size: 12px; color: #475569; margin-bottom: 16px; padding: 10px 12px; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 8px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 12px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 8px; text-align: left; vertical-align: top; }}
  th {{ background: #e2e8f0; }}
  pre {{ white-space: pre-wrap; background: #f8fafc; padding: 12px; border-radius: 8px; border: 1px solid #e2e8f0; font-family: inherit; font-size: 12.5px; }}
  @media print {{ body {{ margin: 12mm; }} .no-print {{ display: none; }} }}
</style>
</head>
<body>
  <div class="no-print" style="margin-bottom:12px;">
    <button onclick="window.print()" style="padding:8px 14px;background:#0f172a;color:#fff;border:none;border-radius:6px;cursor:pointer;">PDF Olarak Yazdır / Kaydet</button>
  </div>
  <h1>AI Company OS — Yönetici Direktif Raporu</h1>
  <div class="meta">
    <strong>Direktif ID:</strong> {html.escape(dir_id)} ·
    <strong>Öncelik:</strong> {html.escape(str(rec.get('priority', 'STRATEGIC')))} ·
    <strong>Toplam Token:</strong> {int(rec.get('total_tokens', 0))} ·
    <strong>Eleştirmen Skoru:</strong> {html.escape(str(critic.get('quality_score', '-')))}/100 ({html.escape(str(critic.get('verdict', 'PASS')))}) ·
    <strong>Onay Kapısı:</strong> H01 Onayı (IV N/A)
    <br/><strong>Talimat:</strong> {html.escape(str(rec.get('directive', '')))}
  </div>
  <h2>Dalga ve Ajan Çıktıları</h2>
  <table>
    <thead><tr><th>Dalga</th><th>Ajan</th><th>Konum</th><th>Token</th><th>Çıktı</th></tr></thead>
    <tbody>{''.join(stage_rows)}</tbody>
  </table>
  <h2>Birleşik Yönetici Özeti</h2>
  <pre>{html.escape(str(rec.get('final_report', '')))}</pre>
</body>
</html>"""
    return {
        "directive_id": dir_id,
        "format": "html",
        "filename": f"aicos_{_safe_slug(dir_id)}.html",
        "media_type": "text/html; charset=utf-8",
        "content": body_html,
    }


def export_directive(rec: dict[str, Any], fmt: str) -> dict[str, str]:
    norm = (fmt or "md").strip().lower()
    if norm in ("md", "markdown"):
        return export_directive_markdown(rec)
    if norm == "csv":
        return export_directive_csv(rec)
    if norm in ("html", "pdf", "print"):
        return export_directive_print_html(rec)
    raise ValueError(f"UNSUPPORTED_EXPORT_FORMAT:{fmt}")
