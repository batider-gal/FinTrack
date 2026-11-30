from datetime import date
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, case
from sqlalchemy.orm import Session
from .database import SessionLocal
from .models import User, Category, Transaction, Budget
from .schemas import CategoryRead, TransactionRead, SummaryRead, Kind

from .auth import DB, CurrentUser, get_db, DEMO_EMAIL
router = APIRouter(prefix='/api')

@router.get('/categories', response_model=list[CategoryRead], tags=['Categories'])
def categories(db: DB, uid: CurrentUser, kind: Kind | None = None):
    stmt = select(Category).where(Category.user_id == uid)
    if kind is not None:
        stmt = stmt.where(Category.kind == kind)
    return db.scalars(stmt.order_by(Category.name, Category.id)).all()

def filtered_transactions(uid, kind, category_id, start, end, search):
    stmt = select(Transaction).where(Transaction.user_id == uid)
    if kind is not None:
        stmt = stmt.where(Transaction.kind == kind)
    if category_id is not None:
        stmt = stmt.where(Transaction.category_id == category_id)
    if start and end and start > end:
        raise HTTPException(422, 'Start date must precede end date')
    if start:
        stmt = stmt.where(Transaction.transaction_date >= start)
    if end:
        stmt = stmt.where(Transaction.transaction_date <= end)
    if search:
        stmt = stmt.where(Transaction.description.icontains(search, autoescape=True))
    return stmt

@router.get('/transactions', response_model=list[TransactionRead], tags=['Transactions'])
def transactions(db: DB, uid: CurrentUser, kind: Kind | None = None,
                 limit: Annotated[int, Query(ge=1, le=100)] = 50,
                 offset: Annotated[int, Query(ge=0)] = 0,
                 category_id: Annotated[int, Query(gt=0, le=2**63-1)] | None = None,
                 start: date | None = None, end: date | None = None,
                 search: Annotated[str, Query(max_length=255)] = ''):
    stmt = filtered_transactions(uid, kind, category_id, start, end, search)
    return db.scalars(stmt.order_by(Transaction.transaction_date.desc(), Transaction.id.desc()).offset(offset).limit(limit)).all()

@router.get('/transaction-count', tags=['Transactions'])
def transaction_count(db: DB, uid: CurrentUser, kind: Kind | None = None,
                      category_id: Annotated[int, Query(gt=0, le=2**63-1)] | None = None,
                      start: date | None = None, end: date | None = None,
                      search: Annotated[str, Query(max_length=255)] = ''):
    stmt = filtered_transactions(uid, kind, category_id, start, end, search)
    return {'count': db.scalar(select(func.count()).select_from(stmt.subquery()))}

@router.get('/summary', response_model=SummaryRead, tags=['Summary'])
def summary(db: DB, uid: CurrentUser):
    income, expense, count = db.execute(select(
        func.coalesce(func.sum(case((Transaction.kind == 'income', Transaction.amount_cents), else_=0)), 0),
        func.coalesce(func.sum(case((Transaction.kind == 'expense', Transaction.amount_cents), else_=0)), 0),
        func.count(Transaction.id),
    ).where(Transaction.user_id == uid)).one()
    return SummaryRead(income_cents=income, expense_cents=expense, balance_cents=income-expense, transaction_count=count)

from fastapi import HTTPException, Response, Path
from sqlalchemy.exc import IntegrityError
from .schemas import TransactionCreate, TransactionUpdate

TransactionId = Annotated[int, Path(gt=0, le=2**63-1)]

def find_transaction(db, uid, transaction_id):
    row = db.scalar(select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == uid))
    if row is None:
        raise HTTPException(404, 'Transaction not found')
    return row

def check_category(db, uid, category_id, kind):
    category = db.scalar(select(Category).where(Category.id == category_id, Category.user_id == uid, Category.kind == kind))
    if category is None:
        raise HTTPException(422, 'Category must belong to the current account and match transaction kind')

def save_changes(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Transaction conflicts with database constraints') from None

@router.post('/transactions', response_model=TransactionRead, status_code=201, tags=['Transactions'])
def create_transaction(payload: TransactionCreate, db: DB, uid: CurrentUser):
    check_category(db, uid, payload.category_id, payload.kind)
    row = Transaction(user_id=uid, **payload.model_dump())
    db.add(row)
    save_changes(db)
    db.refresh(row)
    return row

@router.get('/transactions/{transaction_id}', response_model=TransactionRead, tags=['Transactions'])
def read_transaction(transaction_id: TransactionId, db: DB, uid: CurrentUser):
    return find_transaction(db, uid, transaction_id)

@router.patch('/transactions/{transaction_id}', response_model=TransactionRead, tags=['Transactions'])
def update_transaction(transaction_id: TransactionId, payload: TransactionUpdate, db: DB, uid: CurrentUser):
    row = find_transaction(db, uid, transaction_id)
    changes = payload.model_dump(exclude_unset=True)
    check_category(db, uid, changes.get('category_id', row.category_id), changes.get('kind', row.kind))
    for key, value in changes.items():
        setattr(row, key, value)
    save_changes(db)
    db.refresh(row)
    return row

@router.delete('/transactions/{transaction_id}', status_code=204, tags=['Transactions'])
def delete_transaction(transaction_id: TransactionId, db: DB, uid: CurrentUser):
    row = find_transaction(db, uid, transaction_id)
    db.delete(row)
    save_changes(db)
    return Response(status_code=204)

@router.get('/analytics', tags=['Summary'])
def analytics(db: DB, uid: CurrentUser,
              month: Annotated[str, Query(pattern=r'^[0-9]{4}-(0[1-9]|1[0-2])$')]):
    """Return monthly totals, six-month trends and category spending in cents."""
    from datetime import date
    year, number = map(int, month.split('-'))
    if not 2 <= year <= 9998:
        raise HTTPException(422, 'Year must be between 0002 and 9998')
    def shift(delta):
        y, m = divmod(year * 12 + number - 1 + delta, 12)
        return date(y, m + 1, 1)
    start, end = shift(-5), shift(1)
    month_key = func.strftime('%Y-%m', Transaction.transaction_date)
    rows = db.execute(select(month_key, Transaction.kind, func.sum(Transaction.amount_cents))
        .where(Transaction.user_id == uid, Transaction.transaction_date >= start,
               Transaction.transaction_date < end).group_by(month_key, Transaction.kind)).all()
    totals = {(m, k): amount for m, k, amount in rows}
    opening = db.scalar(select(func.coalesce(func.sum(case(
        (Transaction.kind == 'income', Transaction.amount_cents), else_=-Transaction.amount_cents)), 0))
        .where(Transaction.user_id == uid, Transaction.transaction_date < start))
    trend = []
    balance = opening
    for delta in range(-5, 1):
        key = shift(delta).isoformat()[:7]
        income = totals.get((key, 'income'), 0)
        expense = totals.get((key, 'expense'), 0)
        balance += income - expense
        trend.append(dict(month=key, income_cents=income, expense_cents=expense, balance_cents=balance))
    spending = db.execute(select(Category.name, func.sum(Transaction.amount_cents).label('total'))
        .join(Category, Category.id == Transaction.category_id)
        .where(Transaction.user_id == uid, Category.user_id == uid, Transaction.kind == 'expense',
               Transaction.transaction_date >= shift(0), Transaction.transaction_date < end)
        .group_by(Category.id, Category.name).order_by(func.sum(Transaction.amount_cents).desc(), Category.name)).all()
    current = trend[-1]
    income, expense = current['income_cents'], current['expense_cents']
    return dict(month=month, income_cents=income, expense_cents=expense, net_cents=income-expense,
                savings_rate=round(100*(income-expense)/income, 2) if income else None,
                trend=trend, spending=[dict(category=name, amount_cents=amount) for name, amount in spending])


from .schemas import BudgetWrite

Month = Annotated[str, Query(pattern=r'^[0-9]{4}-(0[1-9]|1[0-2])$')]

def month_bounds(month):
    try:
        start = date.fromisoformat(month + '-01')
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    except ValueError:
        raise HTTPException(422, 'Invalid report month') from None
    return start, end

@router.get('/budgets', tags=['Budgets'])
def list_budgets(db: DB, uid: CurrentUser, month: Month):
    start, end = month_bounds(month)
    spending = select(Transaction.category_id, func.sum(Transaction.amount_cents).label('spent')).where(
        Transaction.user_id == uid, Transaction.kind == 'expense',
        Transaction.transaction_date >= start, Transaction.transaction_date < end
    ).group_by(Transaction.category_id).subquery()
    rows = db.execute(select(Budget, Category.name, func.coalesce(spending.c.spent, 0))
        .join(Category, Category.id == Budget.category_id)
        .outerjoin(spending, spending.c.category_id == Budget.category_id)
        .where(Budget.user_id == uid, Budget.month == start).order_by(Category.name)).all()
    return [dict(id=b.id, category_id=b.category_id, category=name, limit_cents=b.limit_cents,
                 spent_cents=spent, remaining_cents=b.limit_cents-spent) for b, name, spent in rows]

@router.put('/budgets', tags=['Budgets'])
def set_budget(payload: BudgetWrite, db: DB, uid: CurrentUser):
    start, _ = month_bounds(payload.month)
    check_category(db, uid, payload.category_id, 'expense')
    row = db.scalar(select(Budget).where(Budget.user_id == uid, Budget.category_id == payload.category_id, Budget.month == start))
    if row is None:
        row = Budget(user_id=uid, category_id=payload.category_id, month=start, limit_cents=payload.limit_cents)
        db.add(row)
    else:
        row.limit_cents = payload.limit_cents
    save_changes(db)
    db.refresh(row)
    return {'id': row.id, 'category_id': row.category_id, 'limit_cents': row.limit_cents, 'month': payload.month}

@router.delete('/budgets/{budget_id}', status_code=204, tags=['Budgets'])
def delete_budget(budget_id: TransactionId, db: DB, uid: CurrentUser):
    row = db.scalar(select(Budget).where(Budget.id == budget_id, Budget.user_id == uid))
    if row is None:
        raise HTTPException(404, 'Budget not found')
    db.delete(row)
    save_changes(db)
    return Response(status_code=204)
