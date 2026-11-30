from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect
from .database import engine, init_db
from .api import router
from .auth import router as auth_router

@asynccontextmanager
async def lifespan(app):
    init_db()
    yield

app = FastAPI(title='FinTrack', version='0.5.0', lifespan=lifespan)
@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Prevent caching of API data and basic browser embedding attacks."""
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
