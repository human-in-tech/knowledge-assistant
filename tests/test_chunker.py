import pytest

from app.processing.chunker import chunk_text


def test_chunk_text_is_deterministic_and_overlaps():
    words = [f"w{i}" for i in range(12)]
    first = chunk_text(" ".join(words), chunk_size=5, overlap=2)
    assert first == chunk_text(" ".join(words), chunk_size=5, overlap=2)
    assert first[0].split() == words[:5]
    assert first[1].split()[:2] == words[3:5]


def test_chunk_text_handles_empty_and_bad_settings():
    assert chunk_text(" \n ") == []
    with pytest.raises(ValueError):
        chunk_text("hello", chunk_size=5, overlap=5)
