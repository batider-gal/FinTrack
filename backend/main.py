from contextlib import asynccontextmanager
from pathlib import Path
from collections import deque
from time import monotonic
import os
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect
from .database import engine, init_db
from .api import router
from .auth import router as auth_router

@asynccontextmanager
async def lifespan(app):
    init_db()
    yield

app = FastAPI(title='FinTrack', version='1.0.0', lifespan=lifespan)
# A bounded, process-wide throttle for the single-worker public demo.
# This is not a replacement for distributed or per-account abuse protection.
auth_attempts = deque()
HOSTED = os.environ.get('FINTRACK_HOSTED') == '1'


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Prevent caching of API data and basic browser embedding attacks."""
    if HOSTED and request.method == 'POST' and request.url.path.rstrip('/') in ('/api/auth/login', '/api/auth/register'):
        now = monotonic()
        while auth_attempts and auth_attempts[0] <= now - 60:
            auth_attempts.popleft()
        if len(auth_attempts) >= 20:
            response = JSONResponse({'detail': 'Too many authentication requests. Try again later.'}, status_code=429, headers={'Retry-After': '60'})
        else:
            auth_attempts.append(now)
            response = await call_next(request)
    else:
        response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(router)
app.include_router(auth_router)
frontend = Path(__file__).resolve().parent.parent / 'frontend'
app.mount('/static', StaticFiles(directory=frontend), name='static')

@app.get('/', include_in_schema=False)
def home():
    return FileResponse(frontend / 'index.html')

@app.get('/api/health')
def health():
    return {'status': 'ok', 'application': 'FinTrack'}

@app.get('/api/database/health')
def database_health():
    tables = sorted(inspect(engine).get_table_names())
    expected = {'users', 'categories', 'transactions', 'budgets', 'auth_sessions'}
    return {'status': 'ok' if expected.issubset(tables) else 'incomplete', 'tables': tables}
