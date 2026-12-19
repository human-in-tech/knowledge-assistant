"""Preview or index supported documents from a local directory."""

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

from app.core.config import get_settings
from app.ingestion.service import IngestionService
from app.storage.database import SessionLocal, initialize_database

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}


def _safe_error_message(error: Exception, root: Path, path: Path) -> str:
    message = str(error)
    for value in {str(path), path.as_posix(), str(root), root.as_posix()}:
        if value:
            message = message.replace(value, "<local-path>")
    return message[:300]


def _source_uri(root: Path, relative_path: Path) -> str:
    root_name = quote(root.name or "documents", safe="")
    relative = quote(relative_path.as_posix(), safe="/")
    return f"local-folder://{root_name}/{relative}"


def _enumerate_files(root: Path, max_files: int) -> list[dict]:
    if root.is_symlink():
        raise ValueError("The import root must not be a symbolic link")
    try:
        resolved_root = root.expanduser().resolve(strict=True)
    except OSError as exc:
        raise ValueError("The import directory is unavailable") from exc
    if not resolved_root.is_dir():
        raise ValueError("The import path must be a directory")

    entries: list[dict] = []
    candidate_count = 0
    for current, directory_names, file_names in os.walk(
        resolved_root, topdown=True, followlinks=False
    ):
        current_path = Path(current)
        kept_directories = []
        for directory_name in sorted(directory_names):
            child = current_path / directory_name
            relative = child.relative_to(resolved_root)
            if child.is_symlink():
                entries.append(
                    {
                        "relative_path": relative.as_posix(),
                        "status": "skipped_symlink",
                        "reason": "Symbolic links are not followed",
                    }
                )
            elif directory_name.startswith("."):
                entries.append(
                    {
                        "relative_path": relative.as_posix(),
                        "status": "skipped_hidden",
                        "reason": "Hidden directories are not scanned",
                    }
                )
            else:
                kept_directories.append(directory_name)
        directory_names[:] = kept_directories

        for file_name in sorted(file_names):
            path = current_path / file_name
            relative = path.relative_to(resolved_root)
            if path.is_symlink():
                entries.append(
                    {
                        "relative_path": relative.as_posix(),
                        "status": "skipped_symlink",
                        "reason": "Symbolic links are not indexed",
                    }
                )
                continue
            if file_name.startswith("."):
                entries.append(
                    {
                        "relative_path": relative.as_posix(),
                        "status": "skipped_hidden",
                        "reason": "Hidden files are not indexed",
                    }
                )
                continue
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                entries.append(
                    {
                        "relative_path": relative.as_posix(),
                        "status": "skipped_unsupported",
                        "reason": "Unsupported file extension",
                    }
                )
                continue
            if candidate_count >= max_files:
                entries.append(
                    {
                        "relative_path": relative.as_posix(),
                        "status": "skipped_batch_limit",
                        "reason": f"The configured batch limit is {max_files} files",
                    }
                )
                continue
            try:
                size = path.stat().st_size
            except OSError as exc:
                entries.append(
                    {
                        "relative_path": relative.as_posix(),
                        "status": "failed",
                        "reason": type(exc).__name__,
                    }
                )
                continue
            candidate_count += 1
            entries.append(
                {
                    "relative_path": relative.as_posix(),
                    "filename": path.name,
                    "source_uri": _source_uri(resolved_root, relative),
                    "size_bytes": size,
                    "status": "candidate",
                }
            )
    entries.sort(key=lambda entry: entry["relative_path"].casefold())
    return entries


def import_directory(directory: Path, *, apply: bool = False) -> dict:
    root = directory.expanduser().resolve(strict=True)
    settings = get_settings()
    entries = _enumerate_files(directory, settings.max_batch_import_files)
    candidates = [entry for entry in entries if entry["status"] == "candidate"]

    for entry in candidates:
        if entry["size_bytes"] > settings.max_upload_bytes:
            entry["status"] = "skipped_oversized"
            entry["reason"] = "File exceeds the configured upload size limit"
        elif not apply:
            entry["status"] = "would_import"

    if apply and any(entry["status"] == "candidate" for entry in entries):
        initialize_database()
        with SessionLocal() as session:
            service = IngestionService()
            for entry in entries:
                if entry["status"] != "candidate":
                    continue
                path = root / Path(entry["relative_path"])
                try:
                    safe_path = path.resolve(strict=True)
                    safe_path.relative_to(root)
                    if path.is_symlink() or not safe_path.is_file():
                        raise ValueError("File changed or became a symbolic link during import")
                    with safe_path.open("rb") as source:
                        content = source.read(settings.max_upload_bytes + 1)
                    if len(content) > settings.max_upload_bytes:
                        raise ValueError("File exceeds the configured upload size limit")
                    result = service.ingest_file_result(
                        session,
                        entry["filename"],
                        content,
                        source_uri=entry["source_uri"],
                    )
                    entry["status"] = "indexed" if result.created else "duplicate"
                    entry["document_id"] = result.document.id
                    entry["indexed_filename"] = result.document.filename
                except Exception as exc:
                    session.rollback()
                    entry["status"] = "failed"
                    entry["reason"] = type(exc).__name__
                    entry["detail"] = _safe_error_message(exc, root, path)

    counts: dict[str, int] = {}
    for entry in entries:
        status = entry["status"]
        counts[status] = counts.get(status, 0) + 1
    return {
        "mode": "apply" if apply else "dry_run",
        "root_name": root.name,
        "file_count": len(entries),
        "counts": counts,
        "files": entries,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Local directory to scan recursively")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually index files; without this flag, only write a dry-run manifest",
    )
    arguments = parser.parse_args()
    try:
        report = import_directory(arguments.directory, apply=arguments.apply)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Import stopped: {exc}\n")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report["counts"].get("failed", 0) > 0)


if __name__ == "__main__":
    sys.exit(main())
