"""Versioned assets and a cheap revision signal for local dashboard state."""
import hashlib,secrets
from pathlib import Path
from flask import request

class Assets:
    def __init__(self, root):
        self.root=Path(root);self.cache={}
    def url(self,name):
        path=self.root/name
        stat=path.stat();stamp=(stat.st_mtime_ns,stat.st_size)
        if name not in self.cache or self.cache[name][0]!=stamp:
            self.cache[name]=(stamp,hashlib.sha256(path.read_bytes()).hexdigest()[:16])
        return '/static/'+name+'?v='+self.cache[name][1]

def revision(db):
    stamps=[]
    for suffix in ('','-wal'):
        try:
            stat=Path(str(db)+suffix).stat();stamps.append((stat.st_mtime_ns,stat.st_size))
        except FileNotFoundError:stamps.append(None)
    return hashlib.sha256(repr(stamps).encode()).hexdigest()[:16]

def install(app, database):
    boot=secrets.token_hex(8)
    current_revision=lambda:boot+'-'+revision(database())
    app.jinja_env.globals['asset_url']=Assets(app.static_folder).url
    @app.get('/data-revision')
    def data_revision():return {'revision':current_revision()}
    @app.after_request
    def stamp(response):
        if not request.path.startswith('/static/'):
            response.headers['X-Data-Revision']=current_revision()
        elif request.args.get('v'):
            response.cache_control.max_age=31536000
            response.cache_control.immutable=True
        return response
