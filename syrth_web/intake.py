"""Repository URL and ref validation.

The raw user string is never passed to git, a shell or a filesystem path. It is
parsed, every segment is validated, and the clone URL is rebuilt from the
validated pieces.
"""

from __future__ import annotations

import dataclasses
import re
from urllib.parse import urlsplit

#: Accepted hosts, and how many path segments each may have: (min, max).
HOSTS: dict[str, tuple[int, int]] = {
    "github.com": (2, 2),
    "gitlab.com": (2, 5),
}

MAX_URL_LENGTH = 2048
MAX_REF_LENGTH = 255

_SEGMENT = re.compile(r"^(?!-)[A-Za-z0-9._][A-Za-z0-9_.-]{0,99}$")
_HEX = re.compile(r"^[0-9a-fA-F]{40}$|^[0-9a-fA-F]{64}$")
_REF_FORBIDDEN = set(" ~^:?*[\\")


class IntakeError(ValueError):
    """The submitted repository URL or ref is not acceptable."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclasses.dataclass(frozen=True)
class RepoURL:
    host: str
    owner: str
    name: str
    ref: str | None = None

    @property
    def segments(self) -> tuple[str, ...]:
        owner_parts = tuple(self.owner.split("/"))
        return (*owner_parts, self.name)

    @property
    def canonical_url(self) -> str:
        return f"https://{self.host}/" + "/".join(self.segments)

    def clone_url(self) -> str:
        """The URL git gets: rebuilt, never the user's string."""
        return self.canonical_url + ".git"


def _validate_segment(segment: str) -> None:
    if segment in (".", "..") or not _SEGMENT.match(segment):
        raise IntakeError(
            "invalid_segment",
            f"repository path segment {segment!r} is not allowed",
        )


def validate_ref(ref: str | None) -> str | None:
    """Validate a branch or tag name against git's own rules."""
    if ref is None:
        return None
    ref = ref.strip()
    if not ref:
        return None
    if len(ref) > MAX_REF_LENGTH:
        raise IntakeError("ref_too_long", f"a ref is at most {MAX_REF_LENGTH} characters")
    if _HEX.match(ref):
        raise IntakeError(
            "ref_must_be_branch_or_tag",
            "v1 clones branches and tags; a commit id needs a fetch-then-checkout path",
        )
    if (
        ref.startswith("-")
        or ref.startswith("/")
        or ref.endswith("/")
        or ref.endswith(".")
        or ref.endswith(".lock")
        or ".." in ref
        or "@{" in ref
        or "//" in ref
        or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in ref)
        or _REF_FORBIDDEN & set(ref)
    ):
        raise IntakeError("invalid_ref", f"{ref!r} is not a valid branch or tag name")
    return ref


def parse_repo_url(raw: str, ref: str | None = None) -> RepoURL:
    """Validate ``raw`` and return the canonical repository and ref."""
    if not isinstance(raw, str) or not raw.strip():
        raise IntakeError("missing_url", "a repository URL is required")
    raw = raw.strip()
    if len(raw) > MAX_URL_LENGTH:
        raise IntakeError("url_too_long", f"a URL is at most {MAX_URL_LENGTH} characters")

    parts = urlsplit(raw)
    if parts.scheme != "https":
        raise IntakeError("https_only", "only https:// repository URLs are accepted")
    if parts.username or parts.password:
        raise IntakeError("userinfo_not_allowed", "credentials in the URL are not accepted")
    if parts.port is not None:
        raise IntakeError("port_not_allowed", "the URL must not name a port")
    if parts.query or parts.fragment:
        raise IntakeError("query_not_allowed", "the URL must not carry a query or fragment")
    if "%" in parts.path:
        raise IntakeError("percent_encoding", "percent-encoded paths are rejected, not decoded")

    host = (parts.hostname or "").lower()
    if host == "www.github.com":
        host = "github.com"
    if host not in HOSTS:
        raise IntakeError(
            "unsupported_host", f"only {', '.join(sorted(HOSTS))} repositories are accepted"
        )

    segments = [segment for segment in parts.path.split("/") if segment]
    if segments and segments[-1].endswith(".git"):
        segments[-1] = segments[-1][: -len(".git")]
    low, high = HOSTS[host]
    if not low <= len(segments) <= high:
        raise IntakeError(
            "bad_path",
            f"{host} URLs need {low} to {high} path segments, got {len(segments)}",
        )
    for segment in segments:
        _validate_segment(segment)

    owner = "/".join(segments[:-1])
    return RepoURL(host=host, owner=owner, name=segments[-1], ref=validate_ref(ref))
