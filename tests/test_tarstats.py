from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path
from typing import Any

from tarstats.cli import main
from tarstats.core import Stats, tarstat, tarstats

TEST_TAR = Path(__file__).parent / "testdata" / "testtar.tgz"


def _add_file(archive: tarfile.TarFile, name: str, payload: bytes) -> None:
    info = tarfile.TarInfo(name=name)
    info.size = len(payload)
    archive.addfile(info, io.BytesIO(payload))


def test_tarstat_collects_counts() -> None:
    stats = tarstat(str(TEST_TAR))

    assert stats.name.endswith("testtar.tgz")
    assert stats.size == 112640
    assert stats.filesize == 547
    assert stats.headersize == 6144
    assert stats.padding == 0
    assert stats.overhead == 6144
    assert stats.filecounter == 2
    assert stats.dircounter == 1
    assert stats.symlinkcounter == 1
    assert stats.hardlinkcounter == 0
    assert stats.devcounter == 0


def test_tarstats_returns_archive_stats_and_summary() -> None:
    archives, summary = tarstats([str(TEST_TAR), str(TEST_TAR)])

    assert len(archives) == 2
    assert summary.total is True
    assert summary.name == "total"
    assert summary.size == 225280
    assert summary.filesize == 1094
    assert summary.headersize == 12288
    assert summary.padding == 0
    assert summary.overhead == 12288
    assert summary.filecounter == 4


def test_tarstat_block_alignment_padding(tmp_path: Path) -> None:
    archive_path = tmp_path / "alignment.tar"
    with tarfile.open(archive_path, "w", format=tarfile.USTAR_FORMAT) as archive:
        _add_file(archive, "empty.bin", b"")
        _add_file(archive, "one.bin", b"a")
        _add_file(archive, "almost.bin", b"b" * 511)
        _add_file(archive, "exact.bin", b"c" * 512)
        _add_file(archive, "over.bin", b"d" * 513)

    stats = tarstat(str(archive_path))

    assert stats.filecounter == 5
    assert stats.size == 0 + 1 + 511 + 512 + 513
    assert stats.headersize == 5 * 512
    assert stats.padding == 0 + 511 + 1 + 0 + 511
    assert stats.overhead == stats.headersize + stats.padding
    assert stats.size + stats.overhead == 10 * 512


def test_tarstat_non_file_members_have_headers_and_zero_padding(tmp_path: Path) -> None:
    archive_path = tmp_path / "nonfiles.tar"
    with tarfile.open(archive_path, "w", format=tarfile.USTAR_FORMAT) as archive:
        directory = tarfile.TarInfo(name="dir")
        directory.type = tarfile.DIRTYPE
        archive.addfile(directory)

        symlink = tarfile.TarInfo(name="sym")
        symlink.type = tarfile.SYMTYPE
        symlink.linkname = "target"
        archive.addfile(symlink)

        hardlink = tarfile.TarInfo(name="lnk")
        hardlink.type = tarfile.LNKTYPE
        hardlink.linkname = "target"
        archive.addfile(hardlink)

        fifo = tarfile.TarInfo(name="pipe")
        fifo.type = tarfile.FIFOTYPE
        archive.addfile(fifo)

    stats = tarstat(str(archive_path))

    assert stats.size == 0
    assert stats.headersize == 4 * 512
    assert stats.padding == 0
    assert stats.overhead == 4 * 512
    assert stats.filecounter == 0
    assert stats.dircounter == 1
    assert stats.symlinkcounter == 1
    assert stats.hardlinkcounter == 1
    assert stats.devcounter == 1


def test_tarstat_long_filenames_extended_headers(tmp_path: Path) -> None:
    for fmt_name, tar_format in (
        ("gnu", tarfile.GNU_FORMAT),
        ("pax", tarfile.PAX_FORMAT),
    ):
        archive_path = tmp_path / f"long_{fmt_name}.tar"
        long_name = "a" * 120 + ".txt"
        very_long_name = "b" * 600 + ".txt"
        with tarfile.open(archive_path, "w", format=tar_format) as archive:
            _add_file(archive, long_name, b"hello")
            _add_file(archive, very_long_name, b"x")

        stats = tarstat(str(archive_path))

        # 124-char name: 512 ext header + 512 ext payload + 512 ustar header = 1536
        # 604-char name: 512 ext header + 1024 ext payload + 512 ustar header = 2048
        assert stats.size == 6
        assert stats.headersize == 1536 + 2048
        assert stats.padding == 507 + 511
        assert stats.overhead == 1536 + 2048 + 507 + 511


def test_tarstat_global_pax_header(tmp_path: Path) -> None:
    archive_path = tmp_path / "global_pax.tar"
    with tarfile.open(
        archive_path,
        "w",
        format=tarfile.PAX_FORMAT,
        pax_headers={"comment": "archive-metadata"},
    ) as archive:
        _add_file(archive, "a.txt", b"hello")

    stats = tarstat(str(archive_path))

    # 1024-byte global PAX header + 512-byte member header
    assert stats.size == 5
    assert stats.headersize == 1536
    assert stats.padding == 507
    assert stats.overhead == 2043
    assert stats.size + stats.overhead == 2048


def test_tarstat_empty_archive(tmp_path: Path) -> None:
    archive_path = tmp_path / "empty.tar"
    with tarfile.open(archive_path, "w", format=tarfile.USTAR_FORMAT):
        pass

    stats = tarstat(str(archive_path))

    assert stats.size == 0
    assert stats.headersize == 0
    assert stats.padding == 0
    assert stats.overhead == 0
    assert stats.filecounter == 0


def test_stats_add_dict_and_text_formatting() -> None:
    first = Stats("a.tar", size=100, filesize=1024, headersize=512, padding=412, filecounter=1)
    second = Stats("b.tar", size=2000, filesize=2048, headersize=1536, padding=500, filecounter=2)

    combined = Stats("total", total=True)
    combined += first
    combined += second

    assert combined.headersize == 2048
    assert combined.padding == 912
    assert combined.overhead == 2960

    as_dict = combined.to_dict()
    assert as_dict == {
        "type": "total",
        "name": "total",
        "size": 2100,
        "filesize": 3072,
        "headersize": 2048,
        "padding": 912,
        "overhead": 2960,
        "files": 3,
        "dirs": 0,
        "symlinks": 0,
        "hardlinks": 0,
        "dev": 0,
    }

    raw_text = combined.to_text(human=False)
    assert "headersize: 2048\n" in raw_text
    assert "padding: 912\n" in raw_text
    assert "overhead: 2960\n" in raw_text

    human_text = combined.to_text(human=True)
    assert "headersize: 2K\n" in human_text
    assert "padding: 912\n" in human_text
    assert "overhead: 2K\n" in human_text


def test_tarstat_compressed_archive_with_padding(tmp_path: Path) -> None:
    archive_path = tmp_path / "compressed.tar.gz"
    with tarfile.open(archive_path, "w:gz", format=tarfile.USTAR_FORMAT) as archive:
        _add_file(archive, "one.txt", b"x")
        _add_file(archive, "two.txt", b"y" * 600)

    stats = tarstat(str(archive_path))

    assert stats.size == 601
    assert stats.headersize == 1024
    assert stats.padding == 511 + 424
    assert stats.overhead == 1959
    assert stats.filesize == archive_path.stat().st_size
    assert stats.filesize < stats.size + stats.overhead


def test_cli_json_with_totals(capsys: Any) -> None:
    rc = main(["--json", "--totals", str(TEST_TAR)])

    captured = capsys.readouterr()
    assert rc == 0
    lines = [line for line in captured.out.strip().splitlines() if line]
    assert len(lines) == 2
    archive_json = json.loads(lines[0])
    total_json = json.loads(lines[1])
    assert archive_json["type"] == "archive"
    assert archive_json["headersize"] == 6144
    assert archive_json["padding"] == 0
    assert archive_json["overhead"] == 6144
    assert total_json["type"] == "total"
    assert total_json["headersize"] == 6144
    assert total_json["padding"] == 0
    assert total_json["overhead"] == 6144


def test_cli_rejects_json_and_human_together(capsys: Any) -> None:
    rc = main(["--json", "--human", str(TEST_TAR)])

    captured = capsys.readouterr()
    assert rc == 2
    assert "mutually exclusive" in captured.err
