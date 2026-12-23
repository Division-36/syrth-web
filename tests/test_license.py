"""Licence detection and the input archive."""

from __future__ import annotations

import tarfile
from pathlib import Path

from syrth_web.license_scan import detect_license, is_allowed
from syrth_web.pipeline import archive_input

MIT = """MIT License

Copyright (c) 2024 Someone

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction.
"""

APACHE = """                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/
"""

GPL = """                    GNU GENERAL PUBLIC LICENSE
                       Version 3, 29 June 2007
"""


def _repo(tmp_path: Path, name: str, text: str) -> Path:
    (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_permissive_licences_are_detected_and_allowed(tmp_path: Path):
    assert detect_license(_repo(tmp_path, "LICENSE", MIT)) == ("MIT", "LICENSE")
    assert is_allowed("MIT")
    other = tmp_path / "apache"
    other.mkdir()
    assert detect_license(_repo(other, "LICENSE", APACHE)) == ("Apache-2.0", "LICENSE")
    assert is_allowed("Apache-2.0")


def test_copyleft_is_detected_and_refused(tmp_path: Path):
    assert detect_license(_repo(tmp_path, "LICENSE", GPL)) == ("GPL-3.0", "LICENSE")
    assert not is_allowed("GPL-3.0")


def test_no_licence_is_unknown_and_refused(tmp_path: Path):
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    assert detect_license(tmp_path) == ("unknown", "")
    assert not is_allowed("unknown")


def test_an_spdx_line_wins_and_names_its_file(tmp_path: Path):
    _repo(tmp_path, "COPYING", "# SPDX-License-Identifier: BSD-3-Clause\n")
    assert detect_license(tmp_path) == ("BSD-3-Clause", "COPYING")


def test_the_input_archive_contains_only_the_tree(tmp_path: Path):
    checkout = tmp_path / "repo"
    (checkout / "pkg").mkdir(parents=True)
    (checkout / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    (checkout / "README").write_text("hi\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret\n", encoding="utf-8")
    (checkout / "link").symlink_to(outside)

    target = tmp_path / "dataset" / "job.input.tar.gz"
    size = archive_input(checkout, target)
    assert size > 0
    with tarfile.open(target) as archive:
        names = sorted(archive.getnames())
    assert names == ["README", "pkg/mod.py"]
