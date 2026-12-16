"""Read saved tracker data; all report initialization runs on an in-memory copy."""
import json
import sqlite3
import sys
from datetime import date, datetime, timezone
from pathlib import Path


def summarize(project, requested_month=''):
    project = Path(project).resolve()
    sys.path.insert(0, str(project))
    import reimbursements
    import income_data
    import budget
    import data_freshness
    source = sqlite3.connect((project / 'state/finance.db').as_uri() + '?mode=ro', uri=True, timeout=3)
    c = sqlite3.connect(':memory:')
    try:
        source.backup(c)
    finally:
        source.close()
    try:
        reimbursements.view(c)
        months = [r[0] for r in c.execute("SELECT DISTINCT substr(date,1,7) FROM budget_transactions WHERE pending=0 AND date<>'' ORDER BY 1 DESC")]
        month = requested_month or (months[0] if months else date.today().strftime('%Y-%m'))
        date.fromisoformat(month + '-01')
        scope = (month + '%',)
        currencies = set()
        for (raw,) in c.execute('SELECT raw_json FROM budget_transactions WHERE pending=0 AND date LIKE ?', scope):
            record = json.loads(raw or '{}')
            currencies.add(record.get('iso_currency_code') or record.get('unofficial_currency_code') or 'Unknown')
        currency = next(iter(currencies)) if len(currencies) == 1 else None
        income = income_data.report(c, month)['total']
        spend = c.execute('SELECT COALESCE(sum(amount),0) FROM budget_transactions WHERE pending=0 AND excluded=0 AND amount>0 AND date LIKE ?', scope).fetchone()[0]
        credits = sum(v for _, v in reimbursements.category_credits(c, month))
        spend -= credits
        categories = {}
        recent = []
        for day, merchant, description, amount, category, subcategory in c.execute('SELECT date,merchant,description,amount,category,subcategory FROM budget_transactions WHERE pending=0 AND excluded=0 AND amount>0 AND date LIKE ? ORDER BY date DESC,transaction_id', scope):
            label = budget.group(category, subcategory, description)
            categories[label] = categories.get(label, 0) + amount
            if len(recent) < 5:
                recent.append({'date': day, 'name': merchant or description or 'Expense', 'amount': amount, 'category': label})
        for label, amount in reimbursements.category_credits(c, month):
            categories[label] = categories.get(label, 0) - amount
        return {'month': month, 'months': months, 'empty': not currencies, 'currency': currency,
                'mixedCurrencies': len(currencies) > 1 or currency == 'Unknown',
                'income': income, 'spending': spend, 'net': income-spend,
                'categories': [{'name': k, 'amount': v} for k,v in sorted(categories.items(), key=lambda x: -x[1])],
                'recent': recent, 'freshness': data_freshness.spending(c),
                'readAt': datetime.now(timezone.utc).isoformat()}
    finally:
        c.close()


if __name__ == '__main__':
    print(json.dumps(summarize(sys.argv[1], sys.argv[2] if len(sys.argv)>2 else ''), allow_nan=False))
