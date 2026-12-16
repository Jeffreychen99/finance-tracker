"""Profile local page generation without initiating network calls or background jobs."""
import sys,time,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
import dashboard
with patch('historical_prices.start'),patch('classification_jobs.start'),patch('local_backups.start'),dashboard.app.test_client() as client:
    for path in ['/','/investments/','/connections/','/investments/quotes/view']:
        client.get(path)
        times=[]
        for _ in range(7):
            start=time.perf_counter();response=client.get(path);times.append(1000*(time.perf_counter()-start));assert response.status_code==200
        print('{}: median {:.1f} ms; {:.1f} KB'.format(path,statistics.median(times),len(response.data)/1000))
