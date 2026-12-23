"""Detect a repository's licence from its own files.

The dataset keeps results (and the scanned input) only for repositories whose
licence allows reuse. Detection is offline, on the checkout, and every decision
records its evidence file.
"""

from __future__ import annotations

import re
from pathlib import Path

#: SPDX ids the dataset may keep. Permissive or public-domain licences only;
#: copyleft licences are detected and refused, and so is an unknown licence.
ALLOWED: frozenset[str] = frozenset(
    {"MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "ISC", "0BSD",
     "Unlicense", "CC0-1.0"}
)

#: Licence files, in the order they are checked.
CANDIDATES = ("LICENSE", "LICENSE.txt", "LICENSE.md", "LICENCE", "LICENCE.txt",
              "COPYING", "COPYING.txt", "LICENSE-MIT", "UNLICENSE")

_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("AGPL-3.0", ("GNU AFFERO GENERAL PUBLIC LICENSE",)),
    ("LGPL-3.0", ("GNU LESSER GENERAL PUBLIC LICENSE", "Version 3")),
    ("LGPL-2.1", ("GNU LESSER GENERAL PUBLIC LICENSE", "Version 2.1")),
    ("GPL-3.0", ("GNU GENERAL PUBLIC LICENSE", "Version 3")),
    ("GPL-2.0", ("GNU GENERAL PUBLIC LICENSE", "Version 2")),
    ("MPL-2.0", ("Mozilla Public License", "2.0")),
    ("Apache-2.0", ("Apache License", "Version 2.0")),
    ("MIT", ("Permission is hereby granted, free of charge",)),
    ("ISC", ("Permission to use, copy, modify, and/or distribute",)),
    ("BSD-3-Clause", ("Redistribution and use in source and binary forms",
                      "Neither the name")),
    ("BSD-2-Clause", ("Redistribution and use in source and binary forms",)),
    ("Unlicense", ("This is free and unencumbered software released into the public domain",)),
    ("CC0-1.0", ("CC0 1.0 Universal",)),
    ("0BSD", ("Zero-Clause BSD",)),
)

_SPDX_IN_FILE = re.compile(r"SPDX-License-Identifier:\s*([A-Za-z0-9.+-]+)")


def detect_license(root: Path) -> tuple[str, str]:
    """Return ``(spdx_id, evidence)``; ``("unknown", "")`` when nothing matches."""
    for name in CANDIDATES:
        path = root / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:20000]
        except OSError:
            continue
        match = _SPDX_IN_FILE.search(text)
        if match:
            return match.group(1), name
        for spdx, needles in _PATTERNS:
            if all(needle in text for needle in needles):
                return spdx, name
    # A licence can also be declared in package metadata.
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        match = re.search(r'^license\s*=\s*\{?\s*text\s*=\s*"([^"]+)"', text, re.M)
        if match:
            return match.group(1), "pyproject.toml"
    return "unknown", ""


def is_allowed(spdx: str) -> bool:
    return spdx in ALLOWED
