
from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .models import Hero, Quest


class EmbeddingBackend(ABC):
    @abstractmethod
    def rank(self, quest: Quest, heroes: list[Hero]) -> list[tuple[Hero, float]]:
        """Return heroes sorted by descending relevance score (0-1)."""


def _hero_doc(h: Hero) -> str:
    return f"{h.name}. Skills: {', '.join(h.skills)}. {h.bio} Location: {h.location}."


def _quest_doc(q: Quest) -> str:
    return (
        f"{q.title}. {q.description} "
        f"Required skills: {', '.join(q.required_skills)}. Location: {q.location}."
    )


class TfidfBackend(EmbeddingBackend):
    """Lightweight, dependency-free stand-in for a real embedding model."""

    def rank(self, quest: Quest, heroes: list[Hero]) -> list[tuple[Hero, float]]:
        if not heroes:
            return []
        corpus = [_quest_doc(quest)] + [_hero_doc(h) for h in heroes]
        vectorizer = TfidfVectorizer(stop_words="english")
        matrix = vectorizer.fit_transform(corpus)
        sims = cosine_similarity(matrix[0:1], matrix[1:]).flatten()

        # Small location-match bonus and skill-overlap bonus so ranking
        # reflects the kind of hand-tuned signals a real system would blend
        # with raw embedding similarity.
        scored = []
        for hero, sim in zip(heroes, sims):
            skill_overlap = len(
                set(s.lower() for s in hero.skills)
                & set(s.lower() for s in quest.required_skills)
            )
            location_bonus = 0.05 if hero.location.lower() == quest.location.lower() else 0.0
            skill_bonus = 0.03 * skill_overlap
            score = float(np.clip(sim + location_bonus + skill_bonus, 0, 1))
            scored.append((hero, round(score, 4)))

        return sorted(scored, key=lambda pair: pair[1], reverse=True)


# --- Example of a real backend you'd swap in for production ---
#
# class SentenceTransformerBackend(EmbeddingBackend):
#     def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
#         from sentence_transformers import SentenceTransformer
#         self.model = SentenceTransformer(model_name)
#
#     def rank(self, quest, heroes):
#         from sklearn.metrics.pairwise import cosine_similarity
#         q_emb = self.model.encode([_quest_doc(quest)])
#         h_emb = self.model.encode([_hero_doc(h) for h in heroes])
#         sims = cosine_similarity(q_emb, h_emb).flatten()
#         return sorted(zip(heroes, sims), key=lambda p: p[1], reverse=True)
