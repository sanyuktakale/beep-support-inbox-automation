"""Repeatable whitelist-based release ZIP builder for beep-support-inbox-automation."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_RELEASE_ZIP: Path = PROJECT_ROOT / "dist" / "beep-support-inbox-automation-final.zip"

ALLOWED_INTENTS_SET: frozenset[str] = frozenset(
    {
        "payment_failed",
        "refund_request",
        "certificate_not_received",
        "login_issue",
        "course_access",
        "price_question",
        "job_guarantee_question",
        "stop_messages",
    }
)

REQUIRED_ROOT_FILES: tuple[str, ...] = (
    "README.md",
    "requirements.txt",
    ".gitignore",
    ".env.example",
)

REQUIRED_DOC_FILES: tuple[str, ...] = (
    "README.md",
    "docs/architecture.md",
    "docs/cost_analysis.md",
    "docs/quality_assurance.md",
    "docs/submission_guide.md",
    "docs/xfail_root_cause_analysis.md",
)

REQUIRED_CORE_FILES: tuple[str, ...] = (
    "scripts/build_release.py",
    "policies/reply_policy.txt",
    "prompts/classification_prompt.txt",
    "prompts/reply_prompt.txt",
    "data/input/support_messages_200.csv",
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

REQUIRED_OUTPUT_DELIVERABLES: tuple[str, ...] = (
    "data/output/beep_submission.csv",
    "data/output/final_submission.csv",
    "data/output/classifications.csv",
    "data/output/classification_audit_200.csv",
    "data/output/draft_replies_10.csv",
    "data/output/support_results.csv",
    "data/output/support_results.xlsx",
    "data/output/cost_report.csv",
    "data/output/cost_scenarios.csv",
    "data/output/cost_analysis.md",
    "data/output/phase5_summary.txt",
    "data/output/phase6_qa_report.txt",
    "data/output/final_qa_report.md",
    "data/output/final_release_summary.md",
    "data/output/evaluation/dev_dataset.csv",
    "data/output/evaluation/holdout_dataset.csv",
    "data/output/evaluation/fresh_holdout_dataset.csv",
    "data/output/evaluation/evaluation_dataset.csv",
    "data/output/evaluation/dev_report.md",
    "data/output/evaluation/final_dev_report.md",
    "data/output/evaluation/xfail_resolution_report.md",
    "data/output/evaluation/holdout_report.md",
    "data/output/evaluation/fresh_holdout_report.md",
    "data/output/evaluation/evaluation_report.md",
    "data/output/evaluation/error_analysis.csv",
    "data/output/evaluation/confusion_matrix.csv",
    "data/output/evaluation/dev_confusion_matrix.csv",
    "data/output/evaluation/holdout_confusion_matrix.csv",
    "data/output/evaluation/fresh_holdout_confusion_matrix.csv",
    "data/output/evaluation/evaluation_metrics.json",
)

WHITELIST_TREE_DIRS: tuple[str, ...] = (
    "src",
    "tests",
    "docs",
    "policies",
    "prompts",
    "data/input",
)

EXCLUDED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        "__MACOSX",
        ".git",
        ".idea",
        ".vscode",
        "dist",
    }
)

EXCLUDED_FILE_NAMES: frozenset[str] = frozenset({".DS_Store", ".env", ".gitkeep"})
EXCLUDED_SUFFIXES: frozenset[str] = frozenset({".pyc", ".pyo", ".pyd", ".log", ".tmp", ".zip"})

_GOOGLE_KEY_RE = re.compile(r"AIza[0-9A-Za-z\-_]{15,}")
_OPENAI_LIKE_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")
_ENV_KEY_ASSIGN_RE = re.compile(
    r"^[ \t]*GEMINI_API_KEY[ \t]*=[ \t]*(.*?)[ \t]*$", re.MULTILINE
)
_PLACEHOLDER_VALUES: frozenset[str] = frozenset(
    {"", "your_api_key_here", "your-gemini-api-key", "<your_gemini_api_key>", "placeholder"}
)
_TEXT_SCAN_SUFFIXES: frozenset[str] = frozenset(
    {".py", ".md", ".txt", ".csv", ".json", ".example", ".gitignore", ""}
)


class ReleaseBuildError(RuntimeError):
    """Raised when pre-packaging or post-packaging release verification fails."""


@dataclass(frozen=True)
class ReleasePackageSummary:
    """Summary of a verified release ZIP build."""

    zip_path: Path
    file_count: int
    compressed_bytes: int
    uncompressed_bytes: int
    packaged_files: tuple[str, ...]


def is_excluded_relpath(rel_path: Path) -> bool:
    """Return True if any directory segment, filename, or suffix is forbidden."""
    parts = rel_path.parts
    if any(part in EXCLUDED_DIR_NAMES for part in parts[:-1]):
        return True
    name = rel_path.name
    if name in EXCLUDED_FILE_NAMES or name in EXCLUDED_DIR_NAMES:
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if rel_path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def collect_whitelisted_files(project_root: Path) -> list[Path]:
    """Collect deterministically sorted whitelisted project files relative to project_root."""
    root = project_root.resolve()
    collected: dict[str, Path] = {}

    explicit_relpaths = (
        *REQUIRED_ROOT_FILES,
        "scripts/build_release.py",
        *REQUIRED_OUTPUT_DELIVERABLES,
    )
    for rel_str in explicit_relpaths:
        rel_path = Path(rel_str)
        if is_excluded_relpath(rel_path):
            raise ReleaseBuildError(f"Whitelisted path matches exclusion rule: {rel_str}")
        full_path = root / rel_path
        if not full_path.is_file():
            raise ReleaseBuildError(f"Required release file is missing: {rel_str}")
        collected[rel_path.as_posix()] = full_path

    for tree_dir_str in WHITELIST_TREE_DIRS:
        tree_root = root / tree_dir_str
        if not tree_root.is_dir():
            raise ReleaseBuildError(f"Required source/resource directory missing: {tree_dir_str}")

        for current_root, dirnames, filenames in os.walk(tree_root):
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIR_NAMES)
            for fname in sorted(filenames):
                full_path = Path(current_root) / fname
                rel_path = full_path.relative_to(root)
                if is_excluded_relpath(rel_path):
                    continue
                collected[rel_path.as_posix()] = full_path

    return [collected[key] for key in sorted(collected)]


def _extract_env_secret_candidates(project_root: Path) -> set[str]:
    """Collect any active local secret values so they can never be packaged."""
    secrets: set[str] = set()
    env_val = os.environ.get("GEMINI_API_KEY", "").strip()
    if len(env_val) >= 8 and env_val.lower() not in _PLACEHOLDER_VALUES:
        secrets.add(env_val)

    local_env = project_root / ".env"
    if local_env.is_file():
        text = local_env.read_text(encoding="utf-8", errors="ignore")
        for match in _ENV_KEY_ASSIGN_RE.finditer(text):
            val = match.group(1).strip().strip("\"'")
            if len(val) >= 8 and val.lower() not in _PLACEHOLDER_VALUES:
                secrets.add(val)
    return secrets


def _verify_no_secrets(project_root: Path, candidate_files: Sequence[Path]) -> None:
    """Verify no .env files or real secrets appear in candidate packaged files."""
    active_secrets = _extract_env_secret_candidates(project_root)

    for full_path in candidate_files:
        rel_path = full_path.relative_to(project_root.resolve())
        rel_posix = rel_path.as_posix()

        if rel_path.name == ".env" or (
            rel_path.name.startswith(".env.") and rel_path.name != ".env.example"
        ):
            raise ReleaseBuildError(f"Secret environment file must not be packaged: {rel_posix}")

        if full_path.suffix.lower() not in _TEXT_SCAN_SUFFIXES and full_path.name not in {
            ".gitignore",
            ".env.example",
        }:
            continue

        content = full_path.read_text(encoding="utf-8", errors="ignore")

        if rel_posix == ".env.example":
            for match in _ENV_KEY_ASSIGN_RE.finditer(content):
                assigned = match.group(1).strip().strip("\"'")
                if assigned and assigned.lower() not in _PLACEHOLDER_VALUES:
                    raise ReleaseBuildError(
                        f".env.example must contain placeholders only, found non-empty value for GEMINI_API_KEY"
                    )

        for secret in active_secrets:
            if secret in content:
                raise ReleaseBuildError(
                    f"Active secret value leaked in packaged file: {rel_posix}"
                )

        # Scan non-test files strictly for API key signatures; test files may mock key formats.
        if not rel_posix.startswith("tests/"):
            if _GOOGLE_KEY_RE.search(content) or _OPENAI_LIKE_KEY_RE.search(content):
                raise ReleaseBuildError(
                    f"Potential real API key pattern detected in packaged file: {rel_posix}"
                )
            for match in _ENV_KEY_ASSIGN_RE.finditer(content):
                assigned = match.group(1).strip().strip("\"'")
                if (
                    assigned
                    and not assigned.lower().startswith(("your_", "placeholder", "<"))
                    and "example" not in rel_posix
                    and len(assigned) >= 12
                ):
                    raise ReleaseBuildError(
                        f"Hardcoded GEMINI_API_KEY assignment detected in {rel_posix}"
                    )


def _verify_beep_submission_csv(csv_path: Path) -> None:
    """Validate the official 3-column 200-row Beep submission CSV."""
    if not csv_path.is_file():
        raise ReleaseBuildError(f"Official Beep submission CSV not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["message_id", "intent", "draft_reply"]:
            raise ReleaseBuildError(
                f"beep_submission.csv must have 3 columns ['message_id', 'intent', 'draft_reply'], "
                f"got {reader.fieldnames}"
            )
        rows = list(reader)

    if len(rows) != 200:
        raise ReleaseBuildError(f"beep_submission.csv must have 200 rows, got {len(rows)}")

    non_empty_replies = sum(1 for row in rows if row["draft_reply"].strip())
    if non_empty_replies != 10:
        raise ReleaseBuildError(
            f"beep_submission.csv must have exactly 10 draft replies, found {non_empty_replies}"
        )

    for idx, row in enumerate(rows, start=1):
        if row["intent"] not in ALLOWED_INTENTS_SET:
            raise ReleaseBuildError(
                f"beep_submission.csv row {idx} has invalid intent {row['intent']!r}"
            )


def _verify_recorded_tests(project_root: Path, *, run_tests: bool = False) -> None:
    """Verify tests pass live (if run_tests=True) or have a clean recorded test result."""
    if run_tests:
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/", "-q"],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise ReleaseBuildError(
                f"Test suite failed prior to packaging (exit={completed.returncode}):\n"
                f"{completed.stdout}\n{completed.stderr}"
            )
        return

    cache_dir = project_root / ".pytest_cache" / "v" / "cache"
    lastfailed_path = cache_dir / "lastfailed"
    nodeids_path = cache_dir / "nodeids"
    if lastfailed_path.is_file() and nodeids_path.is_file():
        try:
            lastfailed = json.loads(lastfailed_path.read_text(encoding="utf-8"))
            nodeids = json.loads(nodeids_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ReleaseBuildError(f"Corrupt pytest cache metadata: {exc}") from exc
        if isinstance(lastfailed, dict) and len(lastfailed) > 0:
            raise ReleaseBuildError(
                f"Pytest cache records failing tests: {sorted(lastfailed.keys())}"
            )
        if isinstance(nodeids, list) and len(nodeids) > 0 and lastfailed == {}:
            return

    qa_report = project_root / "data" / "output" / "final_qa_report.md"
    if qa_report.is_file():
        qa_text = qa_report.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"\b\d+\s+passed\b", qa_text) and re.search(
            r"\b0\s+failed\b", qa_text, re.IGNORECASE
        ):
            return

    raise ReleaseBuildError(
        "No clean recorded test result found (.pytest_cache or final_qa_report.md); "
        "run pytest or pass --run-tests."
    )


def verify_release_inputs(
    project_root: Path,
    candidate_files: Sequence[Path],
    *,
    run_tests: bool = False,
) -> None:
    """Run all pre-packaging verification checks before writing the ZIP archive."""
    root = project_root.resolve()
    rel_set = {path.relative_to(root).as_posix() for path in candidate_files}

    # 1. Verify required source & config files exist.
    missing_core = [p for p in (*REQUIRED_ROOT_FILES, *REQUIRED_CORE_FILES) if p not in rel_set]
    if missing_core:
        raise ReleaseBuildError(f"Missing required source/config files: {missing_core}")

    if not any(p.startswith("tests/") and p.endswith(".py") for p in rel_set):
        raise ReleaseBuildError("No Python test files found under tests/")

    # 2. Verify requirements.txt is non-empty.
    req_lines = [
        line.strip()
        for line in (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not req_lines:
        raise ReleaseBuildError("requirements.txt must list required dependencies")

    # 3. Verify documentation files are non-empty.
    for doc_rel in REQUIRED_DOC_FILES:
        doc_path = root / doc_rel
        if not doc_path.is_file() or not doc_path.read_text(encoding="utf-8").strip():
            raise ReleaseBuildError(f"Documentation file is missing or empty: {doc_rel}")

    # 4. Verify the official three-column CSV exists and satisfies schema rules.
    _verify_beep_submission_csv(root / "data/output/beep_submission.csv")

    # 5. Verify final QA report exists and is non-empty.
    qa_report = root / "data/output/final_qa_report.md"
    if not qa_report.is_file() or not qa_report.read_text(encoding="utf-8").strip():
        raise ReleaseBuildError("Final QA report missing or empty: data/output/final_qa_report.md")

    # 6. Verify no actual secret values are packaged.
    _verify_no_secrets(root, candidate_files)

    # 7. Verify tests have a recorded clean result (or run live when requested).
    _verify_recorded_tests(root, run_tests=run_tests)


def verify_release_zip(zip_path: Path) -> ReleasePackageSummary:
    """Reopen and validate the generated release ZIP against strict cleanliness and completeness rules."""
    if not zip_path.is_file():
        raise ReleaseBuildError(f"Generated ZIP archive does not exist: {zip_path}")

    with zipfile.ZipFile(zip_path, "r") as zf:
        corrupt_member = zf.testzip()
        if corrupt_member is not None:
            raise ReleaseBuildError(f"Corrupt ZIP entry detected: {corrupt_member}")

        names = zf.namelist()
        if not names:
            raise ReleaseBuildError("Generated ZIP archive is empty")

        for member in names:
            rel = Path(member)
            parts = rel.parts
            if any(part in EXCLUDED_DIR_NAMES for part in parts):
                raise ReleaseBuildError(f"Forbidden directory/metadata entry inside ZIP: {member}")
            if rel.name in EXCLUDED_FILE_NAMES or (
                rel.name.startswith(".env.") and rel.name != ".env.example"
            ):
                raise ReleaseBuildError(f"Forbidden file inside ZIP: {member}")
            if rel.suffix.lower() in EXCLUDED_SUFFIXES:
                raise ReleaseBuildError(f"Forbidden file extension inside ZIP: {member}")

        name_set = set(names)
        required_all = (
            *REQUIRED_ROOT_FILES,
            *REQUIRED_DOC_FILES,
            *REQUIRED_CORE_FILES,
            *REQUIRED_OUTPUT_DELIVERABLES,
        )
        missing_deliverables = [req for req in required_all if req not in name_set]
        if missing_deliverables:
            raise ReleaseBuildError(
                f"Required deliverables missing from generated ZIP: {missing_deliverables}"
            )

        uncompressed_bytes = sum(info.file_size for info in zf.infolist())

    compressed_bytes = zip_path.stat().st_size
    return ReleasePackageSummary(
        zip_path=zip_path,
        file_count=len(names),
        compressed_bytes=compressed_bytes,
        uncompressed_bytes=uncompressed_bytes,
        packaged_files=tuple(sorted(names)),
    )


def build_release_archive(
    *,
    project_root: Path = PROJECT_ROOT,
    output_zip_path: Path | None = None,
    run_tests: bool = False,
) -> ReleasePackageSummary:
    """Verify project deliverables, build a clean whitelisted ZIP, and audit the reopened archive."""
    root = project_root.resolve()
    target_zip = (output_zip_path or (root / "dist" / DEFAULT_RELEASE_ZIP.name)).resolve()

    candidate_files = collect_whitelisted_files(root)
    verify_release_inputs(root, candidate_files, run_tests=run_tests)

    target_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = target_zip.with_suffix(".zip.staging")
    if tmp_zip.exists():
        tmp_zip.unlink()

    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in candidate_files:
                arcname = file_path.relative_to(root).as_posix()
                zf.write(file_path, arcname=arcname)
        tmp_zip.replace(target_zip)
        return verify_release_zip(target_zip)
    except Exception:
        if tmp_zip.exists():
            tmp_zip.unlink()
        if target_zip.exists():
            target_zip.unlink()
        raise


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for building and verifying the submission ZIP."""
    parser = argparse.ArgumentParser(
        description="Build and verify the clean whitelisted release ZIP archive."
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=PROJECT_ROOT,
        help="Path to repository root (defaults to current project root).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output ZIP path (defaults to dist/beep-support-inbox-automation-final.zip).",
    )
    parser.add_argument(
        "--run-tests",
        action="store_true",
        help="Execute pytest tests/ live before packaging (instead of checking recorded cache/QA report).",
    )
    parser.add_argument(
        "--list-files",
        action="store_true",
        help="Print every file inside the verified release ZIP.",
    )
    args = parser.parse_args(argv)

    try:
        summary = build_release_archive(
            project_root=args.project_root,
            output_zip_path=args.output,
            run_tests=args.run_tests,
        )
    except ReleaseBuildError as exc:
        print(f"Release build failed: {exc}", file=sys.stderr)
        return 1

    print(f"Release archive built and verified: {summary.zip_path}")
    print(f"File count:        {summary.file_count}")
    print(f"Compressed size:   {summary.compressed_bytes:,} bytes")
    print(f"Uncompressed size: {summary.uncompressed_bytes:,} bytes")
    if args.list_files:
        print("Packaged files:")
        for rel in summary.packaged_files:
            print(f"  - {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
