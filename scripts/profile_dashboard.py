"""Synthetic, offline route benchmark; no personal financial data in output."""
import cProfile,io,json,pstats,statistics,time
from visual_fixture import demo,dashboard

def benchmark():
 with demo():
  client=dashboard.app.test_client();results={}
  for route in ('/','/investments/','/connections/'):
   profile=cProfile.Profile();times=[];sizes=[]
   for _ in range(8):
    start=time.perf_counter();profile.enable();response=client.get(route);profile.disable()
    assert response.status_code==200,(route,response.status_code)
    times.append((time.perf_counter()-start)*1000);sizes.append(len(response.data))
   stream=io.StringIO();pstats.Stats(profile,stream=stream).strip_dirs().sort_stats('cumulative').print_stats(40)
   results[route]={'cold_ms':round(times[0],2),'warm_median_ms':round(statistics.median(times[1:]),2),'html_bytes':sizes[-1],'profile':stream.getvalue()}
  print(json.dumps(results,indent=2))
if __name__=='__main__':benchmark()
