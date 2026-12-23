from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
from typer.testing import CliRunner

from conferecar_workers.knowledge import cli
from conferecar_workers.knowledge.collectors.youtube import CollectedSource, YouTubeCollector


def _mock_httpx_client(monkeypatch, payload: dict) -> dict:
    captured: dict = {}

    class DummyResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return payload

    class DummyClient:
        def __init__(self, timeout: float = 15.0) -> None:
            captured["timeout"] = timeout

        def __enter__(self) -> DummyClient:
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def get(self, url: str, params: dict | None = None) -> DummyResponse:
            captured["url"] = url
            captured["params"] = params
            return DummyResponse()

    monkeypatch.setattr(httpx, "Client", DummyClient)
    return captured


def test_fetch_video_metadata_returns_none_without_api_key() -> None:
    collector = YouTubeCollector(api_key=None)
    assert collector.fetch_video_metadata("GYS0H_B5iyc") is None


def test_fetch_video_metadata_parses_and_cleans_snippet(monkeypatch) -> None:
    payload = {
        "items": [
            {
                "snippet": {
                    "title": "Avaliação Honda Fit 1.4 2012",
                    "description": "Confira pontos positivos e bobinas! https://example.com se inscreva e deixe o like 01:23",
                }
            }
        ]
    }
    captured = _mock_httpx_client(monkeypatch, payload)

    collector = YouTubeCollector(api_key="test-key")
    result = collector.fetch_video_metadata("GYS0H_B5iyc")

    assert result is not None
    assert result.source_type == "YOUTUBE_METADATA"
    assert result.external_id == "GYS0H_B5iyc:metadata"
    assert result.source_url == "https://www.youtube.com/watch?v=GYS0H_B5iyc"
    assert "Avaliação Honda Fit 1.4 2012." in result.clean_text
    assert "bobinas!" in result.clean_text
    assert "https://example.com" not in result.clean_text
    assert "se inscreva" not in result.clean_text.lower()
    assert "01:23" not in result.clean_text
    assert captured["url"] == "https://www.googleapis.com/youtube/v3/videos"
    assert captured["params"]["part"] == "snippet"
    assert captured["params"]["id"] == "GYS0H_B5iyc"
    assert captured["params"]["key"] == "test-key"


def test_fetch_top_comments_parses_comment_threads(monkeypatch) -> None:
    payload = {
        "items": [
            {
                "snippet": {
                    "topLevelComment": {
                        "snippet": {
                            "textDisplay": "Tenho um 2012 e a suspensão traseira faz barulho. https://spam.test"
                        }
                    }
                }
            },
            {
                "snippet": {
                    "topLevelComment": {
                        "snippet": {
                            "textDisplay": "Econômico demais na cidade, mas atenção às bobinas."
                        }
                    }
                }
            },
        ]
    }
    captured = _mock_httpx_client(monkeypatch, payload)

    collector = YouTubeCollector(api_key="test-key")
    result = collector.fetch_top_comments("GYS0H_B5iyc")

    assert result is not None
    assert result.source_type == "YOUTUBE_COMMENTS"
    assert result.external_id == "GYS0H_B5iyc:comments"
    assert result.source_url == "https://www.youtube.com/watch?v=GYS0H_B5iyc"
    assert "suspensão traseira" in result.clean_text
    assert "bobinas" in result.clean_text
    assert "https://spam.test" not in result.clean_text
    assert captured["url"] == "https://www.googleapis.com/youtube/v3/commentThreads"
    assert captured["params"]["maxResults"] == 40
    assert captured["params"]["order"] == "relevance"


def test_run_pipeline_skips_transcript_error_and_collects_api_sources(monkeypatch) -> None:
    meta_source = CollectedSource(
        source_type="YOUTUBE_METADATA",
        external_id="GYS0H_B5iyc:metadata",
        source_url="https://www.youtube.com/watch?v=GYS0H_B5iyc",
        clean_text="Review Honda Fit",
    )
    comments_source = CollectedSource(
        source_type="YOUTUBE_COMMENTS",
        external_id="GYS0H_B5iyc:comments",
        source_url="https://www.youtube.com/watch?v=GYS0H_B5iyc",
        clean_text="Comentário real de dono",
    )

    monkeypatch.setattr(
        cli,
        "get_settings",
        lambda: SimpleNamespace(youtube_api_key="test-key"),
    )
    monkeypatch.setattr(
        YouTubeCollector,
        "fetch_transcript",
        lambda self, vid: (_ for _ in ()).throw(RuntimeError("IpBlocked")),
    )
    monkeypatch.setattr(
        YouTubeCollector,
        "fetch_video_metadata",
        lambda self, vid: meta_source,
    )
    monkeypatch.setattr(
        YouTubeCollector,
        "fetch_top_comments",
        lambda self, vid: comments_source,
    )

    fake_service = MagicMock()
    fake_service.run_pipeline.return_value = SimpleNamespace(
        id="draft-123",
        status="PENDING_REVIEW",
        source_urls=["https://www.youtube.com/watch?v=GYS0H_B5iyc"],
    )
    fake_session = MagicMock()
    monkeypatch.setattr(cli, "_build_service", lambda: (fake_service, fake_session))

    runner = CliRunner()
    result = runner.invoke(
        cli.app,
        [
            "run-pipeline",
            "honda",
            "fit-1-4-ivtec-2012",
            "Honda Fit LX 1.4",
            "--video-id",
            "GYS0H_B5iyc",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Queued draft draft-123 (PENDING_REVIEW) with 1 sources." in result.output
    fake_service.run_pipeline.assert_called_once_with(
        "honda",
        "fit-1-4-ivtec-2012",
        "Honda Fit LX 1.4",
        [meta_source, comments_source],
    )
    fake_session.close.assert_called_once()
