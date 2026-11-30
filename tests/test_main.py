from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "application": "FinTrack"}

def test_home():
    response = client.get("/")
    assert response.status_code == 200
    assert "Welcome back" in response.text
    assert "transaction-form" in response.text
    assert "/static/script.js" in response.text


def test_browser_security_headers():
    response = client.get('/')
    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert response.headers['X-Frame-Options'] == 'DENY'
    assert response.headers['Referrer-Policy'] == 'no-referrer'


def test_api_responses_are_not_cached():
    for path in ('/api/health', '/api/summary'):
        response = client.get(path)
        assert response.headers['Cache-Control'] == 'no-store'
