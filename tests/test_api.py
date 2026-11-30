from datetime import date
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from backend.api import get_db
from backend.auth import hasher
from backend.database import Base, make_engine
from backend.main import app
from backend.models import User, Category, Transaction

@pytest.fixture
def api(tmp_path):
    engine = make_engine(f'sqlite:///{(tmp_path / "api.db").as_posix()}')
    Base.metadata.create_all(engine)
    def override():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        yield TestClient(app), engine
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

@pytest.fixture
def populated(api):
    client, engine = api
    with Session(engine) as db:
        for email, amount in [('first@example.com', 10000), ('other@example.com', 99999)]:
            user = User(email=email, password_hash=hasher.hash('test-password-123'))
            db.add(user)
            db.flush()
            for kind, name, cents in [('income', 'Salary', amount), ('expense', 'Food', 2500)]:
                category = Category(user_id=user.id, kind=kind, name=name)
                db.add(category)
                db.flush()
                db.add(Transaction(user_id=user.id, category_id=category.id, kind=kind, amount_cents=cents, transaction_date=date(2026, 11, 26)))
        db.commit()
    login = client.post('/api/auth/login', json={'email':'first@example.com','password':'test-password-123'})
    client.headers['Authorization'] = 'Bearer ' + login.json()['access_token']
    return client

def test_empty(api):
    client, _ = api
    assert client.post('/api/auth/register', json={'email':'empty@example.com','password':'test-password-123'}).status_code == 201
    token = client.post('/api/auth/login', json={'email':'empty@example.com','password':'test-password-123'}).json()['access_token']
    client.headers['Authorization'] = 'Bearer ' + token
    assert len(client.get('/api/categories').json()) == 6
    assert client.get('/api/transactions').json() == []
    assert client.get('/api/summary').json() == dict(income_cents=0, expense_cents=0, balance_cents=0, transaction_count=0)

def test_categories(populated):
    assert len(populated.get('/api/categories').json()) == 2
    assert [c['name'] for c in populated.get('/api/categories?kind=expense').json()] == ['Food']

def test_transactions(populated):
    rows = populated.get('/api/transactions').json()
    assert len(rows) == 2
    assert {r['amount_cents'] for r in rows} == {10000, 2500}
    assert populated.get('/api/transactions?kind=income').json()[0]['amount_cents'] == 10000
    assert len(populated.get('/api/transactions?limit=1&offset=1').json()) == 1

def test_summary(populated):
    assert populated.get('/api/summary').json() == dict(income_cents=10000, expense_cents=2500, balance_cents=7500, transaction_count=2)

@pytest.mark.parametrize('query', ['kind=invalid', 'limit=0', 'limit=101', 'offset=-1'])
def test_validation(populated, query):
    assert populated.get('/api/transactions?' + query).status_code == 422


def expense_payload(client):
    category = client.get('/api/categories?kind=expense').json()[0]
    return dict(category_id=category['id'], kind='expense', amount_cents=1500,
                transaction_date='2026-11-26', description='Coffee')


def test_crud_lifecycle(populated):
    client = populated
    response = client.post('/api/transactions', json=expense_payload(client))
    assert response.status_code == 201
    row = response.json()
    url = f"/api/transactions/{row['id']}"
    assert client.get(url).json() == row
    assert client.get('/api/summary').json()['expense_cents'] == 4000
    response = client.patch(url, json={'amount_cents': 2000})
    assert response.status_code == 200
    assert response.json()['description'] == 'Coffee'
    assert client.get('/api/summary').json()['expense_cents'] == 4500
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert client.get('/api/summary').json()['expense_cents'] == 2500

@pytest.mark.parametrize('changes', [{'amount_cents': 0}, {'amount_cents': -5}, {'amount_cents': 1.5}, {'kind': 'income'}, {'category_id': 999}, {'description': 'x'*256}, {'transaction_date': 'bad'}, {'user_id': 2}])
def test_invalid_create(populated, changes):
    payload = expense_payload(populated)
    payload.update(changes)
    assert populated.post('/api/transactions', json=payload).status_code == 422

@pytest.mark.parametrize('changes', [{}, {'amount_cents': None}, {'kind': 'income'}, {'amount_cents': -1}])
def test_invalid_patch(populated, changes):
    row = populated.get('/api/transactions?kind=expense').json()[0]
    assert populated.patch(f"/api/transactions/{row['id']}", json=changes).status_code == 422


def test_other_account_isolation(populated):
    # The fixture inserts two demo transactions, then two other-account transactions.
    for method in ['GET', 'PATCH', 'DELETE']:
        kwargs = {'json': {'amount_cents': 10}} if method == 'PATCH' else {}
        assert populated.request(method, '/api/transactions/3', **kwargs).status_code == 404
    payload = expense_payload(populated)
    payload['category_id'] = 4
    assert populated.post('/api/transactions', json=payload).status_code == 422


def test_missing_auth(api):
    client, _ = api
    assert client.post('/api/transactions', json=dict(category_id=1, kind='expense', amount_cents=100, transaction_date='2026-11-26')).status_code == 401

@pytest.fixture
def account(api):
    client, engine = api
    payload = {'email':'new@example.com','password':'local-test-password'}
    result = client.post('/api/auth/register', json=payload)
    assert result.status_code == 201
    assert set(result.json()) == {'id','email'}
    return client, engine, payload

def test_password_hash(account):
    client, engine, payload = account
    from sqlalchemy import select
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == payload['email']))
        assert user.password_hash != payload['password']
        assert hasher.verify(user.password_hash, payload['password'])

def test_duplicate(account):
    client, _, payload = account
    assert client.post('/api/auth/register', json={**payload,'email':'NEW@example.com'}).status_code == 409

def test_wrong_password(account):
    client, _, payload = account
    assert client.post('/api/auth/login', json={**payload,'password':'incorrect-password'}).status_code == 401

def test_logout(account):
    client, _, payload = account
    token = client.post('/api/auth/login', json=payload).json()['access_token']
    headers = {'Authorization':'Bearer '+token}
    assert client.get('/api/auth/me', headers=headers).json()['email'] == payload['email']
    assert client.post('/api/auth/logout', headers=headers).status_code == 204
    assert client.get('/api/auth/me', headers=headers).status_code == 401

def test_invalid_token(api):
    client, _ = api
    assert client.get('/api/summary', headers={'Authorization':'Bearer invalid'}).status_code == 401

@pytest.mark.parametrize('path', ['/api/categories','/api/transactions','/api/summary','/api/auth/me'])
def test_requires_auth(api,path):
    client,_ = api
    assert client.get(path).status_code == 401

def test_expired_token(account, monkeypatch):
    import backend.auth as auth
    from datetime import datetime, timezone, timedelta
    client, _, payload = account
    monkeypatch.setattr(auth,'TTL',-1)
    token = client.post('/api/auth/login',json=payload).json()['access_token']
    assert client.get('/api/auth/me',headers={'Authorization':'Bearer '+token}).status_code == 401


def test_analytics_month(populated):
    data = populated.get('/api/analytics?month=2026-11').json()
    assert data['income_cents'] == 10000
    assert data['expense_cents'] == 2500
    assert data['net_cents'] == 7500
    assert data['savings_rate'] == 75
    assert data['spending'] == [{'category':'Food','amount_cents':2500}]
    assert len(data['trend']) == 6
    assert data['trend'][-1]['balance_cents'] == 7500


def test_analytics_empty_month(populated):
    data = populated.get('/api/analytics?month=2026-10').json()
    assert data['savings_rate'] is None
    assert data['spending'] == []
    assert data['trend'][-1]['balance_cents'] == 0


def test_analytics_opening_balance(populated):
    data = populated.get('/api/analytics?month=2027-06').json()
    assert data['income_cents'] == 0
    assert all(row['balance_cents'] == 7500 for row in data['trend'])


def test_analytics_requires_login(api):
    client, _ = api
    assert client.get('/api/analytics?month=2026-11').status_code == 401


@pytest.mark.parametrize('month', ['2026-13', 'bad', '0000-01', '9999-12'])
def test_analytics_invalid_month(populated, month):
    assert populated.get('/api/analytics', params={'month':month}).status_code == 422


def test_budget_lifecycle(populated):
    client = populated
    category = client.get('/api/categories?kind=expense').json()[0]['id']
    payload = dict(category_id=category, month='2026-11', limit_cents=2000)
    result = client.put('/api/budgets', json=payload)
    assert result.status_code == 200
    bid = result.json()['id']
    rows = client.get('/api/budgets?month=2026-11').json()
    assert rows[0]['spent_cents'] == 2500
    assert rows[0]['remaining_cents'] == -500
    assert client.get('/api/budgets?month=2026-10').json() == []
    payload['limit_cents'] = 4000
    assert client.put('/api/budgets', json=payload).json()['id'] == bid
    assert client.get('/api/budgets?month=2026-11').json()[0]['remaining_cents'] == 1500
    assert client.delete(f'/api/budgets/{bid}').status_code == 204
    assert client.get('/api/budgets?month=2026-11').json() == []
    assert client.get('/api/summary').json()['expense_cents'] == 2500


def test_budget_isolation(populated):
    client = populated
    category = client.get('/api/categories?kind=expense').json()[0]['id']
    bid = client.put('/api/budgets', json=dict(category_id=category, month='2026-11', limit_cents=1000)).json()['id']
    login = client.post('/api/auth/login', json={'email':'other@example.com','password':'test-password-123'})
    client.headers['Authorization'] = 'Bearer ' + login.json()['access_token']
    assert client.get('/api/budgets?month=2026-11').json() == []
    assert client.delete(f'/api/budgets/{bid}').status_code == 404
    assert client.put('/api/budgets', json=dict(category_id=category, month='2026-11', limit_cents=1000)).status_code == 422


@pytest.mark.parametrize('changes', [{'limit_cents':0},{'month':'2026-13'},{'month':'0000-01'},{'category_id':999}])
def test_invalid_budget(populated, changes):
    payload = dict(category_id=populated.get('/api/categories?kind=expense').json()[0]['id'], month='2026-11', limit_cents=1000)
    payload.update(changes)
    assert populated.put('/api/budgets', json=payload).status_code == 422


def test_transaction_filters(populated):
    client = populated
    payload = expense_payload(client)
    assert client.post('/api/transactions', json=payload).status_code == 201
    query = f"kind=expense&category_id={payload['category_id']}&start=2026-11-26&end=2026-11-26&search=COFFEE"
    assert len(client.get('/api/transactions?'+query).json()) == 1
    assert client.get('/api/transaction-count?'+query).json() == {'count':1}
    assert client.get('/api/transactions?search=%25').json() == []
    assert client.get('/api/transactions?start=2026-12-01&end=2026-11-01').status_code == 422
    assert client.get('/api/transaction-count?kind=expense').json() == {'count':2}


def test_budget_requires_auth(api):
    client, _ = api
    assert client.get('/api/budgets?month=2026-11').status_code == 401
    assert client.get('/api/transaction-count').status_code == 401


def test_tampered_token_is_rejected(populated):
    token = populated.headers['Authorization'].split()[1]
    header, payload, signature = token.split('.')
    changed = ('A' if signature[0] != 'A' else 'B') + signature[1:]
    populated.headers['Authorization'] = f'Bearer {header}.{payload}.{changed}'
    assert populated.get('/api/summary').status_code == 401


def test_financial_responses_are_not_cached(populated):
    for path in ('/api/summary', '/api/transactions', '/api/budgets?month=2026-11'):
        response = populated.get(path)
        assert response.status_code == 200
        assert response.headers['Cache-Control'] == 'no-store'
