from fastapi.testclient import TestClient

from tools_svc import main


def test_llm_disabled_without_key(monkeypatch: object) -> None:
    with TestClient(main.app) as client:
        main.state.llm = None
        r = client.post("/llm", json={"system": "s", "messages": [{"role": "user", "content": "hi"}]})
        assert r.status_code == 503
        assert client.get("/health").status_code == 200


def test_fetch_rejects_unlisted_host() -> None:
    with TestClient(main.app) as client:
        r = client.post("/fetch", json={"url": "https://example.com/"})
        assert r.status_code == 403
