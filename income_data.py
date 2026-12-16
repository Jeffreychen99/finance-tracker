"""One definition of posted income for the overview, budget and AI summaries."""
PREDICATE="(category='INCOME' OR subcategory IN ('INCOME_WAGES','INCOME_SALARY'))"
WAGES="subcategory IN ('INCOME_WAGES','INCOME_SALARY')"
from request_cache import memoize
@memoize
def report(c,month,account=''):
    from reimbursements import view
    view(c)
    rows=c.execute("SELECT transaction_id,date,COALESCE(NULLIF(merchant,''),description),-amount,subcategory FROM budget_transactions WHERE pending=0 AND ((excluded=0 AND amount<0) OR (subcategory='INCOME_WAGE_REVERSAL' AND amount>0)) AND date LIKE ? AND (?='' OR account_id=?) AND "+PREDICATE+" ORDER BY date",(month+'%',account,account)).fetchall()
    wages=sum(r[3] for r in rows if r[4] in ('INCOME_WAGES','INCOME_SALARY','INCOME_WAGE_REVERSAL'))
    sources={}
    for row in rows:sources[row[2]]=sources.get(row[2],0)+row[3]
    candidates=c.execute("SELECT transaction_id,date,COALESCE(NULLIF(merchant,''),description),-amount,exclude_reason FROM budget_transactions WHERE pending=0 AND amount<0 AND date LIKE ? AND (?='' OR account_id=?) AND NOT "+PREDICATE+" AND lower(account_name) NOT LIKE '%venmo%' ORDER BY amount LIMIT 30",(month+'%',account,account)).fetchall()
    return {'total':sum(r[3] for r in rows),'wages':wages,'other':sum(r[3] for r in rows)-wages,'sources':list(sources.items()),'rows':rows,'candidates':candidates}
