from __future__ import annotations

import httpx

from conferecar_workers.knowledge.collectors.youtube import CollectedSource, clean_noise_text


class RedditCollector:
    """Collects automotive discussions from Reddit (e.g. r/carros) via public JSON search."""

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self._timeout = timeout_seconds

    def search_subreddit(
        self,
        query: str,
        subreddit: str = "carros",
        limit: int = 10,
    ) -> list[CollectedSource]:
        headers = {"User-Agent": "ConfereCarBot/0.1 (research pipeline)"}
        params = {"q": query, "restrict_sr": "on", "sort": "relevance", "limit": limit}
        with httpx.Client(timeout=self._timeout, headers=headers) as client:
            response = client.get(f"https://www.reddit.com/r/{subreddit}/search.json", params=params)
            response.raise_for_status()
            data = response.json()

        sources: list[CollectedSource] = []
        for child in data.get("data", {}).get("children", []):
            post = child.get("data", {})
            body = f"{post.get('title', '')}. {post.get('selftext', '')}"
            cleaned = clean_noise_text(body)
            if len(cleaned) < 40:
                continue
            permalink = post.get("permalink", "")
            sources.append(
                CollectedSource(
                    source_type="REDDIT_THREAD",
                    external_id=str(post.get("id", "")),
                    source_url=f"https://www.reddit.com{permalink}",
                    clean_text=cleaned,
                )
            )
        return sources
