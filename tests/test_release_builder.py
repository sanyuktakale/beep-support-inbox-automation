"""Tests for the whitelist-based release ZIP packager (scripts/build_release.py)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from scripts.build_release import (
    PROJECT_ROOT,
    REQUIRED_DOC_FILES,
    REQUIRED_OUTPUT_DELIVERABLES,
    REQUIRED_ROOT_FILES,
    ReleaseBuildError,
    build_release_archive,
    main as build_release_main,
    verify_release_zip,
)
from src.config.settings import ALLOWED_INTENTS


def _create_synthetic_repo(root: Path) -> None:
    """Create a minimal valid repository layout with forbidden junk files alongside required files."""
    for doc_rel in REQUIRED_DOC_FILES:
        p = root / doc_rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"# Documentation for {doc_rel}\nValidated details.\n", encoding="utf-8")

    (root / "requirements.txt").write_text("pandas\nopenpyxl\n", encoding="utf-8")
    (root / ".gitignore").write_text(".venv/\n.env\n*.zip\n", encoding="utf-8")
    (root / ".env.example").write_text("GEMINI_API_KEY=\nLOG_LEVEL=INFO\n", encoding="utf-8")
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / "scripts/build_release.py").write_text("# release script\n", encoding="utf-8")

    (root / "policies").mkdir(parents=True, exist_ok=True)
    (root / "policies/reply_policy.txt").write_text("Official policy\n", encoding="utf-8")

    (root / "prompts").mkdir(parents=True, exist_ok=True)
    (root / "prompts/classification_prompt.txt").write_text("Prompt\n", encoding="utf-8")
    (root / "prompts/reply_prompt.txt").write_text("Reply prompt\n", encoding="utf-8")

    (root / "data/input").mkdir(parents=True, exist_ok=True)
    (root / "data/input/support_messages_200.csv").write_text(
        "message_id,received_at,message\nM001,2026-11-10 09:00,STOP\n", encoding="utf-8"
    )

    core_src = (
        "src/__init__.py",
        "src/main.py",
        "src/config/settings.py",
        "src/config/gemini_pricing.json",
        "src/processing/csv_reader.py",
        "src/classification/normalization.py",
        "src/classification/evidence.py",
        "src/classification/rules.py",
        "src/classification/ai_classifier.py",
        "src/classification/classifier.py",
        "src/replies/policy_validator.py",
        "src/replies/reply_generator.py",
        "src/export/cost_calculator.py",
        "src/export/exporter.py",
        "src/evaluation/metrics.py",
    )
    for rel in core_src:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('{"ok": true}\n' if rel.endswith(".json") else "x = 1\n", encoding="utf-8")

    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "tests/test_smoke.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    for rel in REQUIRED_OUTPUT_DELIVERABLES:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if rel == "data/output/beep_submission.csv":
            rows = ["message_id,intent,draft_reply"]
            for i in range(1, 201):
                intent = ALLOWED_INTENTS[(i - 1) % len(ALLOWED_INTENTS)]
                reply = "Draft reply text" if i <= 10 else ""
                rows.append(f"M{i:03d},{intent},{reply}")
            p.write_text("\n".join(rows) + "\n", encoding="utf-8")
        elif rel == "data/output/final_qa_report.md":
            p.write_text("QA Report: 10 passed, 0 failed.\n", encoding="utf-8")
        else:
            p.write_bytes(b"placeholder content")

    # Add forbidden local environment, cache, OS metadata, logs, and nested zips
    (root / ".venv/bin").mkdir(parents=True, exist_ok=True)
    (root / ".venv/bin/python").write_text("python", encoding="utf-8")
    (root / ".DS_Store").write_bytes(b"junk")
    (root / "data/input/.DS_Store").write_bytes(b"junk")
    (root / "src/__pycache__").mkdir(parents=True, exist_ok=True)
    (root / "src/__pycache__/main.cpython-311.pyc").write_bytes(b"pyc")
    (root / ".pytest_cache/v/cache").mkdir(parents=True, exist_ok=True)
    (root / ".pytest_cache/v/cache/lastfailed").write_text("{}", encoding="utf-8")
    (root / ".pytest_cache/v/cache/nodeids").write_text('["tests/test_smoke.py::test_ok"]', encoding="utf-8")
    (root / ".env").write_text("GEMINI_API_KEY=AIzaSySyntheticLocalEnvSecret999999\n", encoding="utf-8")
    (root / "nested.zip").write_bytes(b"PK\x03\x04")
    (root / "temp.log").write_text("log", encoding="utf-8")


def test_release_builder_on_actual_repo_produces_clean_verified_zip(tmp_path: Path) -> None:
    """Building from the real workspace excludes .venv/.DS_Store/.env and preserves deliverables."""
    out_zip = tmp_path / "beep-support-inbox-automation-final.zip"
    summary = build_release_archive(project_root=PROJECT_ROOT, output_zip_path=out_zip)

    assert out_zip.is_file()
    assert summary.compressed_bytes > 0
    assert summary.file_count == len(summary.packaged_files)

    with zipfile.ZipFile(out_zip, "r") as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())

    for forbidden_fragment in (".venv", "__pycache__", ".pytest_cache", ".DS_Store", "__MACOSX", ".git"):
        assert not any(forbidden_fragment in Path(n).parts for n in names), forbidden_fragment
    assert ".env" not in names
    assert not any(n.endswith((".pyc", ".zip", ".log", ".tmp")) for n in names)

    for required in (
        *REQUIRED_ROOT_FILES,
        *REQUIRED_DOC_FILES,
        *REQUIRED_OUTPUT_DELIVERABLES,
        "policies/reply_policy.txt",
        "data/input/support_messages_200.csv",
        "scripts/build_release.py",
    ):
        assert required in names

    # Working workspace artifacts must remain untouched
    assert (PROJECT_ROOT / ".venv").is_dir()


def test_release_builder_excludes_noise_and_rejects_violations(tmp_path: Path) -> None:
    """Synthetic repo packaging blocks leaks, missing deliverables, bad CSVs, and missing test runs."""
    repo = tmp_path / "repo"
    _create_synthetic_repo(repo)
    out_zip = tmp_path / "dist" / "beep-support-inbox-automation-final.zip"

    summary = build_release_archive(project_root=repo, output_zip_path=out_zip)
    assert out_zip.is_file()
    assert ".env" not in summary.packaged_files
    assert not any(".venv" in p or ".DS_Store" in p or p.endswith(".zip") for p in summary.packaged_files)

    # 1. Hardcoded secret in packaged source file rejected
    secret_repo = tmp_path / "secret_repo"
    _create_synthetic_repo(secret_repo)
    (secret_repo / "src/config/settings.py").write_text(
        'API_KEY = "AIzaSyLeakedSecretValue1234567890"\n', encoding="utf-8"
    )
    with pytest.raises(ReleaseBuildError, match="API key"):
        build_release_archive(project_root=secret_repo, output_zip_path=tmp_path / "s.zip")

    # 2. Missing official Beep CSV deliverable rejected
    missing_csv_repo = tmp_path / "missing_csv_repo"
    _create_synthetic_repo(missing_csv_repo)
    (missing_csv_repo / "data/output/beep_submission.csv").unlink()
    with pytest.raises(ReleaseBuildError, match="missing"):
        build_release_archive(project_root=missing_csv_repo, output_zip_path=tmp_path / "m.zip")

    # 3. Empty documentation file rejected
    empty_doc_repo = tmp_path / "empty_doc_repo"
    _create_synthetic_repo(empty_doc_repo)
    (empty_doc_repo / "docs/architecture.md").write_text("   \n", encoding="utf-8")
    with pytest.raises(ReleaseBuildError, match="Documentation file is missing or empty"):
        build_release_archive(project_root=empty_doc_repo, output_zip_path=tmp_path / "d.zip")

    # 4. Missing test records rejected
    no_tests_repo = tmp_path / "no_tests_repo"
    _create_synthetic_repo(no_tests_repo)
    (no_tests_repo / ".pytest_cache/v/cache/lastfailed").unlink()
    (no_tests_repo / "data/output/final_qa_report.md").write_text("QA draft only\n", encoding="utf-8")
    with pytest.raises(ReleaseBuildError, match="recorded test result"):
        build_release_archive(project_root=no_tests_repo, output_zip_path=tmp_path / "t.zip")

    # 5. Post-packaging validator fails on forbidden entry or missing deliverable inside ZIP
    bad_zip = tmp_path / "corrupt_contents.zip"
    with zipfile.ZipFile(out_zip, "r") as zin, zipfile.ZipFile(bad_zip, "w") as zout:
        for item in zin.infolist():
            if item.filename != "data/output/final_qa_report.md":
                zout.writestr(item, zin.read(item.filename))
    with pytest.raises(ReleaseBuildError, match="Required deliverables missing"):
        verify_release_zip(bad_zip)


def test_release_cli_prints_size_and_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI reports archive path, file count, and compressed byte size cleanly."""
    out_zip = tmp_path / "beep-support-inbox-automation-final.zip"
    exit_code = build_release_main(
        ["--project-root", str(PROJECT_ROOT), "--output", str(out_zip), "--list-files"]
    )
    assert exit_code == 0
    captured = capsys.readouterr().out
    assert str(out_zip) in captured
    assert "File count:" in captured
    assert "Compressed size:" in captured
    assert "data/output/beep_submission.csv" in captured
