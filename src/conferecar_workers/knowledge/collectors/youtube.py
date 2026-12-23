from __future__ import annotations

from dataclasses import dataclass
import re
import httpx
from youtube_transcript_api import YouTubeTranscriptApi


@dataclass(frozen=True)
class CollectedSource:
    """Cleaned text source ready for LLM structured extraction."""

    source_type: str
    external_id: str
    source_url: str
    clean_text: str


def clean_noise_text(raw: str) -> str:
    """Strip URLs, excessive whitespace, timestamps, and boilerplate CTAs."""
    text = re.sub(r"https?://\S+", " ", raw)
    text = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", text)
    text = re.sub(r"(?i)(se inscreva|deixe o like|ative o sininho|link na descri[çc][ãa]o)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class YouTubeCollector:
    """Collects Portuguese video transcripts and top comments via official APIs."""

    def __init__(self, api_key: str | None = None, timeout_seconds: float = 15.0) -> None:
        self._api_key = api_key
        self._timeout = timeout_seconds

    def fetch_transcript(self, video_id: str) -> CollectedSource:
        if hasattr(YouTubeTranscriptApi, "get_transcript"):
            snippets = YouTubeTranscriptApi.get_transcript(video_id, languages=["pt", "pt-BR", "en"])
            joined = " ".join(item["text"] for item in snippets)
        else:
            fetched = YouTubeTranscriptApi().fetch(video_id, languages=["pt", "pt-BR", "en"])
            joined = " ".join(snippet.text for snippet in fetched)

        return CollectedSource(
            source_type="YOUTUBE_TRANSCRIPT",
            external_id=video_id,
            source_url=f"https://www.youtube.com/watch?v={video_id}",
            clean_text=clean_noise_text(joined),
        )

    def fetch_video_metadata(self, video_id: str) -> CollectedSource | None:
        if not self._api_key:
            return None
        params = {
            "part": "snippet",
            "id": video_id,
            "key": self._api_key,
        }
        with httpx.Client(timeout=self._timeout) as client:
            response = client.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params=params,
            )
            response.raise_for_status()
            data = response.json()

        items = data.get("items", [])
        if not items:
            return None
        snippet = items[0].get("snippet", {})
        raw = f"{snippet.get('title', '')}. {snippet.get('description', '')}"
        cleaned = clean_noise_text(raw)
        if not cleaned:
            return None
        return CollectedSource(
            source_type="YOUTUBE_METADATA",
            external_id=f"{video_id}:metadata",
            source_url=f"https://www.youtube.com/watch?v={video_id}",
            clean_text=cleaned,
        )

    def fetch_top_comments(self, video_id: str, max_results: int = 40) -> CollectedSource | None:
        if not self._api_key:
            return None
        params = {
            "part": "snippet",
            "videoId": video_id,
            "order": "relevance",
            "maxResults": min(max_results, 100),
            "textFormat": "plainText",
            "key": self._api_key,
        }
        with httpx.Client(timeout=self._timeout) as client:
            response = client.get(
                "https://www.googleapis.com/youtube/v3/commentThreads",
                params=params,
            )
            response.raise_for_status()
            data = response.json()

        comments = [
            item["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
            for item in data.get("items", [])
        ]
        cleaned = clean_noise_text(" ".join(comments))
        if not cleaned:
            return None
        return CollectedSource(
            source_type="YOUTUBE_COMMENTS",
            external_id=f"{video_id}:comments",
            source_url=f"https://www.youtube.com/watch?v={video_id}",
            clean_text=cleaned,
        )
