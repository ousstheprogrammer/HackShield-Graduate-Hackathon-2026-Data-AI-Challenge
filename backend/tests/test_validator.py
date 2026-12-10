import pytest

from app.ingestion.validator import ValidationFailure, ensure_within, resolve_within, safe_filename, validate_file

try:
    import pymupdf as fitz
except ImportError:
    import fitz


def _png(path):
    from PIL import Image
    Image.new("RGB", (8, 8), "red").save(path)
    return path


def _pdf(path, text="hello"):
    d = fitz.open(); d.new_page().insert_text((72, 72), text); d.save(path); d.close()
    return path


def test_valid_files_accepted(tmp_path):
    assert validate_file(_png(tmp_path / "a.png")).kind == "image"
    assert validate_file(_pdf(tmp_path / "a.pdf")).kind == "document"
    (tmp_path / "a.txt").write_text("ok", encoding="utf-8")
    assert validate_file(tmp_path / "a.txt").kind == "document"
    (tmp_path / "a.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    assert validate_file(tmp_path / "a.svg").kind == "image"


@pytest.mark.parametrize("name", ["x.exe", "x.docx", "x"])
def test_unsupported_extension(tmp_path, name):
    (tmp_path / name).write_bytes(b"data")
    with pytest.raises(ValidationFailure) as e:
        validate_file(tmp_path / name)
    assert e.value.code == "unsupported_extension"


def test_empty_and_missing(tmp_path):
    (tmp_path / "e.txt").write_bytes(b"")
    with pytest.raises(ValidationFailure, match="empty_file"):
        validate_file(tmp_path / "e.txt")
    with pytest.raises(ValidationFailure, match="file_missing"):
        validate_file(tmp_path / "nope.png")


def test_size_limit(tmp_path):
    (tmp_path / "big.txt").write_bytes(b"a" * (1024 * 1024 + 1))
    with pytest.raises(ValidationFailure, match="file_too_large"):
        validate_file(tmp_path / "big.txt", max_mb=1)


def test_mime_mismatch_and_magic(tmp_path):
    p = _png(tmp_path / "a.png")
    with pytest.raises(ValidationFailure, match="mime_mismatch"):
        validate_file(p, claimed_mime="application/pdf")
    fake = tmp_path / "fake.png"; fake.write_bytes(b"MZ not a png at all")
    with pytest.raises(ValidationFailure, match="bad_magic_bytes"):
        validate_file(fake)


@pytest.mark.parametrize("name,data", [("c.png", b"\x89PNG\r\n\x1a\ngarbage"), ("c.pdf", b"%PDF-1.4 garbage"),
                                       ("c.jpg", b"\xff\xd8\xffgarbage"), ("c.svg", b"<svg><unclosed>"),
                                       ("c.txt", b"bin\x00ary")])
def test_corrupted_files_rejected(tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    with pytest.raises(ValidationFailure) as e:
        validate_file(tmp_path / name)
    assert e.value.code == "corrupted_file"


def test_svg_with_entities_rejected(tmp_path):
    (tmp_path / "x.svg").write_text('<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    with pytest.raises(ValidationFailure, match="corrupted_file"):
        validate_file(tmp_path / "x.svg")


@pytest.mark.parametrize("raw,expected", [("../../etc/passwd", "passwd"), ("C:\\Users\\x\\evil.png", "evil.png"),
                                          (".hidden.txt", "hidden.txt"), ("a b$c.pdf", "a_b_c.pdf"), ("", "file")])
def test_safe_filename(raw, expected):
    assert safe_filename(raw) == expected


def test_path_traversal_blocked(tmp_path):
    root = tmp_path / "root"; root.mkdir()
    assert resolve_within(root, "a/b.txt").is_relative_to(root.resolve())
    with pytest.raises(ValidationFailure, match="path_traversal"):
        resolve_within(root, "../outside.txt")
    with pytest.raises(ValidationFailure, match="path_traversal"):
        ensure_within(root, tmp_path / "outside.txt")


def test_generic_octet_stream_mime_is_accepted_but_content_still_checked(tmp_path):
    assert validate_file(_png(tmp_path / "g.png"), claimed_mime="application/octet-stream").kind == "image"
    fake = tmp_path / "f.png"; fake.write_bytes(b"not a png")
    with pytest.raises(ValidationFailure, match="bad_magic_bytes"):
        validate_file(fake, claimed_mime="application/octet-stream")
