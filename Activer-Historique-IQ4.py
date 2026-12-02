import json,urllib.request
from lanceur.console_client import console_headers
base='http://127.0.0.1:8765'
authorization=console_headers(base)
def post(path,data):
 req=urllib.request.Request(base+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json','Origin':base,**authorization})
 with urllib.request.urlopen(req,timeout=60) as r:return json.load(r)
with urllib.request.urlopen(urllib.request.Request(base+'/api/settings',headers=authorization)) as r:s=json.load(r)
s.update(history_enabled=True,history_slots=6,history_every=16384)
post('/api/set-default',s)
print('Réutilisation historique enregistrée : 6 points, intervalle 16384 tokens.')
print(post('/api/stop',{}))
print(post('/api/start',s))

