"""Cached public company country profiles; never infer country from currency."""
import re,html,sqlite3
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import requests

# Reporting buckets, independent of whether a country is an emerging market.
# Hong Kong is grouped with China for this view. Taiwan remains in Asia-Pacific.
COUNTRY_GROUPS = {
    'US': ('United States', 'United States of America', 'US', 'USA'),
    'Canada': ('Canada',),
    'China': ('China', 'Mainland China', 'Hong Kong', 'Hong Kong SAR', 'Macau', 'Macao'),
    'Japan': ('Japan',),
    'Asia-Pacific ex China & Japan': (
        'Australia', 'Bangladesh', 'Bhutan', 'Brunei', 'Cambodia', 'Fiji', 'India',
        'Indonesia', 'Laos', 'Malaysia', 'Maldives', 'Mongolia', 'Myanmar', 'Nepal',
        'New Zealand', 'Pakistan', 'Philippines', 'Singapore', 'South Korea',
        'Korea, Republic of', 'Republic of Korea', 'Sri Lanka', 'Taiwan', 'Thailand',
        'Timor-Leste', 'Vietnam', 'Viet Nam',
    ),
    'EMEA': (
        'Albania', 'Algeria', 'Angola', 'Armenia', 'Austria', 'Azerbaijan', 'Bahrain',
        'Belgium', 'Bosnia and Herzegovina', 'Botswana', 'Bulgaria', 'Croatia', 'Cyprus',
        'Czech Republic', 'Czechia', 'Denmark', 'Egypt', 'Estonia', 'Ethiopia', 'Finland',
        'France', 'Georgia', 'Germany', 'Ghana', 'Greece', 'Hungary', 'Iceland', 'Iran',
        'Iraq', 'Ireland', 'Israel', 'Italy', 'Ivory Coast', 'Jordan', 'Kazakhstan',
        'Kenya', 'Kuwait', 'Latvia', 'Lebanon', 'Liechtenstein', 'Lithuania', 'Luxembourg',
        'Malta', 'Mauritius', 'Morocco', 'Namibia', 'Netherlands', 'Nigeria', 'Norway',
        'Oman', 'Poland', 'Portugal', 'Qatar', 'Romania', 'Russia', 'Saudi Arabia',
        'Senegal', 'Serbia', 'Slovakia', 'Slovenia', 'South Africa', 'Spain', 'Sweden',
        'Switzerland', 'Tanzania', 'Tunisia', 'Turkey', 'Türkiye', 'Uganda', 'Ukraine',
        'United Arab Emirates', 'United Kingdom', 'UK', 'Zambia', 'Zimbabwe',
    ),
    'Latin America & Caribbean': (
        'Argentina', 'Belize', 'Bolivia', 'Brazil', 'Chile', 'Colombia', 'Costa Rica',
        'Dominican Republic', 'Ecuador', 'El Salvador', 'Guatemala', 'Guyana', 'Honduras',
        'Jamaica', 'Mexico', 'Nicaragua', 'Panama', 'Paraguay', 'Peru', 'Puerto Rico',
        'Suriname', 'Trinidad and Tobago', 'Uruguay', 'Venezuela',
    ),
}
COUNTRY_TO_REGION = {
    country.casefold(): region
    for region, countries in COUNTRY_GROUPS.items()
    for country in countries
}
REGIONS = [*COUNTRY_GROUPS, 'Other international', 'Global / mixed', 'Not applicable', 'Unknown']


def region_for_country(country):
    return COUNTRY_TO_REGION.get(country.strip().casefold(), 'Other international')


def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS investment_countries(ticker TEXT PRIMARY KEY,country TEXT,url TEXT,checked TEXT)')

def fetch(ticker):
    if not re.fullmatch(r'[A-Z0-9.\-]{1,12}',ticker):return None
    url='https://stockanalysis.com/stocks/'+ticker.lower().replace('.','-')+'/company/'
    try:
        r=requests.get(url,timeout=12);r.raise_for_status()
        match=re.search(r'>Country</td>\s*<td[^>]*>([^<]+)</td>',r.text)
        if match:return ticker,html.unescape(match.group(1)).strip(),url,datetime.now(timezone.utc).isoformat()
    except requests.RequestException:pass
    return None

def refresh(db):
    import investment_data
    with sqlite3.connect(db) as c:
        init(c)
        portfolio=investment_data.report(c)
        cached={row[0] for row in c.execute("SELECT ticker FROM investment_countries WHERE checked>datetime('now','-30 days')")}
        tickers=sorted({h['ticker'] for h in portfolio['holdings'] if h['type']=='equity' and h['ticker'] not in cached})
        c.commit()
    with ThreadPoolExecutor(max_workers=5) as pool:results=list(pool.map(fetch,tickers))
    with sqlite3.connect(db,timeout=15) as c:
        for row in results:
            if row:c.execute('INSERT OR REPLACE INTO investment_countries VALUES(?,?,?,?)',row)
