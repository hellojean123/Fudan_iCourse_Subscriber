from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

import pytest

from scripts.export_course_summaries import COURSES, export, read_emailed_summaries


def make_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE courses (
            course_id TEXT PRIMARY KEY, title TEXT, teacher TEXT
        );
        CREATE TABLE lectures (
            sub_id TEXT PRIMARY KEY, course_id TEXT NOT NULL,
            sub_title TEXT, date TEXT, transcript TEXT, summary TEXT,
            processed_at TEXT, emailed_at TEXT, error_msg TEXT,
            error_count INTEGER DEFAULT 0, error_stage TEXT, summary_model TEXT
        );
    """)
    for i, title in enumerate(COURSES, 1):
        cid = f"course-{i}"
        conn.execute(
            "INSERT INTO courses(course_id, title, teacher) VALUES (?, ?, ?)",
            (cid, title, "测试教师"),
        )
        conn.execute(
            """INSERT INTO lectures
               (sub_id, course_id, sub_title, date, summary, emailed_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (f"sent-{i}", cid, f"2026-11-{i:02d}第1-2节",
             f"2026-11-{i:02d}", f"## 原始摘要\n\n公式：$x_{i}$", "2026-12-01T10:00:00"),
        )
        conn.execute(
            """INSERT INTO lectures
               (sub_id, course_id, sub_title, date, summary, emailed_at)
               VALUES (?, ?, ?, ?, ?, NULL)""",
            (f"unsent-{i}", cid, "未发送讲次", "2026-12-02", "不得导出",),
        )
    conn.commit()
    conn.close()


def test_export_only_emailed_summaries_and_preserve_body(tmp_path: Path):
    db = tmp_path / "test.db"
    output = tmp_path / "out"
    archive = output / "course-summaries.zip"
    make_db(db)

    manifest = export(db, output, archive)

    assert sum(v["lecture_count"] for v in manifest["courses"].values()) == 4
    for title, filename in COURSES.items():
        content = (output / filename).read_text(encoding="utf-8")
        assert "## 原始摘要" in content
        assert "不得导出" not in content
        assert "公式：$x_" in content
    with zipfile.ZipFile(archive) as zf:
        assert set(zf.namelist()) == {*COURSES.values(), "manifest.json"}


def test_missing_course_aborts_instead_of_sending_partial_export(tmp_path: Path):
    db = tmp_path / "test.db"
    make_db(db)
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM courses WHERE title = ?", ("机器学习",))
    conn.commit()
    conn.close()

    with pytest.raises(RuntimeError, match="机器学习"):
        read_emailed_summaries(db)
