"""Independent top-ten rankings from the full set of comparable positions."""
def rankings(rows):
    rows=list(rows)
    def top(field):
        eligible=[r for r in rows if r.get(field) is not None]
        selected=sorted(eligible,key=lambda r:(-abs(r[field]),r.get('ticker','')))[:10]
        return sorted(selected,key=lambda r:(-r[field],r.get('ticker','')))
    return {'movers':top('percent'),'dollar_movers':top('value')}
