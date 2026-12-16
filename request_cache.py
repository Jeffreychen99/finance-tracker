"""Request-scoped report reuse; never share financial results across requests."""
from copy import deepcopy
from functools import wraps
from inspect import signature
from datetime import date
from flask import g,has_request_context,request

def memoize(function):
    sig=signature(function)
    @wraps(function)
    def cached(connection,*args,**kwargs):
        if not has_request_context() or request.method!='GET':return function(connection,*args,**kwargs)
        cache=g.setdefault('_reports',{})
        bound=sig.bind(connection,*args,**kwargs);bound.apply_defaults()
        if 'today' in bound.arguments and bound.arguments['today'] is None:bound.arguments['today']=date.today()
        key=(function.__module__,function.__name__,tuple(bound.arguments.items()))
        if key not in cache:cache[key]=function(connection,*args,**kwargs)
        return deepcopy(cache[key])
    return cached

def once_per_request(function):
    """Skip repeated schema checks on the same connection within one request."""
    @wraps(function)
    def wrapped(connection):
        if not has_request_context():return function(connection)
        done=g.setdefault('_initialized_schemas',set())
        key=(function,connection)
        if key not in done:
            result=function(connection)
            done.add(key)
            return result
    return wrapped
