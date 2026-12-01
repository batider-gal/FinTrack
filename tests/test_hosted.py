import os
import subprocess
import sys
from fastapi.testclient import TestClient
from backend import main


def test_hosted_auth_throttle(monkeypatch):
    monkeypatch.setattr(main, 'HOSTED', True)
    main.auth_attempts.clear()
    try:
        with TestClient(main.app) as client:
            for _ in range(20):
                assert client.post('/api/auth/login', json={}).status_code == 422
            response = client.post('/api/auth/login', json={})
            assert response.status_code == 429
            assert response.headers['Cache-Control'] == 'no-store'
            assert client.get('/api/health').status_code == 200
    finally:
        main.auth_attempts.clear()


def test_hosted_requires_secret():
    env = dict(os.environ, FINTRACK_HOSTED='1')
    env.pop('FINTRACK_SECRET_KEY', None)
    result = subprocess.run([sys.executable, '-c', 'import backend.auth'], env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert 'FINTRACK_SECRET_KEY is required' in result.stderr
