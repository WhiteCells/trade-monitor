"""SSE overview stream: the server pushes, the browser stops polling."""

import json
from types import SimpleNamespace

import pytest

from trade.infrastructure.config import AppConfig
from trade.interfaces.api.routers import stream


class FakeService:
    def overview(self) -> dict:
        return {"generated_at": "2026-12-11T00:00:00Z", "instruments": [], "summary": {"total": 0}}


class FakeRequest:
    def __init__(self, *, disconnect_after: int | None = None):
        self.app = SimpleNamespace(state=SimpleNamespace(
            config=AppConfig.from_mapping({"data": {"interval_seconds": 1}}),
            market=FakeService(),
            collector=None,
        ))
        self.calls = 0
        self.disconnect_after = disconnect_after

    async def is_disconnected(self) -> bool:
        self.calls += 1
        return self.disconnect_after is not None and self.calls > self.disconnect_after


@pytest.mark.asyncio
async def test_emits_the_overview_as_sse_frames(monkeypatch):
    monkeypatch.setattr(stream, "_interval", lambda request: 0.0)
    frames = [frame async for frame in stream.overview_events(FakeRequest(), max_events=2)]
    assert frames[0].startswith("retry:")
    assert frames[1].startswith("id: 0\ndata: ")
    payload = json.loads(frames[1].split("data: ", 1)[1])
    assert payload["summary"] == {"total": 0}
    assert "collector" in payload


@pytest.mark.asyncio
async def test_stops_when_the_client_disconnects(monkeypatch):
    monkeypatch.setattr(stream, "_interval", lambda request: 0.0)
    frames = [frame async for frame in stream.overview_events(FakeRequest(disconnect_after=0))]
    assert frames == ["retry: 3000\n\n"]


def test_interval_follows_the_collection_setting():
    request = FakeRequest()
    assert stream._interval(request) == 1.0
    request.app.state.config = AppConfig.from_mapping({"data": {"interval_seconds": 300}})
    assert stream._interval(request) == 5.0
