"""Which PR comments may wake a wait, and how a waking one is described.

:mod:`forge.pr_watch` exits on a comment or approval because a reviewer is
waiting. Two kinds of comment are nobody's review: the ones forge posts
itself (wrap-up, squash message) and the ones a consumer's own CI posts.
Forge can recognise only the first by its markers, so a consumer names
the second by author in ``[tool.forge.pr].watch_ignore_authors``.

Authors, never markers, are what a consumer may ignore: a PR comment is
world-writable, so anyone could paste a marker and silence themselves.
One residual: ``gh pr view`` reports the app ``name[bot]`` as ``name``, so
a person registered under an ignored bot's bare name is ignored too. That
is why ignored comments are logged, never dropped.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from forge.config import read_tool_forge_section, str_list
from forge.gh_comments import FORGE_COMMENT_MARKERS
from forge.git_utils import gh_api
from forge.plan_staleness import WriterCheck
from forge.plan_staleness_gh import GhSource
from forge.pr_watch_log import flatten


if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path


#: The ``authorAssociation`` values taken for write access when the
#: permission itself cannot be read.
_WRITE_ASSOCIATIONS: Final = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})

#: How REST spells an app account; ``gh pr view`` drops it.
_BOT_SUFFIX: Final = "[bot]"

#: Longest an author or association may be inside an alert line.
_FIELD_MAX: Final = 120

#: Enough of a commit id to recognise it.
_SHA_CHARS: Final = 7

#: Comments an alert line describes one by one before it only counts.
_MAX_DESCRIBED: Final = 3


def normalise_login(login: str) -> str:
    """Fold a login so every spelling GitHub uses for one account is equal.

    Args:
        login: A login from an API response or from config.

    Returns:
        The login stripped and lowercased, without the ``[bot]`` suffix.
    """
    return login.strip().lower().removesuffix(_BOT_SUFFIX)


def comment_author(comment: dict[str, object]) -> str:
    """Return a comment's author login as GitHub spelled it.

    Args:
        comment: One comment-shaped row.

    Returns:
        The login, empty when the row carries none (a deleted account).
    """
    author = comment.get("author")
    return str(author.get("login") or "") if isinstance(author, dict) else ""


def _forge_marker(comment: dict[str, object]) -> str | None:
    """Find the forge marker a comment's body carries.

    Args:
        comment: One comment-shaped row.

    Returns:
        The first marker found, or ``None``.
    """
    body = str(comment.get("body", ""))
    return next((m for m in FORGE_COMMENT_MARKERS if m in body), None)


def _no_lookup(_login: str) -> bool | None:
    """Answer "unknown", for a policy with no repository to ask.

    Args:
        _login: Ignored.

    Returns:
        Always ``None``.
    """
    return None


@dataclass(frozen=True)
class CommentPolicy:
    """Decides which comments are nobody's review.

    Attributes:
        ignored_authors: Normalised logins whose comments are logged but
            never end a wait.
        is_writer: Whether a login can write to the repository; ``None``
            when that could not be read.
    """

    ignored_authors: frozenset[str] = frozenset()
    is_writer: Callable[[str], bool | None] = _no_lookup

    def can_write(self, comment: dict[str, object]) -> bool | None:
        """Return whether the author can write to the repository.

        Args:
            comment: One comment-shaped row.

        Returns:
            The permission's answer; ``None`` without a readable author or
            permission.
        """
        login = comment_author(comment)
        return self.is_writer(login) if login else None

    def is_forge(self, comment: dict[str, object]) -> bool:
        """Return whether *comment* is one forge posted itself.

        Needs a forge marker **and** an author who can write to the
        repository: on a marker alone any passer-by could paste the
        invisible string and silence their own comment.

        The permission decides, because ``authorAssociation`` describes a
        relationship, not access: a ``MEMBER`` may be read-only, and a
        writer may be reported as less. The association is the fallback
        for a caller whose token cannot read permissions; without it,
        every wrap-up would end that caller's wait. An approval is never
        forge's, whatever its text quotes.

        Args:
            comment: One comment-shaped row.

        Returns:
            ``True`` when the comment is forge's own.
        """
        if is_approval(comment) or _forge_marker(comment) is None:
            return False
        can_write = self.can_write(comment)
        if can_write is not None:
            return can_write
        return str(comment.get("authorAssociation", "")).upper() in _WRITE_ASSOCIATIONS

    def is_ignored(self, comment: dict[str, object]) -> bool:
        """Return whether the consumer asked not to be woken by this author.

        Args:
            comment: One comment-shaped row.

        Returns:
            ``True`` when the author is configured as ignored.
        """
        return normalise_login(comment_author(comment)) in self.ignored_authors


def _repo_runner(repo: str) -> Callable[..., str | None]:
    """Return a ``gh api`` runner bound to *repo* instead of the checkout.

    :class:`~forge.plan_staleness_gh.GhSource` writes ``{owner}/{repo}``
    and lets ``gh`` fill it from the working directory, which is the wrong
    repository when a wait was given ``--repo``.

    Args:
        repo: ``owner/repo`` slug.

    Returns:
        A runner with :func:`forge.git_utils.gh_api`'s contract.
    """

    def run(*args: str, **kwargs: int) -> str | None:
        """Substitute the slug, then call ``gh api``.

        Args:
            *args: Trailing ``gh api`` arguments.
            **kwargs: Forwarded to :func:`forge.git_utils.gh_api`.

        Returns:
            Trimmed stdout, or ``None`` on any failure.
        """
        return gh_api(*(a.replace("{owner}/{repo}", repo) for a in args), **kwargs)

    return run


def load_policy(root: Path, repo: str) -> CommentPolicy:
    """Build the policy for one wait from the checkout's config.

    Permission lookups are cached inside the returned policy, so a wait
    asks about each author at most once however many polls it makes.

    Args:
        root: Repo root holding ``pyproject.toml``.
        repo: ``owner/repo`` slug the wait is about.

    Returns:
        The policy.

    Raises:
        ConfigValueError: When ``watch_ignore_authors`` is not a list of
            strings.
    """
    section = read_tool_forge_section(root, "pr")
    names = str_list(section, "watch_ignore_authors", where="tool.forge.pr")
    return CommentPolicy(
        # An empty entry would match every comment without a readable author.
        ignored_authors=frozenset(filter(None, map(normalise_login, names))),
        is_writer=WriterCheck(GhSource(_repo_runner(repo))),
    )


def _who(comment: dict[str, object], note: str = "") -> str:
    """Name a comment's author and their association, for an alert line.

    Args:
        comment: One comment-shaped row.
        note: Trusted text to add after the association.

    Returns:
        ``login (ASSOCIATION)``, both flattened, the note inside the brackets.
    """
    author = flatten(comment_author(comment) or "unknown", limit=_FIELD_MAX)
    association = flatten(
        str(comment.get("authorAssociation") or "association unknown"),
        limit=_FIELD_MAX,
    )
    return f"{author} ({association}{note})"


def describe_comments(comments: Sequence[dict[str, object]]) -> str:
    """Name who wrote *comments*, for the line that ends a wait.

    A forge marker is mentioned only when present: on a waking comment it
    means the author's write access was denied or unreadable, which is
    otherwise indistinguishable from a reviewer's comment.

    Args:
        comments: The comments an alert is about.

    Returns:
        One printable line; GitHub-supplied fields are flattened.
    """
    parts = []
    for comment in comments[:_MAX_DESCRIBED]:
        marker = _forge_marker(comment)
        note = (
            f", carries {marker} but write access not confirmed"
            if marker is not None
            else ""
        )
        parts.append(_who(comment, note))
    if len(comments) > _MAX_DESCRIBED:
        parts.append(f"{len(comments) - _MAX_DESCRIBED} more")
    return ", ".join(parts)


def is_approval(comment: dict[str, object]) -> bool:
    """Return whether *comment* is a review that approves the PR.

    Args:
        comment: One comment-shaped row, or a raw review row.

    Returns:
        ``True`` for an approving review, with or without text.
    """
    return str(comment.get("state", "")).upper() == "APPROVED"


def describe_approval(
    approval: dict[str, object], *, can_write: bool | None, head: str
) -> str:
    """Say who approved which commit, and whether that settles anything.

    Anyone may approve a public PR and an approval outlives later pushes,
    so a bare "approved" would let a session announce a verdict no
    maintainer gave on the code as it stands.

    Args:
        approval: A comment-shaped row :func:`is_approval` accepts.
        can_write: Whether the reviewer can write to the repository;
            ``None`` when that could not be read.
        head: The PR's current head commit; empty when unknown.

    Returns:
        One printable fragment; GitHub-supplied fields are flattened.
    """
    commit = str(approval.get("commit") or "")
    current = bool(commit) and commit == head
    if not commit or not head:
        standing = "unknown whether current"
    elif current:
        standing = "current head"
    else:
        standing = f"OUTDATED, head is now {_short(head)}"
    access = {True: "confirmed", False: "DENIED", None: "unknown"}[can_write]
    if not can_write:
        counts = "do not report the PR as approved on this alone"
    elif current:
        counts = "tell the user the PR is approved; merging stays theirs"
    else:
        counts = "tell the user which commit was approved; merging stays theirs"
    text = (
        "; it carries text, read it via /forge-pr-comments"
        if str(approval.get("body") or "").strip()
        else ""
    )
    return (
        f"approving review at {_short(commit)} ({standing}) by "
        f"{_who(approval)}, write access {access}{text} — {counts}"
    )


def _short(commit: str) -> str:
    """Abbreviate a commit id for an alert line.

    Args:
        commit: Full commit id; may be empty.

    Returns:
        A printable prefix, or ``unknown``.
    """
    return flatten(commit[:_SHA_CHARS] or "unknown", limit=_FIELD_MAX)
