#!/usr/bin/env python3
"""Email a private ZIP of exported course Markdown files to the configured receiver."""
from __future__ import annotations

import json
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path


def send_export(archive: Path, manifest_path: Path) -> None:
    sender = os.environ.get("SMTP_EMAIL", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "")
    receiver = os.environ.get("RECEIVER_EMAIL", "").strip()
    if not sender or not password or not receiver:
        raise RuntimeError(
            "SMTP_EMAIL, SMTP_PASSWORD and RECEIVER_EMAIL must be configured "
            "as GitHub Actions secrets."
        )
    if not archive.is_file() or not manifest_path.is_file():
        raise FileNotFoundError("Export archive or manifest is missing.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    course_lines = []
    total = 0
    for title, info in manifest["courses"].items():
        count = int(info["lecture_count"])
        total += count
        course_lines.append(
            f"- {title}: {count} lecture(s) "
            f"({info.get('first_date') or '?'} to {info.get('last_date') or '?'})"
        )

    message = EmailMessage()
    message["Subject"] = "[FiCS] 历史课程摘要 Markdown 导出"
    message["From"] = sender
    message["To"] = receiver
    message.set_content(
        "已从 iCourse Subscriber 的加密数据库中导出已发送的课程摘要。\n\n"
        + "\n".join(course_lines)
        + f"\n\n合计：{total} 个讲次，{len(manifest['courses'])} 门课程。"
        + "\n附件 ZIP 内含每门课程独立的 Markdown 文档和 manifest.json。"
        + "\n摘要正文来自数据库原文，没有重新调用模型生成。"
    )
    # Attach each requested Markdown document individually, plus a ZIP
    # convenience bundle. The manifest contains only counts and date ranges.
    for title, info in manifest["courses"].items():
        filename = info["filename"]
        md_path = manifest_path.parent / filename
        if not md_path.is_file():
            raise FileNotFoundError(f"Markdown document missing: {filename}")
        message.add_attachment(
            md_path.read_bytes(),
            maintype="text",
            subtype="markdown",
            filename=filename,
        )

    payload = archive.read_bytes()
    message.add_attachment(
        payload,
        maintype="application",
        subtype="zip",
        filename=archive.name,
    )

    with smtplib.SMTP_SSL("smtp.qq.com", 465, timeout=60) as server:
        server.login(sender, password)
        server.send_message(message)
    print(
        f"[ExportEmail] Sent private archive: {archive.name} "
        f"({len(payload)} bytes; {total} lecture summaries)."
    )


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    send_export(args.archive, args.manifest)


if __name__ == "__main__":
    main()
