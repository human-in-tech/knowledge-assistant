import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ingestion import import_directory as importer


def settings(max_files=10, max_bytes=1024):
    return SimpleNamespace(max_batch_import_files=max_files, max_upload_bytes=max_bytes)


def test_directory_import_dry_run_is_recursive_and_reports_skips(tmp_path, monkeypatch):
    root = tmp_path / "Consulting Documents"
    (root / "policies").mkdir(parents=True)
    (root / ".private").mkdir()
    (root / "policies" / "guide.md").write_text("guide", encoding="utf-8")
    (root / ".private" / "hidden.txt").write_text("hidden", encoding="utf-8")
    (root / "table.csv").write_text("excluded", encoding="utf-8")
    (root / ".hidden.txt").write_text("hidden", encoding="utf-8")
    monkeypatch.setattr(importer, "get_settings", lambda: settings())
    monkeypatch.setattr(
        importer,
        "initialize_database",
        lambda: (_ for _ in ()).throw(AssertionError("dry-run must not initialize the database")),
    )

    result = importer.import_directory(root)
    rendered = json.dumps(result)

    assert result["mode"] == "dry_run"
    assert result["counts"] == {
        "skipped_hidden": 2,
        "skipped_unsupported": 1,
        "would_import": 1,
    }
    assert "policies/guide.md" in rendered
    assert str(root) not in rendered


def test_consultancy_fixture_corpus_is_accepted_by_folder_dry_run(monkeypatch):
    project_root = Path(__file__).resolve().parents[1]
    corpus = project_root / "evaluation" / "fixtures" / "consultancy"
    monkeypatch.setattr(importer, "get_settings", lambda: settings(max_files=500, max_bytes=20_000_000))

    manifest = importer.import_directory(corpus)
    extension_counts = {}
    for entry in manifest["files"]:
        extension = Path(entry["relative_path"]).suffix.lower()
        extension_counts[extension] = extension_counts.get(extension, 0) + 1

    assert manifest["counts"] == {"would_import": 15}
    assert extension_counts == {".md": 5, ".pdf": 5, ".txt": 5}


def test_directory_import_caps_supported_files(tmp_path, monkeypatch):
    root = tmp_path / "batch"
    root.mkdir()
    (root / "a.txt").write_text("small", encoding="utf-8")
    (root / "b.md").write_text("also small", encoding="utf-8")
    (root / "c.pdf").write_bytes(b"third file")
    monkeypatch.setattr(importer, "get_settings", lambda: settings(max_files=2, max_bytes=20))

    result = importer.import_directory(root)

    assert [entry["status"] for entry in result["files"]] == [
        "would_import",
        "would_import",
        "skipped_batch_limit",
    ]
    assert result["counts"]["skipped_batch_limit"] == 1


def test_directory_import_marks_oversized_supported_files(tmp_path, monkeypatch):
    root = tmp_path / "oversized"
    root.mkdir()
    (root / "a.txt").write_text("this is too large", encoding="utf-8")
    monkeypatch.setattr(importer, "get_settings", lambda: settings(max_bytes=5))

    result = importer.import_directory(root)

    assert result["files"][0]["status"] == "skipped_oversized"


def test_directory_import_skips_file_and_directory_symlinks(tmp_path, monkeypatch):
    root = tmp_path / "import"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("not imported", encoding="utf-8")
    try:
        (root / "linked.txt").symlink_to(outside / "secret.txt")
        (root / "linked-folder").symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symbolic links are unavailable: {type(exc).__name__}")
    monkeypatch.setattr(importer, "get_settings", lambda: settings())

    result = importer.import_directory(root)

    assert result["counts"] == {"skipped_symlink": 2}


def test_directory_import_apply_keeps_per_file_results_and_sanitizes_paths(tmp_path, monkeypatch):
    root = tmp_path / "private-client-folder"
    root.mkdir()
    (root / "a.txt").write_text("good", encoding="utf-8")
    (root / "b.txt").write_text("bad", encoding="utf-8")
    (root / "c.md").write_text("duplicate", encoding="utf-8")
    monkeypatch.setattr(importer, "get_settings", lambda: settings())

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def rollback(self):
            return None

    class FakeService:
        def ingest_file_result(self, session, filename, content, source_uri):
            if filename == "b.txt":
                raise ValueError(f"invalid content in {root / filename}")
            return SimpleNamespace(
                created=filename == "a.txt",
                document=SimpleNamespace(id=filename, filename=filename),
            )

    monkeypatch.setattr(importer, "initialize_database", lambda: None)
    monkeypatch.setattr(importer, "SessionLocal", FakeSession)
    monkeypatch.setattr(importer, "IngestionService", FakeService)

    result = importer.import_directory(root, apply=True)
    statuses = [entry["status"] for entry in result["files"]]
    failure = result["files"][1]

    assert statuses == ["indexed", "failed", "duplicate"]
    assert result["counts"] == {"indexed": 1, "failed": 1, "duplicate": 1}
    assert str(root) not in failure["detail"]
    assert result["files"][0]["source_uri"] == "local-folder://private-client-folder/a.txt"
