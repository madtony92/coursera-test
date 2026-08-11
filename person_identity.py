"""
Person identity key from email + name.

Builds a stable `person_id` that groups rows belonging to the same client even when:
- the person has several emails
- the name sometimes includes a middle name and sometimes does not
- the email local-part echoes the person's name (common for personal addresses)

Approach
--------
1. Normalize name and email into comparable tokens.
2. Link two rows when they share an email, or when their names are compatible
   (one token set is a subset of the other / high overlap) *and* the emails
   reinforce the name (local-part tokens overlap the name tokens).
3. Collapse links with Union-Find into person clusters.
4. Emit a readable, stable key per cluster (canonical name stem + hash).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Sequence

# Tokens that rarely help identity (email/name noise).
_STOP_TOKENS = frozenset(
    {
        "mail",
        "email",
        "info",
        "contact",
        "admin",
        "office",
        "noreply",
        "no",
        "reply",
        "mr",
        "mrs",
        "ms",
        "dr",
        "jr",
        "sr",
        "ii",
        "iii",
        "iv",
    }
)

_SPLIT_RE = re.compile(r"[^a-z0-9]+")
_DIGIT_RE = re.compile(r"\d+")


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def tokenize(text: str | None, *, drop_digits: bool = False) -> frozenset[str]:
    """Lowercase, de-accent, split on non-alphanumerics, drop noise tokens."""
    if text is None:
        return frozenset()
    cleaned = _strip_accents(str(text)).lower().strip()
    if drop_digits:
        cleaned = _DIGIT_RE.sub(" ", cleaned)
    parts = [p for p in _SPLIT_RE.split(cleaned) if p and p not in _STOP_TOKENS]
    # Keep short initials (e.g. "j") only if length >= 1; filter empty already done.
    return frozenset(parts)


def name_tokens(name: str | None) -> frozenset[str]:
    """Name tokens without digits (years/IDs in name fields are noise)."""
    return tokenize(name, drop_digits=True)


def email_parts(email: str | None) -> tuple[frozenset[str], str]:
    """
    Return (local-part tokens, domain).

    Local-part is split on separators and digits so `john.m.smith99` → {john, m, smith}.
    """
    if email is None:
        return frozenset(), ""
    raw = str(email).strip().lower()
    if "@" not in raw:
        return tokenize(raw, drop_digits=True), ""
    local, _, domain = raw.partition("@")
    return tokenize(local, drop_digits=True), domain


def names_compatible(a: frozenset[str], b: frozenset[str], *, min_shared: int = 2) -> bool:
    """
    True when names likely refer to the same person.

    Handles "Ana Lopez" vs "Ana Maria Lopez" via subset / high overlap.
    Requires at least `min_shared` tokens unless both sides are tiny and equal.
    """
    if not a or not b:
        return False
    if a == b:
        return True
    shared = a & b
    if len(shared) >= min_shared and (a <= b or b <= a):
        return True
    # High Jaccard with enough shared tokens (typos / reordered parts).
    union = a | b
    jaccard = len(shared) / len(union)
    return len(shared) >= min_shared and jaccard >= 0.6


def email_supports_name(local_tokens: frozenset[str], name: frozenset[str]) -> bool:
    """Email local-part shares meaningful tokens with the name."""
    if not local_tokens or not name:
        return False
    # Prefer multi-char tokens; single-letter overlap alone is weak.
    strong_local = {t for t in local_tokens if len(t) >= 2}
    strong_name = {t for t in name if len(t) >= 2}
    shared = strong_local & strong_name
    if len(shared) >= 2:
        return True
    if len(shared) == 1 and (strong_local <= strong_name or len(strong_local) == 1):
        return True
    return False


class UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            self.parent[ra] = rb
        elif self.rank[ra] > self.rank[rb]:
            self.parent[rb] = ra
        else:
            self.parent[rb] = ra
            self.rank[ra] += 1


@dataclass(frozen=True)
class Record:
    index: int
    email: str
    name: str
    name_toks: frozenset[str]
    email_toks: frozenset[str]
    domain: str


def _canonical_name_stem(names: Iterable[frozenset[str]]) -> str:
    """Longest name token set → sorted tokens joined (stable readable stem)."""
    best: frozenset[str] = frozenset()
    for toks in names:
        if len(toks) > len(best) or (len(toks) == len(best) and sorted(toks) < sorted(best)):
            best = toks
    if not best:
        return "unknown"
    return "_".join(sorted(best))


def _person_key(stem: str, member_emails: Sequence[str]) -> str:
    """
    Readable + collision-resistant key.

    Stem comes from the richest name in the cluster; hash digests all emails
    so the key stays stable if row order changes.
    """
    digest_src = "|".join(sorted({e.strip().lower() for e in member_emails if e}))
    digest = hashlib.sha1(digest_src.encode("utf-8")).hexdigest()[:10]
    return f"{stem}__{digest}"


def assign_person_ids(
    emails: Sequence[str | None],
    names: Sequence[str | None],
    *,
    min_shared_name_tokens: int = 2,
) -> list[str]:
    """
    Assign a person_id to each row.

    Parameters
    ----------
    emails, names:
        Parallel sequences (same length).
    min_shared_name_tokens:
        Minimum shared name tokens for subset/overlap matches (default 2:
        typically first + last). Set to 1 only for very sparse name data.

    Returns
    -------
    list[str]
        person_id per input row (same length as inputs).
    """
    if len(emails) != len(names):
        raise ValueError("emails and names must have the same length")

    records: list[Record] = []
    for i, (email, name) in enumerate(zip(emails, names)):
        n_toks = name_tokens(name)
        e_toks, domain = email_parts(email)
        records.append(
            Record(
                index=i,
                email="" if email is None else str(email).strip(),
                name="" if name is None else str(name).strip(),
                name_toks=n_toks,
                email_toks=e_toks,
                domain=domain,
            )
        )

    n = len(records)
    uf = UnionFind(n)

    # 1) Same email ⇒ same person (strongest signal).
    by_email: dict[str, list[int]] = defaultdict(list)
    for r in records:
        key = r.email.lower()
        if key:
            by_email[key].append(r.index)
    for idxs in by_email.values():
        for j in idxs[1:]:
            uf.union(idxs[0], j)

    # 2) Name-compatible rows reinforced by email↔name token overlap.
    #    Block on first+last-ish tokens to keep O(n) practical for large files:
    #    use every pair of strong name tokens as a blocking key.
    blocks: dict[tuple[str, str], list[int]] = defaultdict(list)
    for r in records:
        strong = sorted(t for t in r.name_toks if len(t) >= 2)
        if len(strong) >= 2:
            # Block on every unordered pair among the first few strong tokens.
            for i in range(len(strong)):
                for j in range(i + 1, min(len(strong), i + 3)):
                    blocks[(strong[i], strong[j])].append(r.index)
        elif len(strong) == 1 and r.email_toks:
            # Weak names: block on single name token + any email token.
            for et in sorted(t for t in r.email_toks if len(t) >= 2)[:3]:
                blocks[(strong[0], et)].append(r.index)

    compared: set[tuple[int, int]] = set()
    for idxs in blocks.values():
        # Cap block size to avoid pathological O(k^2).
        if len(idxs) > 250:
            idxs = idxs[:250]
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                i, j = idxs[a], idxs[b]
                pair = (i, j) if i < j else (j, i)
                if pair in compared:
                    continue
                compared.add(pair)
                ri, rj = records[i], records[j]
                if not names_compatible(
                    ri.name_toks, rj.name_toks, min_shared=min_shared_name_tokens
                ):
                    continue
                # Require email evidence so unrelated people with the same name
                # (or partial name) are not merged.
                email_ok = (
                    email_supports_name(ri.email_toks, ri.name_toks)
                    and email_supports_name(rj.email_toks, rj.name_toks)
                    and (
                        bool(ri.email_toks & rj.email_toks)
                        or email_supports_name(ri.email_toks, rj.name_toks)
                        or email_supports_name(rj.email_toks, ri.name_toks)
                    )
                )
                if email_ok:
                    uf.union(i, j)

    # Build cluster → member emails / names, then stable keys.
    clusters: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        clusters[uf.find(i)].append(i)

    root_to_key: dict[int, str] = {}
    for root, members in clusters.items():
        stem = _canonical_name_stem(records[m].name_toks for m in members)
        member_emails = [records[m].email for m in members]
        root_to_key[root] = _person_key(stem, member_emails)

    return [root_to_key[uf.find(i)] for i in range(n)]


def add_person_id_column(
    rows: Sequence[dict],
    *,
    email_col: str = "email",
    name_col: str = "name",
    out_col: str = "person_id",
) -> list[dict]:
    """Copy rows and attach `person_id` (dict-of-columns friendly)."""
    emails = [r.get(email_col) for r in rows]
    names = [r.get(name_col) for r in rows]
    ids = assign_person_ids(emails, names)
    out: list[dict] = []
    for row, pid in zip(rows, ids):
        new_row = dict(row)
        new_row[out_col] = pid
        out.append(new_row)
    return out


def enrich_dataframe(df, *, email_col: str = "email", name_col: str = "name", out_col: str = "person_id"):
    """
    Pandas helper: returns a copy of `df` with `out_col` added.

    Import pandas yourself; this keeps the core module dependency-free.
    """
    out = df.copy()
    out[out_col] = assign_person_ids(out[email_col].tolist(), out[name_col].tolist())
    return out
