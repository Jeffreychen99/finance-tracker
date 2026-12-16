import json,sqlite3,unittest
from datetime import datetime,timezone
from unittest.mock import patch
import stock_watch

class WatchTests(unittest.TestCase):
    def test_only_current_holdings_and_recent_news_become_actions(self):
        c=sqlite3.connect(':memory:');stock_watch.init(c)
        now=datetime.now(timezone.utc)
        entry={'stamp':now.timestamp(),'title':'Company earnings update','url':'https://example.com/news','published':now.isoformat()}
        c.execute('INSERT INTO stock_watch VALUES(?,?,?,?)',('ABC',now.isoformat(),json.dumps([entry]),''))
        with patch.object(stock_watch,'targets',return_value=[('ABC','Example')]):
            self.assertIn('ABC',stock_watch.recommendation(c)['title'])
            entry['stamp']-=8*86400
            c.execute('UPDATE stock_watch SET data=?',(json.dumps([entry]),))
            self.assertIsNone(stock_watch.recommendation(c))
        with patch.object(stock_watch,'targets',return_value=[]):self.assertIsNone(stock_watch.recommendation(c))
