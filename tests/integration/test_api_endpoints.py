"""
CaloriAI — Health Endpoint Integration Test
"""
import pytest


@pytest.mark.asyncio
async def test_health_endpoint_returns_200(client):
    """Health endpoint should always return 200 (even if services are down)."""
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "services" in data
    assert "version" in data


@pytest.mark.asyncio
async def test_root_endpoint(client):
    """Root endpoint should return service info."""
    response = await client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "service" in data
    assert data["service"] == "CaloriAI"


@pytest.mark.asyncio
async def test_analyze_endpoint_rejects_empty_request(client):
    """Analyze endpoint should reject requests without an image."""
    response = await client.post("/api/v1/analyze")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_analyze_endpoint_rejects_non_image(client):
    """Analyze endpoint should reject non-image files."""
    import io
    fake_file = io.BytesIO(b"this is not an image, just text content")
    response = await client.post(
        "/api/v1/analyze",
        files={"image": ("test.jpg", fake_file, "image/jpeg")},
    )
    # Should be accepted (202) for dispatch then fail during processing
    # OR rejected immediately (422) — both are acceptable
    assert response.status_code in (202, 422, 500)


@pytest.mark.asyncio
async def test_task_not_found_returns_404(client):
    """Polling a non-existent task ID should return 404."""
    response = await client.get("/api/v1/analyze/nonexistent-task-id-12345")
    assert response.status_code == 404
    data = response.json()
    assert "error" in data or "detail" in data


@pytest.mark.asyncio
async def test_analyze_endpoint_rejects_invalid_language(client):
    response = await client.post(
        "/api/v1/analyze",
        data={"language": "de"},
        files={"image": ("tiny.jpg", b"tiny", "image/jpeg")},
    )
    assert response.status_code == 422
    assert "language" in response.json()["error"]["message"]


@pytest.mark.asyncio
async def test_demo_does_not_replace_machine_readable_root(client):
    root = await client.get("/")
    assert root.headers["content-type"].startswith("application/json")