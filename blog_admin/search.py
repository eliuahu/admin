from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Set

from .utils import strip_tags_keep_text


EN_KEYS = "qwertyuiop[]asdfghjkl;'zxcvbnm,."
RU_KEYS = "йцукенгшщзхъфывапролджэячсмитьбю"
EN_TO_RU = str.maketrans(EN_KEYS, RU_KEYS)
RU_TO_EN = str.maketrans(RU_KEYS, EN_KEYS)


@dataclass
class SearchConfig:
    title_weight: int = 8
    tag_weight: int = 7
    slug_weight: int = 5
    content_weight: int = 4
    combined_weight: int = 1


@dataclass
class SearchDocument:
    slug: str
    title_tokens: Set[str]
    tag_tokens: Set[str]
    content_tokens: Set[str]
    slug_tokens: Set[str]
    combined_text: str
    tags: Set[str]
    updated_at: str
    created_at: str


@dataclass
class SearchHit:
    slug: str
    score: int
    updated_at: str
    created_at: str


class TextNormalizer:
    def tokenize(self, text: str) -> List[str]:
        cleaned = "".join(ch if ch.isalnum() else " " for ch in text.lower())
        return [t for t in cleaned.split() if t]

    def swap_layout(self, token: str) -> str:
        swapped = token.translate(EN_TO_RU)
        if swapped != token:
            return swapped
        return token.translate(RU_TO_EN)

    def expand_tokens(self, tokens: Sequence[str]) -> List[str]:
        expanded: List[str] = []
        for token in tokens:
            expanded.append(token)
            swapped = self.swap_layout(token)
            if swapped and swapped != token:
                expanded.append(swapped)
        return list(dict.fromkeys(expanded))


class SearchEngine:
    def __init__(self, config: SearchConfig | None = None, normalizer: TextNormalizer | None = None) -> None:
        self.config = config or SearchConfig()
        self.normalizer = normalizer or TextNormalizer()
        self._index: Dict[str, SearchDocument] = {}

    @property
    def has_documents(self) -> bool:
        return bool(self._index)

    def rebuild(self, posts: Iterable[object]) -> None:
        self._index = {post.slug: self._build_document(post) for post in posts}

    def upsert(self, post: object) -> None:
        self._index[post.slug] = self._build_document(post)

    def remove(self, slug: str) -> None:
        self._index.pop(slug, None)

    def search(self, query: str = "", *, tags: Sequence[str] | None = None, slugs: Sequence[str] | None = None) -> List[SearchHit]:
        tokens = self.normalizer.expand_tokens(self.normalizer.tokenize(query.replace(",", " ")))
        tags_set = {t.strip().lower() for t in tags or [] if t and str(t).strip()}
        slugs_set = {s.strip() for s in slugs or [] if s and str(s).strip()}

        hits: List[SearchHit] = []
        for doc in self._index.values():
            if slugs_set and doc.slug not in slugs_set:
                continue
            if tags_set and not (doc.tags & tags_set):
                continue

            score = 0
            if tokens:
                for token in tokens:
                    if token in doc.title_tokens:
                        score += self.config.title_weight
                    if token in doc.tag_tokens:
                        score += self.config.tag_weight
                    if token in doc.slug_tokens:
                        score += self.config.slug_weight
                    if token in doc.content_tokens:
                        score += self.config.content_weight
                    if token in doc.combined_text:
                        score += self.config.combined_weight

            hits.append(SearchHit(doc.slug, score, doc.updated_at, doc.created_at))

        hits.sort(key=lambda item: (item.score, item.updated_at, item.created_at), reverse=True)
        return hits

    def _build_document(self, post: object) -> SearchDocument:
        tags = list(getattr(post, "tags", None) or getattr(post, "taxonomy_slugs", []) or [])
        title_tokens = set(self.normalizer.tokenize(post.title))
        tag_tokens: Set[str] = set()
        for tag in tags:
            tag_tokens.update(self.normalizer.tokenize(str(tag)))
        description = getattr(post, "description", "") or getattr(post, "excerpt", "")
        content_text = strip_tags_keep_text(post.content_html)
        content_tokens = set(self.normalizer.tokenize(" ".join([description, content_text])))
        slug_tokens = set(self.normalizer.tokenize(post.slug))

        combined_text = " ".join([post.title, post.slug, description, content_text, " ".join(tags)]).lower()

        return SearchDocument(
            slug=post.slug,
            title_tokens=set(self.normalizer.expand_tokens(title_tokens)),
            tag_tokens=set(self.normalizer.expand_tokens(tag_tokens)),
            content_tokens=set(self.normalizer.expand_tokens(content_tokens)),
            slug_tokens=set(self.normalizer.expand_tokens(slug_tokens)),
            combined_text=combined_text,
            tags={str(t).lower() for t in tags},
            updated_at=post.updated_at,
            created_at=post.created_at,
        )


__all__ = [
    "SearchConfig",
    "SearchDocument",
    "SearchEngine",
    "SearchHit",
    "TextNormalizer",
]
