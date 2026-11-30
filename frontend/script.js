'use strict';
const $ = id => document.getElementById(id);
let token = '', mode = 'login', categories = [], offset = 0, editing = null, generation = 0, busy = false;
const size = 20;
const money = cents => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(cents / 100);
function message(id, value = '') { $(id).textContent = value; }
function authScreen(reason = '') { generation++; token = ''; categories = []; offset = 0; editing = null; busy = false; if ($('editor').open)
    $('editor').close(); $('app').hidden = true; $('auth').hidden = false; $('rows').replaceChildren(); clearAnalytics(); clearBudgets(); resetFilters(); $('account').textContent = ''; $('password').value = ''; ['balance', 'income', 'expense'].forEach(id => $(id).textContent = '—'); message('notice'); message('editor-error'); message('auth-error', reason); }
async function api(path, options = {}) { const current = token; const headers = { Accept: 'application/json' }; if (options.body)
    headers['Content-Type'] = 'application/json'; if (current)
    headers.Authorization = `Bearer ${current}`; const response = await fetch('/api' + path, { ...options, headers, cache: 'no-store' }); if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    if (response.status === 401 && current && current === token)
        authScreen('Session expired. Please sign in again.');
    const detail = typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? data.detail.map(x => x.msg).join('; ') : `Request failed (${response.status})`;
    throw Error(detail);
} return response.status === 204 ? null : response.json(); }
$('toggle-auth').onclick = () => { mode = mode === 'login' ? 'register' : 'login'; $('auth-title').textContent = mode === 'login' ? 'Welcome back' : 'Create your account'; $('auth-sub').textContent = mode === 'login' ? 'Sign in to your FinTrack account.' : 'Start tracking your finances.'; $('auth-submit').textContent = mode === 'login' ? 'Sign in' : 'Create account'; $('toggle-auth').textContent = mode === 'login' ? 'Create an account' : 'Already registered? Sign in'; $('password').autocomplete = mode === 'login' ? 'current-password' : 'new-password'; message('auth-error'); };
$('auth-form').onsubmit = async (e) => { e.preventDefault(); $('auth-submit').disabled = true; $('toggle-auth').disabled = true; message('auth-error'); try {
    const body = JSON.stringify({ email: $('email').value.trim(), password: $('password').value });
    if (mode === 'register')
        await api('/auth/register', { method: 'POST', body });
    const login = await api('/auth/login', { method: 'POST', body });
    token = login.access_token;
    $('password').value = '';
    const me = await api('/auth/me');
    $('account').textContent = me.email;
    $('auth').hidden = true;
    $('app').hidden = false;
    offset = 0;
    await load();
}
catch (err) {
    authScreen(err.message);
}
finally {
    $('auth-submit').disabled = false;
    $('toggle-auth').disabled = false;
} };
async function load() { const g = ++generation; const query = filterQuery(); const [summary, cats, rows, total] = await Promise.all([api('/summary'), api('/categories'), api(`/transactions?limit=${size}&offset=${offset}&${query}`), api(`/transaction-count?${query}`)]); if (g !== generation || !token)
    return; categories = cats; populateFilters(); loadAnalytics(); if (view === 'budgets')
    loadBudgets(); if (!rows.length && offset > 0) {
    offset = Math.max(0, offset - size);
    return load();
} $('balance').textContent = money(summary.balance_cents); $('income').textContent = money(summary.income_cents); $('expense').textContent = money(summary.expense_cents); $('count').textContent = `${total.count} total transactions`; $('page').textContent = total.count ? `${offset + 1}–${offset + rows.length} of ${total.count}` : '0 transactions'; $('prev').disabled = offset === 0; $('next').disabled = offset + rows.length >= total.count; $('empty').hidden = rows.length > 0; $('rows').replaceChildren(); for (const row of rows) {
    const tr = document.createElement('tr');
    const cat = cats.find(c => c.id === row.category_id);
    for (const [i, value] of [row.description || 'Untitled', cat?.name || 'Unknown', row.transaction_date, (row.kind === 'income' ? '+' : '−') + money(row.amount_cents)].entries()) {
        const td = document.createElement('td');
        td.textContent = value;
        if (i === 3)
            td.className = row.kind === 'income' ? 'positive' : 'negative';
        tr.append(td);
    }
    const actions = document.createElement('td');
    for (const [label, handler] of [['Edit', () => openEditor(row)], ['Delete', () => remove(row)]]) {
        const btn = document.createElement('button');
        btn.className = 'secondary';
        btn.textContent = label;
        btn.onclick = handler;
        actions.append(btn);
    }
    tr.append(actions);
    $('rows').append(tr);
} }
async function refresh() { try {
    message('notice');
    await load();
}
catch (err) {
    if (token)
        message('notice', err.message);
} }
$('refresh').onclick = refresh;
$('prev').onclick = () => { offset = Math.max(0, offset - size); refresh(); };
$('next').onclick = () => { offset += size; refresh(); };
for (const button of document.querySelectorAll('[data-view]'))
    button.onclick = () => {
        view = button.dataset.view;
        for (const b of document.querySelectorAll('[data-view]'))
            b.classList.toggle('active', b === button);
        const dashboard = view === 'dashboard';
        $('overview').hidden = !dashboard;
        $('analytics').hidden = !dashboard;
        $('budgets').hidden = view !== 'budgets';
        $('transaction-panel').hidden = view === 'budgets';
        $('filters').hidden = view !== 'transactions';
        $('new').hidden = view === 'budgets';
        $('page-title').textContent = dashboard ? 'Overview' : view === 'budgets' ? 'Budgets' : 'Transactions';
        $('list-title').textContent = dashboard ? 'Recent transactions' : 'All transactions';
        offset = 0;
        refresh();
    };
function setCategories(selected) { $('category').replaceChildren(); for (const c of categories.filter(c => c.kind === $('kind').value)) {
    const opt = document.createElement('option');
    opt.value = c.id;
    opt.textContent = c.name;
    $('category').append(opt);
} if (selected != null)
    $('category').value = String(selected); }
$('kind').onchange = () => setCategories();
function localDate() { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; }
function openEditor(row = null) { if (busy)
    return; editing = row?.id ?? null; $('editor-title').textContent = row ? 'Edit transaction' : 'Add transaction'; $('kind').value = row?.kind || 'expense'; setCategories(row?.category_id); $('amount').value = row ? (row.amount_cents / 100).toFixed(2) : ''; $('date').value = row?.transaction_date || localDate(); $('description').value = row?.description || ''; message('editor-error'); $('editor').showModal(); }
$('new').onclick = () => openEditor();
$('close').onclick = () => { if (!busy)
    $('editor').close(); };
$('editor').addEventListener('cancel', e => { if (busy)
    e.preventDefault(); });
$('transaction-form').onsubmit = async (e) => { e.preventDefault(); if (busy)
    return; const raw = $('amount').value.trim(); if (!/^\d+(\.\d{1,2})?$/.test(raw)) {
    message('editor-error', 'Enter a positive amount with up to two decimal places.');
    return;
} const [whole, frac = ''] = raw.split('.'); const cents = Number(whole) * 100 + Number(frac.padEnd(2, '0')); if (!Number.isSafeInteger(cents) || cents < 1 || cents > 1e12) {
    message('editor-error', 'Amount is outside the allowed range.');
    return;
} busy = true; $('save').disabled = true; const id = editing; try {
    await api('/transactions' + (id === null ? '' : `/${id}`), { method: id === null ? 'POST' : 'PATCH', body: JSON.stringify({ kind: $('kind').value, category_id: Number($('category').value), amount_cents: cents, transaction_date: $('date').value, description: $('description').value }) });
    $('editor').close();
    offset = 0;
    await refresh();
}
catch (err) {
    if (token)
        message('editor-error', err.message);
}
finally {
    busy = false;
    $('save').disabled = false;
} };
async function remove(row) { if (busy || !confirm('Delete this transaction?'))
    return; busy = true; try {
    await api(`/transactions/${row.id}`, { method: 'DELETE' });
    await refresh();
}
catch (err) {
    if (token)
        message('notice', err.message);
}
finally {
    busy = false;
} }
$('logout').onclick = async () => { if (busy)
    return; $('logout').disabled = true; try {
    await api('/auth/logout', { method: 'POST' });
    authScreen('Signed out.');
}
catch (err) {
    if (token)
        message('notice', 'Could not sign out: ' + err.message);
}
finally {
    $('logout').disabled = false;
} };
// Monthly analytics uses a separate request so report failures do not block transactions.
let reportRequest = 0;
const reportMonth = $('report-month');
reportMonth.value = localDate().slice(0, 7);
const chartColors = ['#176b91', '#087c63', '#d97706', '#7c3aed', '#b44b43', '#64748b'];
function clearAnalytics() {
    reportRequest++;
    for (const id of ['monthly-income', 'monthly-expense', 'monthly-net', 'savings-rate'])
        message(id, '—');
    for (const id of ['cash-chart', 'spending-chart', 'spending-legend', 'balance-chart'])
        $(id).replaceChildren();
    message('analytics-error');
}
function svgElement(tag, attrs, text) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs))
        node.setAttribute(key, value);
    if (text !== undefined)
        node.textContent = text;
    return node;
}
function chart(id, label) {
    const svg = svgElement('svg', { viewBox: '0 0 480 220', role: 'img', 'aria-label': label });
    $(id).replaceChildren(svg);
    return svg;
}
function drawCash(trend) {
    const svg = chart('cash-chart', 'Monthly income and expenses');
    const max = Math.max(1, ...trend.flatMap(row => [row.income_cents, row.expense_cents]));
    trend.forEach((row, i) => {
        const x = 36 + i * 74;
        for (const [j, key] of ['income_cents', 'expense_cents'].entries()) {
            const height = row[key] / max * 150;
            const bar = svgElement('rect', { x: x + j * 24, y: 175 - height, width: 20, height, rx: 3, fill: chartColors[j === 0 ? 1 : 4] });
            bar.append(svgElement('title', {}, `${row.month}: ${money(row[key])}`));
            svg.append(bar);
        }
        svg.append(svgElement('text', { x: x + 22, y: 198, 'text-anchor': 'middle' }, row.month.slice(2)));
    });
    svg.append(svgElement('line', { x1: 20, x2: 460, y1: 175, y2: 175, stroke: '#dce5ed' }));
}
function drawSpending(rows) {
    const total = rows.reduce((sum, row) => sum + row.amount_cents, 0);
    $('spending-legend').replaceChildren();
    $('spending-chart').replaceChildren();
    if (!total) {
        message('spending-chart', 'No expenses this month.');
        return;
    }
    const ring = document.createElement('div');
    ring.className = 'spending-ring';
    ring.setAttribute('role', 'img');
    ring.setAttribute('aria-label', 'Spending breakdown; values listed below');
    let start = 0;
    const stops = rows.map((row, i) => {
        const end = start + row.amount_cents / total * 100;
        const color = chartColors[i % chartColors.length];
        const stop = `${color} ${start}% ${end}%`;
        start = end;
        const line = document.createElement('div');
        const dot = document.createElement('span');
        dot.className = 'legend-dot';
        dot.style.background = color;
        line.append(dot, document.createTextNode(`${row.category}: ${money(row.amount_cents)} (${(row.amount_cents / total * 100).toFixed(1)}%)`));
        $('spending-legend').append(line);
        return stop;
    });
    ring.style.background = `conic-gradient(${stops.join(',')})`;
    $('spending-chart').append(ring);
}
function drawBalance(trend) {
    const svg = chart('balance-chart', 'Six-month balance history');
    const low = Math.min(0, ...trend.map(row => row.balance_cents));
    const high = Math.max(0, ...trend.map(row => row.balance_cents));
    const y = value => 160 - (value - low) / (high - low || 1) * 125;
    svg.append(svgElement('line', { x1: 36, x2: 444, y1: y(0), y2: y(0), stroke: '#dce5ed', 'stroke-dasharray': '4 4' }));
    svg.append(svgElement('polyline', { points: trend.map((r, i) => `${36 + i * 81.6},${y(r.balance_cents)}`).join(' '), fill: 'none', stroke: chartColors[0], 'stroke-width': 3 }));
    trend.forEach((row, i) => {
        const x = 36 + i * 81.6;
        const point = svgElement('circle', { cx: x, cy: y(row.balance_cents), r: 4, fill: chartColors[0] });
        point.append(svgElement('title', {}, `${row.month}: ${money(row.balance_cents)}`));
        svg.append(point, svgElement('text', { x, y: 192, 'text-anchor': 'middle' }, row.month.slice(2)));
    });
}
async function loadAnalytics() {
    clearAnalytics();
    const request = reportRequest;
    if (!token || !reportMonth.value || !reportMonth.checkValidity())
        return;
    try {
        const data = await api(`/analytics?month=${encodeURIComponent(reportMonth.value)}`);
        if (request !== reportRequest || !token)
            return;
        message('monthly-income', money(data.income_cents));
        message('monthly-expense', money(data.expense_cents));
        message('monthly-net', money(data.net_cents));
        message('savings-rate', data.savings_rate === null ? 'N/A' : `${data.savings_rate}%`);
        drawCash(data.trend);
        drawSpending(data.spending);
        drawBalance(data.trend);
    }
    catch (err) {
        if (request === reportRequest && token)
            message('analytics-error', err.message);
    }
}
reportMonth.addEventListener('change', loadAnalytics);
let view = 'dashboard', appliedFilters = {}, budgetRequest = 0;
$('budget-month').value = localDate().slice(0, 7);
function filterQuery() { return new URLSearchParams(view === 'transactions' ? appliedFilters : {}).toString(); }
function resetFilters() { $('filters').reset(); appliedFilters = {}; }
function populateFilters() {
    for (const [id, items, placeholder] of [['filter-category', categories, 'All categories'], ['budget-category', categories.filter(c => c.kind === 'expense'), null]]) {
        const select = $(id), old = select.value;
        select.replaceChildren();
        if (placeholder)
            select.append(new Option(placeholder, ''));
        for (const c of items)
            select.append(new Option(c.name, c.id));
        if ([...select.options].some(o => o.value === old))
            select.value = old;
    }
}
$('filters').onsubmit = e => {
    e.preventDefault();
    appliedFilters = {};
    for (const key of ['search', 'kind', 'category', 'start', 'end']) {
        const value = $('filter-' + key).value.trim();
        if (value)
            appliedFilters[key === 'category' ? 'category_id' : key] = value;
    }
    offset = 0;
    refresh();
};
$('filter-reset').onclick = () => { resetFilters(); offset = 0; refresh(); };
function clearBudgets() { budgetRequest++; $('budget-rows').replaceChildren(); message('budget-error'); $('budget-limit').value = ''; $('budget-category').replaceChildren(); $('filter-category').replaceChildren(new Option('All categories', '')); }
async function loadBudgets() {
    const request = ++budgetRequest, month = $('budget-month').value;
    $('budget-rows').replaceChildren();
    message('budget-error');
    if (!token || !month)
        return;
    try {
        const rows = await api('/budgets?month=' + encodeURIComponent(month));
        if (request !== budgetRequest || !token)
            return;
        if (!rows.length) {
            message('budget-rows', 'No budgets for this month. Set a category limit above.');
            return;
        }
        for (const row of rows) {
            const card = document.createElement('article');
            card.className = 'budget-item';
            const heading = document.createElement('h3');
            heading.textContent = row.category;
            const text = document.createElement('p');
            text.textContent = `${money(row.spent_cents)} spent of ${money(row.limit_cents)} · ${row.remaining_cents < 0 ? money(-row.remaining_cents) + ' over budget' : money(row.remaining_cents) + ' remaining'}`;
            const bar = document.createElement('progress');
            bar.max = row.limit_cents;
            bar.value = Math.min(row.spent_cents, row.limit_cents);
            bar.setAttribute('aria-label', row.category + ' budget usage');
            if (row.remaining_cents < 0) {
                card.classList.add('over-budget');
                text.className = 'negative';
            }
            const edit = document.createElement('button');
            edit.className = 'secondary';
            edit.textContent = 'Edit';
            edit.onclick = () => { $('budget-category').value = String(row.category_id); $('budget-limit').value = (row.limit_cents / 100).toFixed(2); $('budget-limit').focus(); };
            const remove = document.createElement('button');
            remove.className = 'secondary';
            remove.textContent = 'Delete';
            remove.onclick = async () => { if (!confirm('Delete this budget? Transactions will not be affected.'))
                return; try {
                await api('/budgets/' + row.id, { method: 'DELETE' });
                await loadBudgets();
            }
            catch (err) {
                if (token)
                    message('budget-error', err.message);
            } };
            card.append(heading, text, bar, edit, remove);
            $('budget-rows').append(card);
        }
    }
    catch (err) {
        if (token && request === budgetRequest)
            message('budget-error', err.message);
    }
}
$('budget-month').onchange = loadBudgets;
$('budget-form').onsubmit = async (e) => {
    e.preventDefault();
    const raw = $('budget-limit').value.trim();
    if (!/^\d+(\.\d{1,2})?$/.test(raw)) {
        message('budget-error', 'Enter a positive amount with up to two decimal places.');
        return;
    }
    const [whole, frac = ''] = raw.split('.');
    const cents = Number(whole) * 100 + Number(frac.padEnd(2, '0'));
    if (!Number.isSafeInteger(cents) || cents < 1 || cents > 1e12) {
        message('budget-error', 'Amount is outside the allowed range.');
        return;
    }
    const button = e.submitter;
    if (button)
        button.disabled = true;
    try {
        await api('/budgets', { method: 'PUT', body: JSON.stringify({ month: $('budget-month').value, category_id: Number($('budget-category').value), limit_cents: cents }) });
        $('budget-limit').value = '';
        await loadBudgets();
    }
    catch (err) {
        if (token)
            message('budget-error', err.message);
    }
    finally {
        if (button)
            button.disabled = false;
    }
};
