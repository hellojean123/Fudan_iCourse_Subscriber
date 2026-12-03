#!/usr/bin/env python3
"""Export already-emailed iCourse summaries into one Markdown file per course.

Only rows with a non-empty summary AND a non-null emailed_at timestamp are
included. Summary text is copied verbatim from SQLite; no model is called.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

COURSES = {
    "机器学习": "机器学习.md",
    "数字图像处理B": "数字图像处理B.md",
    "前沿讲座": "前沿讲座.md",
    "计算机网络": "计算机网络.md",
}


def read_emailed_summaries(db_path: Path) -> dict[str, list[dict]]:
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}")
    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT c.title AS course_title, c.teacher,
                   l.sub_id, l.sub_title, l.date, l.summary, l.emailed_at
              FROM lectures AS l
              JOIN courses AS c ON c.course_id = l.course_id
             WHERE l.summary IS NOT NULL
               AND TRIM(l.summary) <> ''
               AND l.emailed_at IS NOT NULL
             ORDER BY c.title, COALESCE(l.date, ''), l.sub_title, l.sub_id
            """
        ).fetchall()
    finally:
        conn.close()

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        title = row["course_title"] or ""
        if title in COURSES:
            grouped[title].append(dict(row))

    missing = [title for title in COURSES if not grouped.get(title)]
    if missing:
        available = sorted(grouped)
        raise RuntimeError(
            "No emailed summaries found for required course(s): "
            + ", ".join(missing)
            + ". Export aborted to avoid sending an incomplete package. "
            + f"Matched courses: {', '.join(available) or '(none)'}"
        )
    return {title: grouped[title] for title in COURSES}


def render_course_markdown(course_title: str, rows: list[dict]) -> str:
    teacher = next((r.get("teacher") for r in rows if r.get("teacher")), "未记录")
    lines = [
        f"# {course_title}",
        "",
        f"> 任课教师：{teacher}",
        f"> 讲次数量：{len(rows)}",
        "> 内容来源：iCourse Subscriber 加密数据库中已标记发送的摘要",
        "> 说明：摘要正文按数据库原文保留；未重新生成、改写或删减。",
        "",
        "## 目录",
        "",
    ]
    for index, row in enumerate(rows, 1):
        heading = row.get("sub_title") or f"讲次 {index}"
        lines.append(f"{index}. [{heading}](#lecture-{index})")
    lines.extend(["", "---", ""])

    for index, row in enumerate(rows, 1):
        heading = row.get("sub_title") or f"讲次 {index}"
        lecture_date = row.get("date") or "日期未记录"
        emailed_at = row.get("emailed_at") or "未记录"
        summary = (row.get("summary") or "").strip()
        lines.extend([
            f'<a id="lecture-{index}"></a>',
            f"## {heading}",
            "",
            f"- **上课日期：** {lecture_date}",
            f"- **邮件发送记录：** {emailed_at}",
            f"- **讲次 ID：** {row.get('sub_id') or '未记录'}",
            "",
            summary,
            "",
            "---",
            "",
        ])
    return "\n".join(lines).rstrip() + "\n"


def export(db_path: Path, output_dir: Path, archive_path: Path) -> dict:
    grouped = read_emailed_summaries(db_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path.parent.mkdir(parents=True, exist_ok=True)

    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": "SQLite lectures rows with non-empty summary and emailed_at",
        "courses": {},
    }
    filenames: list[Path] = []
    for title, filename in COURSES.items():
        rows = grouped[title]
        path = output_dir / filename
        path.write_text(render_course_markdown(title, rows), encoding="utf-8")
        filenames.append(path)
        dates = [r.get("date") for r in rows if r.get("date")]
        manifest["courses"][title] = {
            "filename": filename,
            "lecture_count": len(rows),
            "first_date": min(dates) if dates else None,
            "last_date": max(dates) if dates else None,
        }

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in filenames:
            zf.write(path, arcname=path.name)
        zf.write(manifest_path, arcname=manifest_path.name)

    total = sum(v["lecture_count"] for v in manifest["courses"].values())
    print(f"[Export] Courses: {len(manifest['courses'])}; emailed lecture summaries: {total}")
    for title, info in manifest["courses"].items():
        print(f"[Export] {title}: {info['lecture_count']} lecture(s), "
              f"{info['first_date']} .. {info['last_date']}")
    print(f"[Export] Archive ready ({archive_path.stat().st_size} bytes).")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    export(args.db, args.output_dir, args.archive)


if __name__ == "__main__":
    main()
