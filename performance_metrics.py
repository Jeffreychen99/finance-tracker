"""Bounded, in-memory timing counters; never record arguments or financial data."""
from collections import defaultdict,deque
from functools import wraps
from threading import Lock
from time import perf_counter
_lock=Lock()
_samples=defaultdict(lambda:deque(maxlen=100))

def record(name,seconds):
    with _lock:_samples[name].append(round(seconds*1000,3))

def timed(name):
    def decorate(function):
        @wraps(function)
        def measured(*args,**kwargs):
            start=perf_counter()
            try:return function(*args,**kwargs)
            finally:record(name,perf_counter()-start)
        return measured
    return decorate

def snapshot():
    with _lock:
        return {name:{'samples':len(values),'mean_ms':round(sum(values)/len(values),2),'max_ms':max(values),'latest_ms':values[-1]} for name,values in _samples.items() if values}
