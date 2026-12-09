import sys,json
from fastapi.testclient import TestClient
from app.main import app
import os
D=os.environ.get('EDO_FILES','/tmp/zrun/edo/')
slots=[('inbox','overdue','Бажарилмаган.xlsx'),('inbox','progress','Бажарилмоқда ижро учун.xlsx'),('appeal','overdue','мурожаатлар бажарилмаган.xlsx'),('appeal','progress','Мурожаат бажарилмоқда.xlsx'),('sent','overdue','бажарилмаган ижрочилар.xlsx'),('sent','progress','бажарилмоқда ижрочилар.xlsx')]
with TestClient(app) as c:
    c.post('/login',data={'login':'admin','password':'secret123'},follow_redirects=False)
    print(c.post('/api/edo/people/import',files={'file':open('/tmp/zrun/edo_staff.xlsx','rb')},data={'dry':'0'}).json()['count'])
    for s,l,f in slots:
        r=c.post('/api/edo/import',files={'file':open(D+f,'rb')},data={'section':s,'list':l,'dry':'0'}).json()
        print(s,l,r['rows'],r['created'],r['updated'],r['removed'])
