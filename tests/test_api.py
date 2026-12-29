"""Run after installing requirements-dev.txt; dependency absence is explicit."""
import importlib.util
import os
import tempfile
import unittest
from unittest.mock import patch

available = all(importlib.util.find_spec(m) for m in ('fastapi','httpx'))


@unittest.skipUnless(available, 'FastAPI/httpx unavailable; install requirements-dev.txt')
class ApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from attendance.server import create_app
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'ADMIN_TOKEN':'a'*64,'DATABASE_URL':self.database_url(),'OMNIS_TOKEN_API':'1','OMNIS_FACE_WORKER':'0'})
        self.env.start()
        self.client = TestClient(create_app())
        self.client.__enter__()
        self.auth = {'Authorization':'Bearer '+'a'*64}
        for site in ('Test','Factory','Home','Local','New home','North','Pune plant','Remote','South','Home only','Plant'):
            self.client.post('/api/sites',headers=self.auth,json={'name':site})
        for contractor in ('Acme','Acme Services','Vendor','Other'):
            self.client.post('/api/contractors',headers=self.auth,json={'name':contractor})

    def database_url(self):
        return f'sqlite:///{self.temp.name}/test.db'

    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.env.stop()
        self.temp.cleanup()

    def test_auth_ingestion_retry_and_csv(self):
        self.assertEqual(self.client.get('/api/devices').status_code,401)
        self.assertEqual(self.client.get('/healthz').status_code,200)
        registered = self.client.post('/api/devices',headers=self.auth,json={'id':'s1','name':'Simulator','site':'Test'})
        self.assertEqual(registered.status_code,201)
        device_auth = {'Authorization':'Bearer '+registered.json()['token']}
        body = {'events':[{'event_id':'1','employee_id':'=unsafe','occurred_at':'2026-10-27T09:00:00+05:30'}]}
        self.assertEqual(self.client.post('/api/simulator/s1/events',json=body).status_code,401)
        first = self.client.post('/api/simulator/s1/events',headers=device_auth,json=body)
        self.assertEqual(first.status_code,200)
        self.assertEqual(first.json()['accepted'],1)
        retry = self.client.post('/api/simulator/s1/events',headers=device_auth,json=body)
        self.assertEqual(retry.json()['duplicates'],1)
        csv = self.client.get('/api/punches.csv',headers=self.auth)
        self.assertIn("'=unsafe",csv.text)
        self.assertEqual(self.client.get('/api/punches?limit=99999',headers=self.auth).status_code,400)
        invalid = self.client.post('/api/simulator/s1/events',headers=device_auth,json={'events':[{}]})
        self.assertEqual(invalid.status_code,400)

    def test_combined_gateway_download_and_device_listener_isolation(self):
        import io, zipfile
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        path='/static/downloads/omnis-gateway.zip'
        self.assertEqual(self.client.get(path).status_code,401)  # sign-in required
        response=self.client.get(path,headers=self.auth)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['content-type'],'application/zip')
        self.assertIn('omnis-gateway.zip',response.headers['content-disposition'])
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertIn('OmnisGateway/Start.command',archive.namelist())
            self.assertIn('OmnisGateway/Start.cmd',archive.namelist())
        self.assertEqual(self.client.get('/static/downloads/omnis-windows-gateway.zip',headers=self.auth).content,response.content)
        self.assertEqual(self.client.get('/static/downloads/gateway.json').status_code,404)
        with TestClient(create_device_app()) as device:
            self.assertEqual(device.get(path).status_code,404)

    def test_frontend_assets_are_served_only_by_portal(self):
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app

        with TestClient(create_device_app()) as device:
            for path, mime in (('/app.js', 'text/javascript'), ('/style.css', 'text/css')):
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertTrue(response.headers['content-type'].startswith(mime))
                    self.assertIn("script-src 'self'", response.headers['content-security-policy'])
                    self.assertIn("base-uri 'none'", response.headers['content-security-policy'])
                    self.assertNotIn('192.168.0.195', response.text)  # server address not public before sign-in
                    self.assertEqual(device.get(path).status_code, 404)
            for path in ('/shadcn.js', '/shadcn.css'):
                self.assertEqual(self.client.get(path).status_code, 404)
        servers = self.client.get('/api/matrix/push-servers', headers=self.auth).json()
        self.assertEqual((servers['lan']['port'], servers['remote']['address']), ('8090', 'omnis.parason.io'))
        self.assertEqual(self.client.get('/api/matrix/push-servers').status_code, 401)

    def matrix(self):
        response = self.client.post('/api/matrix/devices',headers=self.auth,json={
            'id':'matrix-1','name':'Pilot','site':'Test','model':'ARGO FACEE','firmware':'V01R22.01',
            'serial_no':'AABBCCDDEEFF','device_type':8,'address':'192.168.5.80'})
        self.assertEqual(response.status_code,201)
        return response.json()['token']

    def test_matrix_terminal_details_can_be_edited_validated_and_audited(self):
        self.matrix()
        url='/api/matrix/devices/matrix-1'
        self.assertEqual(self.client.put(url,json={'name':'X'}).status_code,401)
        saved=self.client.put(url,headers=self.auth,json={'name':' Canteen Gate ','site':'Pune plant','factory_serial':'FS-01'})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(saved.json()['changed'],['factory_serial','name','site'])
        device=self.client.get('/api/matrix/devices',headers=self.auth).json()[0]
        self.assertEqual((device['name'],device['site'],device['factory_serial'],device['serial_no']),('Canteen Gate','Pune plant','FS-01','AABBCCDDEEFF'))
        # Unchanged values are not re-audited; MAC accepted with separators and normalised.
        self.assertEqual(self.client.put(url,headers=self.auth,json={'name':'Canteen Gate'}).json()['changed'],[])
        before=device['generation']
        mac=self.client.put(url,headers=self.auth,json={'serial_no':'00:1b:09:18:9a:ae'})
        self.assertEqual(mac.json()['serial_no'],'001B09189AAE')
        device=self.client.get('/api/matrix/devices',headers=self.auth).json()[0]
        self.assertNotEqual(device['generation'],before)
        self.assertIsNone(device['last_sequence'])
        audit=[a['action'] for a in self.client.get('/api/audit',headers=self.auth).json()]
        for action in ('matrix.name_changed','matrix.site_changed','matrix.factory_serial_changed','matrix.serial_no_changed'):
            self.assertIn(action,audit)
        for bad in ({'name':''},{'name':'x'*201},{'serial_no':'12345'},{'serial_no':'GGGGGGGGGGGG'},{'timezone':'Mars/Base'},
                    {'factory_serial':'<x>'},{'token_hash':'x'},{'address':'1.2.3.4'},{}):
            self.assertEqual(self.client.put(url,headers=self.auth,json=bad).status_code,400,bad)
        self.assertEqual(self.client.put('/api/matrix/devices/missing',headers=self.auth,json={'name':'A'}).status_code,404)
        other=self.client.post('/api/matrix/devices',headers=self.auth,json={'id':'matrix-2','name':'Two','site':'Test','model':'M',
            'firmware':'F','serial_no':'112233445566','device_type':8,'address':'192.168.5.81'})
        self.assertEqual(other.status_code,201)
        self.assertEqual(self.client.put('/api/matrix/devices/matrix-2',headers=self.auth,json={'serial_no':'001B09189AAE'}).status_code,409)

    def test_factory_serial_is_operator_entered_audited_and_validated(self):
        self.matrix()
        url='/api/matrix/devices/matrix-1/factory-serial'
        self.assertEqual(self.client.put(url,json={'factory_serial':'X'}).status_code,401)
        device=self.client.get('/api/matrix/devices',headers=self.auth).json()[0]
        self.assertEqual(device['factory_serial'],'')
        saved=self.client.put(url,headers=self.auth,json={'factory_serial':'  ARGOF-2025/0042 '})
        self.assertEqual(saved.status_code,200)
        self.assertEqual(saved.json(),{'factory_serial':'ARGOF-2025/0042'})
        device=self.client.get('/api/matrix/devices',headers=self.auth).json()[0]
        self.assertEqual(device['factory_serial'],'ARGOF-2025/0042')
        self.assertEqual(device['serial_no'],'AABBCCDDEEFF')
        for bad in ('<script>','x'*65,'-leading',123,None):
            self.assertEqual(self.client.put(url,headers=self.auth,json={'factory_serial':bad}).status_code,400,bad)
        self.assertEqual(self.client.put(url,headers=self.auth,json={'factory_serial':'A','serial_no':'B'}).status_code,400)
        self.assertEqual(self.client.put('/api/matrix/devices/missing/factory-serial',headers=self.auth,json={'factory_serial':'A'}).status_code,404)
        self.assertEqual(self.client.put(url,headers=self.auth,json={'factory_serial':''}).json(),{'factory_serial':''})

    def test_management_auth_validation_and_version_conflicts(self):
        self.assertEqual(self.client.get('/api/employees').status_code,401)
        e = self.client.post('/api/employees',headers=self.auth,json={'id':'E1','name':'Test','site':'Test'})
        self.assertEqual(e.status_code,201)
        self.assertEqual(self.client.get('/api/employees/E1').status_code,401)
        self.assertEqual(self.client.get('/api/employees/E1',headers=self.auth).json()['name'],'Test')
        self.assertEqual(self.client.get('/api/employees/missing',headers=self.auth).status_code,404)
        for path in ('/employees','/employees/new','/employees/E1/edit','/terminals','/enrolment','/punches'):
            self.assertEqual(self.client.get(path).status_code,200)
        duplicate = self.client.post('/api/employees',headers=self.auth,json={'id':'E1','name':'Test','site':'Test'})
        self.assertEqual(duplicate.status_code,409)
        updated = self.client.put('/api/employees/E1',headers=self.auth,json={'name':'Changed','site':'Test','version':1})
        self.assertEqual(updated.json()['version'],2)
        stale = self.client.put('/api/employees/E1',headers=self.auth,json={'name':'Stale','site':'Test','version':1})
        self.assertEqual(stale.status_code,409)
        self.assertEqual(self.client.get('/api/employees?limit=99999',headers=self.auth).status_code,400)
        self.assertEqual(self.client.post('/api/employees',headers=self.auth,json={
            'id':'E2','name':'Test','site':'Test','template':'must-not-persist'}).status_code,400)

    def test_owner_deletes_test_employee_and_terminal_ids_are_retired(self):
        import base64
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        token=self.matrix()
        self.client.post('/api/employees',headers=self.auth,json={'id':'T1','name':'Test Person','site':'Test'})
        self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,json={'employee_id':'T1','terminal_user_id':'T001','reference_id':123})
        self.client.put('/api/matrix/devices/matrix-1/commands',headers=self.auth,json={'enabled':True})
        auth={'Authorization':'Basic '+base64.b64encode(('matrix-1:'+token).encode()).decode()}
        identity={'device-type':'8','serial-no':'AABBCCDDEEFF'}
        with TestClient(create_device_app(),client=('192.168.5.80',12345)) as device:
            self.client.post('/api/operations',headers=self.auth,json={'device_id':'matrix-1','employee_id':'T1','kind':'user_sync'})
            check=self.client.get('/api/employees/T1/delete-check',headers=self.auth).json()
            self.assertIn('still running',check['blocked'])
            self.assertEqual(self.client.post('/api/employees/T1/delete',headers=self.auth,json={'confirm':'T1'}).status_code,409)
            device.get('/matrix/push/getconfig',params=identity,headers=auth)
            device.get('/matrix/push/updateconfig',params={**identity,'config-id':'10','status':'1'},headers=auth)
            event={**identity,'seq-no':'1','evt_id':'101','date-yyyy':'2026','date-mm':'12','date-dd':'1',
                   'time-hh':'3','time-mm':'0','time-ss':'0','field-1':'123','field-3':'1','field-5':'T001'}
            self.assertIn('<status>1</status>',device.get('/matrix/push/setevent',params=event,headers=auth).text)
        self.assertEqual(self.client.get('/api/punches',headers=self.auth).json()[0]['omnis_employee_id'],'T1')
        check=self.client.get('/api/employees/T1/delete-check',headers=self.auth).json()
        self.assertIsNone(check['blocked'])
        self.assertEqual((len(check['terminals']),check['punches'],check['operations']),(1,1,1))
        self.assertEqual(self.client.post('/api/employees/T1/delete',headers=self.auth,json={'confirm':'t1'}).status_code,400)
        done=self.client.post('/api/employees/T1/delete',headers=self.auth,json={'confirm':'T1'})
        self.assertEqual(done.status_code,200,done.text)
        self.assertEqual(done.json()['punches_unlinked'],1)
        self.assertEqual(self.client.get('/api/employees/T1',headers=self.auth).status_code,404)
        self.assertEqual(self.client.get('/api/employees/T1/delete-check',headers=self.auth).status_code,404)
        punches=self.client.get('/api/punches',headers=self.auth).json()
        self.assertEqual(len(punches),1)  # punch records are never deleted
        self.assertIsNone(punches[0]['omnis_employee_id'])
        # The deleted person is still on the physical terminal: their IDs must never go to someone else.
        self.client.post('/api/employees',headers=self.auth,json={'id':'N2','name':'New Person','site':'Test'})
        for ids in ({'terminal_user_id':'T001','reference_id':500},{'terminal_user_id':'X9','reference_id':123}):
            reuse=self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,json={'employee_id':'N2',**ids})
            self.assertEqual(reuse.status_code,409); self.assertIn('Test Person',reuse.json()['error'])
        # Same employee ID created again gets fresh identifiers.
        self.client.post('/api/employees',headers=self.auth,json={'id':'T001','name':'Other','site':'Test'})
        suggestion=self.client.get('/api/matrix/devices/matrix-1/assignment-suggestion',headers=self.auth,params={'employee_id':'T001'}).json()
        self.assertNotEqual(suggestion['terminal_user_id'],'T001'); self.assertNotEqual(suggestion['reference_id'],123)
        audit=[r for r in self.client.get('/api/audit',headers=self.auth).json() if r['action']=='employee.deleted']
        self.assertIn('punches now unlinked: 1',audit[0]['detail'])

    def test_face_copy_push_route_stores_encrypted_photo(self):
        import base64, json, secrets
        from pathlib import Path
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        tokens={'matrix-1':self.matrix()}
        tokens['matrix-2']=self.client.post('/api/matrix/devices',headers=self.auth,json={
            'id':'matrix-2','name':'LC 2','site':'Test','model':'COSEC ARGO FACE200T','firmware':'V01R26.02',
            'serial_no':'001B09189A82','device_type':8,'address':'192.168.4.129'}).json()['token']
        serials={'matrix-1':'AABBCCDDEEFF','matrix-2':'001B09189A82'}
        self.client.post('/api/employees',headers=self.auth,json={'id':'E1','name':'Test Person','site':'Test'})
        url='/api/face-copies'; body={'employee_id':'E1','source_device_id':'matrix-1','target_device_id':'matrix-2'}
        self.assertEqual(self.client.post(url,json=body).status_code,401)
        self.assertEqual(self.client.post(url,headers=self.auth,json={**body,'target_device_id':'matrix-1'}).status_code,400)
        self.assertEqual(self.client.post(url,headers=self.auth,json={**body,'cred_type':9}).status_code,400)
        self.assertEqual(self.client.post(url,headers=self.auth,json={**body,'extra':1}).status_code,400)
        for device_id,ref in (('matrix-1',123),('matrix-2',124)):
            self.client.post(f'/api/matrix/devices/{device_id}/assignments',headers=self.auth,
                json={'employee_id':'E1','terminal_user_id':'T001','reference_id':ref})
            self.client.put(f'/api/matrix/devices/{device_id}/commands',headers=self.auth,json={'enabled':True})
        self.assertEqual(self.client.post(url,headers=self.auth,json=body).status_code,409)  # user not on terminals yet
        def wire(device_id):
            auth={'Authorization':'Basic '+base64.b64encode(f'{device_id}:{tokens[device_id]}'.encode()).decode()}
            identity={'device-type':'8','serial-no':serials[device_id]}
            return auth,identity
        photo=b'\xff\xd8\xff\xe0'+b'SYNTHETIC_FACE_PHOTO_'+b'Q'*1500
        encoded=base64.b64encode(photo).decode()
        with TestClient(create_device_app(),client=('192.168.5.80',12345)) as device:
            for device_id in ('matrix-1','matrix-2'):
                auth,identity=wire(device_id)
                self.client.post('/api/operations',headers=self.auth,json={'device_id':device_id,'employee_id':'E1','kind':'user_sync'})
                device.get('/matrix/push/getconfig',params=identity,headers=auth)
                device.get('/matrix/push/updateconfig',params={**identity,'config-id':'10','status':'1'},headers=auth)
            self.assertEqual(self.client.post(url,headers=self.auth,json={**body,'use_library':True}).status_code,409)  # nothing stored yet
            started=self.client.post(url,headers=self.auth,json=body)
            self.assertEqual(started.status_code,201,started.text)
            self.assertEqual((started.json()['read_route'],started.json()['write_route']),('push','push'))
            self.assertEqual(self.client.post(url,headers=self.auth,json=body).status_code,409)  # already running
            auth1,id1=wire('matrix-1'); auth2,id2=wire('matrix-2')
            self.assertIn('<cmd-avlbl>1</cmd-avlbl>',device.get('/matrix/push/poll',params=id1,headers=auth1).text)
            read=device.get('/matrix/push/getcmd',params=id1,headers=auth1).text
            for tag in ('<cmd-id>3</cmd-id>','<cred-type>4</cred-type>','<format>1</format>','<user-id>T001</user-id>'):
                self.assertIn(tag,read)
            reply=(f'<update-cmd><device-type>8</device-type><serial-no>{serials["matrix-1"]}</serial-no><cmd-id>3</cmd-id>'
                   f'<status>1</status><user-id>T001</user-id><face-no>1</face-no><new-field>x</new-field><data><data-1>{encoded}</data-1></data></update-cmd>').encode()  # real ARGO FACE nesting
            ack=device.post('/matrix/push/updatecmd',content=reply,headers={**auth1,'Content-Type':'application/xml'})
            self.assertIn('<status>1</status>',ack.text)
            copy=self.client.get(url,headers=self.auth,params={'employee_id':'E1'}).json()[0]
            self.assertEqual(copy['state'],'writing'); self.assertEqual(copy['target_name'],'LC 2')
            library=self.client.get('/api/face-library',headers=self.auth,params={'employee_id':'E1'}).json()
            self.assertEqual(len(library),1); self.assertEqual(library[0]['size'],len(photo)); self.assertNotIn('sealed',library[0])
            self.assertIn('<cmd-avlbl>1</cmd-avlbl>',device.get('/matrix/push/poll',params=id2,headers=auth2).text)
            write=device.get('/matrix/push/getcmd',params=id2,headers=auth2).text
            for tag in ('<cmd-id>4</cmd-id>',f'<data-1>{encoded}</data-1>','<face-no>1</face-no>','<cred-type>4</cred-type>','<format>1</format>'):
                self.assertIn(tag,write)
            self.assertNotIn('library',write)
            done=device.get('/matrix/push/updatecmd',params={**id2,'cmd-id':'4','status':'1','user-id':'T001'},headers=auth2)
            self.assertIn('<status>1</status>',done.text)
            copy=self.client.get(url,headers=self.auth,params={'employee_id':'E1'}).json()[0]
            self.assertEqual((copy['state'],copy['result']),('succeeded','Face copied'))
            terminals=self.client.get('/api/employees',headers=self.auth).json()['items'][0]['terminals']
            self.assertEqual({t['device_id']:t['enrolled'] for t in terminals},{'matrix-1':[],'matrix-2':['face']})
            for text in (self.client.get('/api/operations',headers=self.auth).text,self.client.get(url,headers=self.auth,params={'employee_id':'E1'}).text,
                         self.client.get('/api/face-library',headers=self.auth,params={'employee_id':'E1'}).text):
                self.assertNotIn('SYNTHETIC_FACE_PHOTO',text); self.assertNotIn(encoded[:40],text)
            database=Path(self.temp.name)/'test.db'
            if database.exists():
                raw=database.read_bytes(); self.assertNotIn(b'SYNTHETIC_FACE_PHOTO',raw); self.assertNotIn(encoded[:40].encode(),raw)
            # A refused/empty read fails the copy without queueing anything on the target.
            self.assertEqual(self.client.post(url,headers=self.auth,json=body).status_code,201)
            device.get('/matrix/push/getcmd',params=id1,headers=auth1)
            device.get('/matrix/push/updatecmd',params={**id1,'cmd-id':'3','status':'1','user-id':'T001'},headers=auth1)
            copy=self.client.get(url,headers=self.auth,params={'employee_id':'E1'}).json()[0]
            self.assertEqual(copy['state'],'failed'); self.assertIn('no face data (cred-type 4)',copy['result'])
            self.assertIn('<cmd-avlbl>0</cmd-avlbl>',device.get('/matrix/push/poll',params=id2,headers=auth2).text)
            # Copy from the library: no read, exactly one stored photo goes straight to the target,
            # preferring one not captured on the target itself.
            from attendance.store import Store as _Store, now as _now
            _s=_Store(os.environ['DATABASE_URL'].removeprefix('sqlite:///'))
            with _s.connect() as db:
                _s._library_add(db,'E1','matrix-2',[b'\xff\xd8\xff\xe1'+b'TARGET_OWN_PHOTO'+b'R'*900],_now())
            if _s.pool: _s.pool.close()
            started=self.client.post(url,headers=self.auth,json={'employee_id':'E1','target_device_id':'matrix-2','use_library':True})
            self.assertEqual(started.status_code,201,started.text); self.assertEqual(started.json()['state'],'writing')
            sent=device.get('/matrix/push/getcmd',params=id2,headers=auth2).text
            self.assertIn(f'<data-1>{encoded}</data-1>',sent); self.assertNotIn('<data-2>',sent); self.assertIn('<face-no>1</face-no>',sent)
            device.get('/matrix/push/updatecmd',params={**id2,'cmd-id':'4','status':'1','user-id':'T001'},headers=auth2)
            # Remove the face from matrix-2 over PUSH (cmd 2, cred-type 4): profile shows it gone after the ACK.
            removal=self.client.post('/api/face-removals',headers=self.auth,json={'employee_id':'E1','device_id':'matrix-2'})
            self.assertEqual(removal.status_code,200,removal.text); self.assertEqual(removal.json()['route'],'push')
            cmd=device.get('/matrix/push/getcmd',params=id2,headers=auth2).text
            for tag in ('<cmd-id>2</cmd-id>','<cred-type>4</cred-type>','<user-id>T001</user-id>'):
                self.assertIn(tag,cmd)
            self.assertIn('<status>1</status>',device.get('/matrix/push/updatecmd',params={**id2,'cmd-id':'2','status':'1','user-id':'T001'},headers=auth2).text)
            terminals=self.client.get('/api/employees',headers=self.auth).json()['items'][0]['terminals']
            self.assertEqual({t['device_id']:t['enrolled'] for t in terminals}['matrix-2'],[])
            self.assertEqual(self.client.post('/api/face-removals',headers=self.auth,json={'employee_id':'E1','device_id':'matrix-2','x':1}).status_code,400)
            # Stored-face write (no face_copies row): data in the queued parameters is sent once, then stripped.
            from attendance.store import Store, now
            store=Store(os.environ['DATABASE_URL'].removeprefix('sqlite:///'))
            op_id=secrets.token_hex(16); moment=now()
            with store.connect() as db:
                version=db.execute('SELECT device_version AS v FROM employees WHERE id=?',('E1',)).fetchone()['v']
                db.execute('INSERT INTO device_operations(id,device_id,employee_id,kind,state,parameters,employee_version,created_at,updated_at) '
                           'VALUES(?,?,?,?,?,?,?,?,?)',(op_id,'matrix-2','E1','face_write','queued',
                           json.dumps({'cmd-id':4,'user-id':'T001','cred-type':6,'face-no':1,'data-1':'STORED_FACE_'+'Z'*50}),version,moment,moment))
            stored=device.get('/matrix/push/getcmd',params=id2,headers=auth2).text
            self.assertIn('<data-1>STORED_FACE_',stored); self.assertIn('<cmd-id>4</cmd-id>',stored)
            with store.connect() as db:
                self.assertNotIn('STORED_FACE_',db.execute('SELECT parameters FROM device_operations WHERE id=?',(op_id,)).fetchone()['parameters'])
            done=device.get('/matrix/push/updatecmd',params={**id2,'cmd-id':'4','status':'1','user-id':'T001'},headers=auth2)
            self.assertIn('<status>1</status>',done.text)
            if store.pool: store.pool.close()
        # Deleting the stored faces (DPDP erasure) is audited and leaves nothing behind.
        photo_id=self.client.get('/api/face-library',headers=self.auth,params={'employee_id':'E1'}).json()[0]['id']
        self.assertEqual(self.client.delete(f'/api/face-library/{photo_id}',headers=self.auth,params={'employee_id':'E2'}).status_code,404)
        self.assertEqual(self.client.delete(f'/api/face-library/{photo_id}',headers=self.auth,params={'employee_id':'E1'}).json(),{'deleted':1})
        self.assertEqual(self.client.delete('/api/face-library',headers=self.auth,params={'employee_id':'E1'}).json(),{'deleted':1})
        self.assertEqual(self.client.get('/api/face-library',headers=self.auth,params={'employee_id':'E1'}).json(),[])

    def test_face_copy_device_api_route(self):
        from unittest.mock import patch as mock_patch
        from attendance import faces
        self.matrix()
        self.client.post('/api/matrix/devices',headers=self.auth,json={
            'id':'matrix-2','name':'LC 2','site':'Test','model':'COSEC ARGO FACE200T','firmware':'V01R26.02',
            'serial_no':'001B09189A82','device_type':8,'address':'192.168.4.129'})
        self.client.post('/api/employees',headers=self.auth,json={'id':'E1','name':'Test Person','site':'Test'})
        api='/api/matrix/devices/matrix-2/device-api'
        self.assertEqual(self.client.get(api,headers=self.auth).json(),{'configured':False})
        for bad in ({'address':'172.18.0.5','password':'x'},{'address':'192.168.10.2','password':'x'},{'address':'10.1.2.3','password':'x'},{'address':'8.8.8.8','password':'x'},{'address':'127.0.0.1','password':'x'},{'address':'192.168.4.177'},
                    {'address':'192.168.4.177','password':'x','extra':1},{'address':'not-an-ip','password':'x'}):
            self.assertEqual(self.client.put(api,headers=self.auth,json=bad).status_code,400,bad)
        saved=self.client.put(api,headers=self.auth,json={'address':'192.168.4.177','password':'S3cret-pass'})
        self.assertEqual(saved.status_code,200,saved.text)
        shown=self.client.get(api,headers=self.auth).json()
        self.assertEqual((shown['configured'],shown['address'],shown['username']),(True,'192.168.4.177','admin'))
        self.assertNotIn('S3cret-pass',self.client.get(api,headers=self.auth).text+self.client.get('/api/audit',headers=self.auth).text)
        for device_id,ref in (('matrix-1',123),('matrix-2',124)):
            self.client.post(f'/api/matrix/devices/{device_id}/assignments',headers=self.auth,
                json={'employee_id':'E1','terminal_user_id':'T001','reference_id':ref})
            self.client.put(f'/api/matrix/devices/{device_id}/commands',headers=self.auth,json={'enabled':True})
        from attendance.store import Store
        store=Store(os.environ['DATABASE_URL'].removeprefix('sqlite:///'))
        with store.connect() as db:
            db.execute("UPDATE employee_devices SET sync_state='succeeded' WHERE employee_id='E1'")
        photo=b'\xff\xd8\xff\xe0'+b'DIRECT_PHOTO'+b'P'*900
        calls={'set':[], 'count':[0]}
        def photos(self_api,user): return [photo]
        def add_photo(self_api,user,jpeg): calls['set'].append((self_api.base,user,len(jpeg))); calls['count'][0]+=1; return 0
        def template_count(self_api,user): return calls['count'][0]
        with mock_patch.object(faces.DeviceAPI,'photos',photos), mock_patch.object(faces.DeviceAPI,'add_photo',add_photo), \
             mock_patch.object(faces.DeviceAPI,'template_count',template_count), mock_patch.object(faces.time,'sleep',lambda s: None):
            # Source over PUSH is matrix-1 (no Device API); use the library path after a direct read from matrix-2 -> matrix-1 is PUSH write.
            started=self.client.post('/api/face-copies',headers=self.auth,json={'employee_id':'E1','source_device_id':'matrix-2','target_device_id':'matrix-1'})
            self.assertEqual(started.status_code,201,started.text)
            self.assertEqual((started.json()['read_route'],started.json()['write_route']),('direct','push'))
            store.run_direct_face_steps()
            copy=self.client.get('/api/face-copies',headers=self.auth,params={'employee_id':'E1'}).json()[0]
            self.assertEqual(copy['state'],'writing')
            self.assertEqual(len(self.client.get('/api/face-library',headers=self.auth,params={'employee_id':'E1'}).json()),1)
            with store.connect() as db:
                db.execute("UPDATE device_operations SET state='cancelled' WHERE kind='face_write' AND state='queued'")
                db.execute("UPDATE face_copies SET state='failed' WHERE state='writing'")
            # Library -> matrix-2 over the Device API: the terminal builds its template from the photo.
            started=self.client.post('/api/face-copies',headers=self.auth,json={'employee_id':'E1','target_device_id':'matrix-2','use_library':True})
            self.assertEqual(started.status_code,201,started.text); self.assertEqual(started.json()['write_route'],'direct')
            store.run_direct_face_steps()
            copy=self.client.get('/api/face-copies',headers=self.auth,params={'employee_id':'E1'}).json()[0]
            self.assertEqual(copy['state'],'succeeded',copy['result'])
            self.assertEqual(calls['set'],[('http://192.168.4.177','T001',len(photo))])
            terminals=self.client.get('/api/employees',headers=self.auth).json()['items'][0]['terminals']
            self.assertIn('face',{t['device_id']:t['enrolled'] for t in terminals}['matrix-2'])
            # A refused write is reported, not retried.
            def refuse(self_api,user,jpeg): return 6
            with mock_patch.object(faces.DeviceAPI,'add_photo',refuse):
                self.client.post('/api/face-copies',headers=self.auth,json={'employee_id':'E1','target_device_id':'matrix-2','use_library':True})
                store.run_direct_face_steps()
            copy=self.client.get('/api/face-copies',headers=self.auth,params={'employee_id':'E1'}).json()[0]
            self.assertEqual(copy['state'],'failed'); self.assertIn('response 6',copy['result'])
            # Direct removal: delete, then wait until the terminal reports no faces.
            state={'n':2}
            def delete_faces(self_api,user): state['n']=0; return 0
            def count(self_api,user): return state['n']
            with mock_patch.object(faces.DeviceAPI,'delete_faces',delete_faces), mock_patch.object(faces.DeviceAPI,'template_count',count):
                removed=self.client.post('/api/face-removals',headers=self.auth,json={'employee_id':'E1','device_id':'matrix-2'})
            self.assertEqual(removed.json(),{'state':'succeeded','route':'direct'})
            terminals=self.client.get('/api/employees',headers=self.auth).json()['items'][0]['terminals']
            self.assertNotIn('face',{t['device_id']:t['enrolled'] for t in terminals}['matrix-2'])
            with mock_patch.object(faces.DeviceAPI,'delete_faces',lambda self_api,user: 7):
                self.assertEqual(self.client.post('/api/face-removals',headers=self.auth,json={'employee_id':'E1','device_id':'matrix-2'}).status_code,409)
        # Deleting the employee removes their stored faces.
        self.assertEqual(self.client.post('/api/employees/E1/delete',headers=self.auth,json={'confirm':'E1'}).status_code,200)
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) AS n FROM face_library').fetchone()['n'],0)
        if store.pool: store.pool.close()

    def test_matrix_wire_auth_xml_enrollment_and_biometric_discard(self):
        import base64
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        token=self.matrix()
        self.client.post('/api/employees',headers=self.auth,json={'id':'E1','name':'Test Person','site':'Test'})
        self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,
            json={'employee_id':'E1','terminal_user_id':'T001','reference_id':123})
        self.client.put('/api/matrix/devices/matrix-1/commands',headers=self.auth,json={'enabled':True})
        auth={'Authorization':'Basic '+base64.b64encode(('matrix-1:'+token).encode()).decode()}
        identity={'device-type':'8','serial-no':'AABBCCDDEEFF'}
        with TestClient(create_device_app(),client=('192.168.5.80',12345)) as device:
            self.assertEqual(device.get('/api/employees',headers=self.auth).status_code,404)
            self.assertEqual(device.get('/employees/E1/edit').status_code,404)
            self.assertEqual(device.get('/').status_code,404)
            self.assertEqual(device.get('/matrix/push/login',params=identity).status_code,401)
            login=device.get('/matrix/push/login',params=identity,headers=auth)
            self.assertIn('format=1',login.text)
            post_login=device.post('/matrix/push/login',data=identity,headers=auth)
            self.assertIn('format=1',post_login.text)
            duplicate=device.post('/matrix/push/login',params=identity,data=identity,headers=auth)
            self.assertEqual(duplicate.status_code,400)
            self.client.post('/api/operations',headers=self.auth,json={'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'})
            response=device.get('/matrix/push/getconfig',params=identity,headers=auth)
            self.assertIn('<name>Test Person</name>',response.text)
            response=device.get('/matrix/push/updateconfig',params={**identity,'config-id':'10','status':'1'},headers=auth)
            self.assertIn('<status>1</status>',response.text)
            self.client.post('/api/operations',headers=self.auth,json={'device_id':'matrix-1','employee_id':'E1','kind':'enroll_face'})
            self.assertIn('<cred-type>6</cred-type>',device.get('/matrix/push/getcmd',params=identity,headers=auth).text)
            # Synthetic placeholder represents an unsolicited device image. It must never be retained.
            data=b'<update-cmd><device-type>8</device-type><serial-no>AABBCCDDEEFF</serial-no><cmd-id>1</cmd-id><status>1</status><face-no>1</face-no><data><data-1>SYNTHETIC_BIOMETRIC_MARKER</data-1></data></update-cmd>'
            ack=device.post('/matrix/push/updatecmd',content=data,headers={**auth,'Content-Type':'application/xml'})
            self.assertIn('<status>1</status>',ack.text)
            self.assertNotIn('SYNTHETIC_BIOMETRIC_MARKER',self.client.get('/api/operations',headers=self.auth).text)
            from pathlib import Path
            database=Path(self.temp.name)/'test.db'
            if database.exists():
                self.assertNotIn(b'SYNTHETIC_BIOMETRIC_MARKER',database.read_bytes())
            malicious=b'<!DOCTYPE x [<!ENTITY a "bad">]><api></api>'
            self.assertEqual(device.post('/matrix/push/updatecmd',params=identity,headers=auth,content=malicious).status_code,400)
            # Security review 2026-12-11: the same DTD in UTF-16 slipped past the byte check and expanded entities.
            bomb='<!DOCTYPE r [<!ENTITY a "'+'A'*2000+'">]><api><x>'+'&a;'*200+'</x></api>'
            for body in (bomb.encode('utf-16-le'),bomb.encode('utf-16'),b'<?xml version="1.0" encoding="utf-16"?><api></api>',
                         b'<api>'+b'<a/>'*200+b'</api>',b'<api><a><b><c><d><e/></d></c></b></a></api>',b'<api><?pi x?></api>'):
                self.assertEqual(device.post('/matrix/push/updatecmd',params=identity,headers=auth,content=body).status_code,400)
            event={**identity,'seq-no':'1','evt_id':'101','date-yyyy':'2025','date-mm':'10','date-dd':'30',
                'time-hh':'3','time-mm':'0','time-ss':'0','field-1':'123','field-3':'1','field-5':'T001'}
            self.assertIn('<status>1</status>',device.get('/matrix/push/setevent',params=event,headers=auth).text)
            self.assertIn('<status>1</status>',device.post('/matrix/push/setevent',data=event,headers=auth).text)
            self.assertIn('<status>1</status>',device.get('/matrix/push/setevent',params=event,headers=auth).text)
            self.assertIn('<status>0</status>',device.get('/matrix/push/setevent',params={**event,'field-5':'WRONG'},headers=auth).text)
            self.assertEqual(len(self.client.get('/api/punches',headers=self.auth).json()),1)
        # Correct password from outside the trusted LAN networks must not authenticate.
        with TestClient(create_device_app(),client=('192.168.9.81',12345)) as other:
            self.assertEqual(other.get('/matrix/push/login',params=identity,headers=auth).status_code,401)

    def test_hrms_punch_feed(self):
        """docs/HRMS_FEED.md: read-only JSON feed, freeze-on-match, window by IST punch date."""
        import base64
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        token = self.matrix()
        for emp in ('PMI-0001', 'PMI-0002', 'PMI-0003'):
            self.client.post('/api/employees', headers=self.auth, json={'id': emp, 'name': 'Person ' + emp, 'site': 'Test'})
        self.client.post('/api/matrix/devices/matrix-1/assignments', headers=self.auth,
                         json={'employee_id': 'PMI-0001', 'terminal_user_id': 'T001', 'reference_id': 123})
        dev_auth = {'Authorization': 'Basic ' + base64.b64encode(f'matrix-1:{token}'.encode()).decode()}
        identity = {'device-type': '8', 'serial-no': 'AABBCCDDEEFF'}
        def punch(device, seq, day, hh, mm, ss, reference, user=''):
            event = {**identity, 'seq-no': str(seq), 'evt_id': '101', 'date-yyyy': '2026', 'date-mm': '12', 'date-dd': str(day),
                     'time-hh': str(hh), 'time-mm': str(mm), 'time-ss': str(ss), 'field-1': str(reference), 'field-3': '1'}
            if user:
                event['field-5'] = user
            self.assertIn('<status>1</status>', device.get('/matrix/push/setevent', params=event, headers=dev_auth).text)
        app = self.client.app
        hrms = TestClient(app, client=('192.168.0.215', 40000))
        other = TestClient(app, client=('192.168.0.99', 40000))
        def basic(password, user='peoplepro'):
            return {'Authorization': 'Basic ' + base64.b64encode(f'{user}:{password}'.encode()).decode()}
        with TestClient(create_device_app(), client=('192.168.5.80', 12345)) as device:
            device.get('/matrix/push/login', params=identity, headers=dev_auth)
            punch(device, 1, 10, 23, 59, 59, 123, 'T001')   # last second of 10 Dec IST
            punch(device, 2, 11, 0, 0, 0, 123, 'T001')      # first second of 11 Dec IST
            punch(device, 3, 11, 9, 0, 0, 555)              # terminal user nobody is assigned to
            # No feed login yet: nothing is served, and portal credentials do not open the feed.
            self.assertEqual(hrms.get('/hrms/ping').status_code, 401)
            self.assertEqual(hrms.get('/hrms/punches?from=2026-12-10&to=2026-12-11', headers=self.auth).status_code, 401)
            self.assertEqual(self.client.post('/api/hrms-feed/password', headers=self.auth, json={'allowed_networks': '0.0.0.0/0'}).status_code, 400)
            self.assertEqual(self.client.post('/api/hrms-feed/password', headers=self.auth, json={}).status_code, 400)
            issued = self.client.post('/api/hrms-feed/password', headers=self.auth, json={'allowed_networks': '192.168.0.215'}).json()
            self.assertEqual((issued['username'], len(issued['password']) >= 40), ('peoplepro', True))
            ok = basic(issued['password'])
            status = self.client.get('/api/hrms-feed', headers=self.auth).json()
            self.assertEqual((status['configured'], status['enabled'], status['waiting_for_employee']), (True, True, 3))
            self.assertNotIn(issued['password'], self.client.get('/api/hrms-feed', headers=self.auth).text)
            self.assertNotIn('token_hash', status)
            self.assertEqual(hrms.get('/hrms/ping', headers=ok).json(), {'ok': True})
            self.assertEqual(other.get('/hrms/ping', headers=ok).status_code, 401)            # right password, wrong address
            self.assertEqual(hrms.get('/hrms/ping', headers=basic('wrong')).status_code, 401)
            self.assertEqual(hrms.get('/hrms/ping', headers=basic(issued['password'], 'admin')).status_code, 401)
            self.assertEqual(hrms.get('/api/employees', headers=ok).status_code, 401)        # the feed login opens nothing else
            self.assertEqual(hrms.get('/api/auth/me', headers=ok).status_code, 401)
            # Window is inclusive IST dates on punch time.
            day10 = hrms.get('/hrms/punches?from=2026-12-10&to=2026-12-10', headers=ok).json()
            self.assertEqual([(p['emp_id'], p['punch_time'], p['terminal_id'], p['terminal_name']) for p in day10['punches']],
                             [('PMI-0001', '2026-12-10T23:59:59+05:30', 'matrix-1', 'Pilot')])
            self.assertEqual((day10['next_index'], day10['withheld']), (None, 0))
            self.assertTrue(day10['generated_at'].endswith('+05:30') and day10['punches'][0]['received_at'].endswith('+05:30'))
            day11 = hrms.get('/hrms/punches?from=2026-12-11&to=2026-12-11', headers=ok).json()
            self.assertEqual(([p['punch_time'] for p in day11['punches']], day11['withheld']), (['2026-12-11T00:00:00+05:30'], 1))
            # Paging inside one reply set.
            page = hrms.get('/hrms/punches?from=2026-12-10&to=2026-12-11&limit=1', headers=ok).json()
            self.assertEqual((len(page['punches']), page['next_index']), (1, page['punches'][0]['index']))
            rest = hrms.get(f"/hrms/punches?from=2026-12-10&to=2026-12-11&limit=1&after_index={page['next_index']}", headers=ok).json()
            self.assertEqual((len(rest['punches']), rest['next_index']), (1, None))
            # The withheld punch appears, under its own punch time, once its terminal user gets an employee.
            self.client.post('/api/matrix/devices/matrix-1/assignments', headers=self.auth,
                             json={'employee_id': 'PMI-0002', 'terminal_user_id': 'T002', 'reference_id': 555})
            both = hrms.get('/hrms/punches?from=2026-12-11&to=2026-12-11', headers=ok).json()
            self.assertEqual(([(p['emp_id'], p['punch_time']) for p in both['punches']], both['withheld']),
                             ([('PMI-0001', '2026-12-11T00:00:00+05:30'), ('PMI-0002', '2026-12-11T09:00:00+05:30')], 0))
            # Freeze-on-match: re-pointing a terminal user later never changes a punch that already has its employee.
            store = app.state.holder['store']
            with store.connect() as db:
                db.execute("UPDATE employee_devices SET employee_id='PMI-0003' WHERE device_id='matrix-1' AND terminal_user_id='T001'")
            punch(device, 4, 11, 18, 0, 0, 123, 'T001')
            after = hrms.get('/hrms/punches?from=2026-12-10&to=2026-12-11', headers=ok).json()
            self.assertEqual([(p['emp_id'], p['punch_time'][11:19]) for p in after['punches']],
                             [('PMI-0001', '23:59:59'), ('PMI-0001', '00:00:00'), ('PMI-0002', '09:00:00'), ('PMI-0003', '18:00:00')])
        # Bad requests are 400 with a reason, never a 200.
        for bad in ('', '?from=2026-12-10', '?from=10-12-2026&to=2026-12-11', '?from=2026-12-11&to=2026-12-10', '?from=2025-01-01&to=2026-12-11',
                    '?from=2026-12-10&to=2026-12-11&limit=0', '?from=2026-12-10&to=2026-12-11&limit=abc', '?from=2026-12-10&to=2026-12-11&x=1',
                    '?from=2026-02-30&to=2026-12-11', '?from=2026-12-10&to=2026-12-11&to=2026-12-12'):
            response = hrms.get('/hrms/punches' + bad, headers=ok)
            self.assertEqual((response.status_code, 'error' in response.json()), (400, True), bad)
        # Every read is audited; replacing the password kills the old one; disabling and removing close the feed.
        audit = [r for r in self.client.get('/api/audit', headers=self.auth).json() if r['action'] == 'hrms_feed.read']
        self.assertTrue(audit and audit[0]['actor'] == 'hrms-feed' and 'source=192.168.0.215' in audit[0]['detail'])
        new = self.client.post('/api/hrms-feed/password', headers=self.auth, json={'allowed_networks': '192.168.0.215, 192.168.0.136'}).json()
        self.assertEqual(hrms.get('/hrms/ping', headers=ok).status_code, 401)
        ok = basic(new['password'])
        self.assertEqual(hrms.get('/hrms/ping', headers=ok).status_code, 200)
        self.assertEqual(self.client.put('/api/hrms-feed', headers=self.auth, json={'enabled': False}).json()['enabled'], False)
        self.assertEqual(hrms.get('/hrms/ping', headers=ok).status_code, 401)
        self.client.put('/api/hrms-feed', headers=self.auth, json={'enabled': True})
        self.assertEqual(hrms.get('/hrms/ping', headers=ok).status_code, 200)
        # Guessing locks the guessing address out.
        codes = [other.get('/hrms/ping', headers=basic(f'guess-{i}')).status_code for i in range(22)]
        self.assertEqual((codes[0], codes[-1]), (401, 429))
        self.assertEqual(self.client.delete('/api/hrms-feed', headers=self.auth).json(), {'configured': False})
        self.assertEqual(hrms.get('/hrms/ping', headers=ok).status_code, 401)

    def test_offline_internet_reconnect_and_review_import(self):
        import base64
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        token=self.matrix()
        self.assertEqual(self.client.get('/api/offline-registrations').status_code,401)
        self.assertEqual(self.client.get('/offline-registrations').status_code,200)
        self.client.put('/api/matrix/devices/matrix-1/commands',headers=self.auth,json={'enabled':True})
        result=self.client.put('/api/matrix/devices/matrix-1/offline-registration',headers=self.auth,json={'enabled':True})
        self.assertEqual(result.status_code,200)
        self.client.put('/api/matrix/devices/matrix-1/connection',headers=self.auth,json={'connection_mode':'internet'})
        auth={'Authorization':'Basic '+base64.b64encode(('matrix-1:'+token).encode()).decode()}
        identity={'device-type':'8','serial-no':'AABBCCDDEEFF'}
        with TestClient(create_device_app(),base_url='https://omnis.test',client=('203.0.113.10',12345)) as remote:
            self.assertIn('status=1',remote.post('/matrix/push/login',data=identity,headers=auth).text)
            self.assertIn('<config-id>4</config-id>',remote.post('/matrix/push/getconfig',data=identity,headers=auth).text)
            remote.post('/matrix/push/updateconfig',data={**identity,'config-id':'4','status':'1'},headers=auth)
        self.assertEqual(self.client.get('/api/device-settings-jobs',headers=self.auth).json()[0]['state'],'succeeded')
        paused=self.client.put('/api/matrix/devices/matrix-1/offline-test',headers=self.auth,json={'paused':True})
        self.assertEqual(paused.status_code,200)
        self.assertEqual(paused.json()['automatic_timeout_seconds'],600)
        with TestClient(create_device_app(),base_url='https://omnis.test',client=('203.0.113.10',12345)) as offline:
            response=offline.post('/matrix/push/login',data=identity,headers=auth)
            self.assertEqual(response.status_code,503)
            self.assertEqual(response.headers['retry-after'],'30')
        self.assertEqual(self.client.put('/api/matrix/devices/matrix-1/offline-registration',headers=self.auth,json={'enabled':True}).status_code,409)
        self.assertEqual(self.client.put('/api/matrix/devices/matrix-1/offline-test',headers=self.auth,json={'paused':False}).status_code,200)
        # Device buffers these events while it makes no server requests.
        buffered=[{**identity,'seq-no':str(i),'evt_id':'405' if i==1 else '101',
            'date-yyyy':'2026','date-mm':'10','date-dd':'28','time-hh':'9','time-mm':'0','time-ss':'0',
            'field-1':'77','field-3':'0','field-5':'LOCAL77'} for i in (1,2,3)]
        self.assertEqual(self.client.get('/api/offline-registrations',headers=self.auth).json()['items'],[])
        with TestClient(create_device_app(),base_url='https://omnis.test',client=('198.51.100.20',23456)) as reconnected:
            reconnected.post('/matrix/push/login',data=identity,headers=auth)
            for event in buffered:
                self.assertIn('<status>1</status>',reconnected.post('/matrix/push/setevent',data=event,headers=auth).text)
            self.assertIn('<status>1</status>',reconnected.post('/matrix/push/setevent',data=buffered[-1],headers=auth).text)
        with TestClient(create_device_app(),client=('198.51.100.20',23456)) as insecure:
            self.assertEqual(insecure.post('/matrix/push/login',data=identity,headers=auth).status_code,401)
        registration=self.client.get('/api/offline-registrations',headers=self.auth).json()['items'][0]
        self.assertEqual(registration['event_count'],3)
        self.assertEqual(len(self.client.get('/api/punches',headers=self.auth).json()),2)
        result=self.client.post('/api/offline-registrations/'+registration['id']+'/import',headers=self.auth,
            json={'action':'create','employee_id':'REMOTE77','name':'Remote Person','site':'Remote'})
        self.assertEqual(result.status_code,200)
        self.assertFalse(result.json()['device_changed'])
        assignment=self.client.get('/api/assignments?employee_id=REMOTE77',headers=self.auth).json()[0]
        self.assertEqual(assignment['terminal_user_id'],'LOCAL77')
        self.assertEqual(self.client.get('/api/operations',headers=self.auth).json(),[])

    def test_laptop_gateway_lost_ack_replay_commits_once(self):
        import base64
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        from gateway.relay import Config, create_app as gateway_app
        token=self.matrix()
        self.client.put('/api/matrix/devices/matrix-1/connection',headers=self.auth,json={'connection_mode':'internet'})
        auth={'Authorization':'Basic '+base64.b64encode(('matrix-1:'+token).encode()).decode()}
        event={'device-type':'8','serial-no':'AABBCCDDEEFF','seq-no':'1','evt_id':'101',
               'date-yyyy':'2026','date-mm':'10','date-dd':'28','time-hh':'12','time-mm':'0','time-ss':'0',
               'field-1':'77','field-3':'0','field-5':'LAPTOP77'}
        with TestClient(create_device_app(),base_url='https://omnis.parason.com',client=('10.81.0.4',1234)) as central:
            class Link:
                offline=True
                lost_ack=False
                calls=0
                def request(self,method,path,headers,body):
                    self.calls+=1
                    if self.offline: raise OSError('VPN disconnected')
                    response=central.request(method,path,headers=headers,content=body)
                    if self.lost_ack: raise OSError('Committed but reply lost')
                    return response.status_code,{'content-type':response.headers['content-type']},response.content
            link=Link()
            with TestClient(gateway_app(Config('192.168.50.1','192.168.50.2'),link),client=('192.168.50.2',1234)) as laptop:
                self.assertEqual(laptop.post('/matrix/push/setevent',headers=auth,data=event).status_code,503)
                self.assertEqual(self.client.get('/api/punches',headers=self.auth).json(),[])
                link.offline=False;link.lost_ack=True
                self.assertEqual(laptop.post('/matrix/push/setevent',headers=auth,data=event).status_code,503)
                self.assertEqual(len(self.client.get('/api/punches',headers=self.auth).json()),1)
                link.lost_ack=False
                self.assertIn('<status>1</status>',laptop.post('/matrix/push/setevent',headers=auth,data=event).text)
                self.assertEqual(len(self.client.get('/api/punches',headers=self.auth).json()),1)
                self.assertEqual(link.calls,3)


    def test_contractor_profile_roundtrip_and_device_payload(self):
        created=self.client.post('/api/employees',headers=self.auth,json={
            'id':'E-CON','name':'Worker','site':'Home','contractor_name':'Acme Services'})
        self.assertEqual(created.status_code,201)
        self.assertEqual(created.json()['contractor_name'],'Acme Services')
        updated=self.client.put('/api/employees/E-CON',headers=self.auth,json={
            'name':'Worker','site':'Home','version':1})
        self.assertEqual(updated.json()['contractor_name'],'Acme Services')
        self.assertEqual(self.client.get('/api/employees?search=Acme',headers=self.auth).json()['items'][0]['id'],'E-CON')
        self.assertEqual(self.client.put('/api/employees/E-CON',headers=self.auth,json={
            'name':'Worker','site':'Home','version':2,'contractor_name':123}).status_code,400)
        self.matrix()
        self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,
            json={'employee_id':'E-CON','terminal_user_id':'WORKER1','reference_id':77})
        self.client.put('/api/matrix/devices/matrix-1/commands',headers=self.auth,json={'enabled':True})
        self.client.post('/api/operations',headers=self.auth,json={'device_id':'matrix-1','employee_id':'E-CON','kind':'user_sync'})
        from attendance.store import Store
        import os,json
        db=Store(os.environ['DATABASE_URL'].removeprefix('sqlite:///'))
        try:
            with db.connect() as connection:
                parameters=json.loads(connection.execute('SELECT parameters FROM device_operations').fetchone()[0])
            self.assertEqual(set(parameters),{'user-id','config-id','ref-user-id','name','user-active','enable-fr'})
            self.assertEqual(parameters['name'],'Worker')
            self.assertNotIn('contractor_name',parameters)
        finally:
            if db.pool:db.pool.close()

    def test_employee_and_report_filters_by_group_and_site(self):
        import base64
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        token=self.matrix()
        for key,name,sites,group in [('W1','Worker North',['North'],'worker'),('S1','Staff Both',['North','South'],'staff'),('U1','Unset South',['South'],'')]:
            self.assertEqual(self.client.post('/api/employees',headers=self.auth,json={'id':key,'name':name,'sites':sites,'employee_group':group}).status_code,201)
        ids=lambda **q: [e['id'] for e in self.client.get('/api/employees',headers=self.auth,params=q).json()['items']]
        self.assertEqual(ids(group='worker'),['W1']); self.assertEqual(ids(group='staff'),['S1']); self.assertEqual(ids(group='none'),['U1'])
        self.assertEqual(ids(site='South'),['S1','U1']); self.assertEqual(ids(site='North',group='staff'),['S1']); self.assertEqual(ids(site='Nowhere'),[])
        self.assertEqual(self.client.get('/api/employees',headers=self.auth,params={'group':'boss'}).status_code,400)
        # Punches for W1 and S1 on one terminal; report filters by the employee's group and site.
        auth={'Authorization':'Basic '+base64.b64encode(('matrix-1:'+token).encode()).decode()}
        identity={'device-type':'8','serial-no':'AABBCCDDEEFF'}
        for key,user,ref in (('W1','W1',11),('S1','S1',12)):
            self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,json={'employee_id':key,'terminal_user_id':user,'reference_id':ref})
        with TestClient(create_device_app(),client=('192.168.5.80',12345)) as device:
            for seq,(user,ref) in enumerate((('W1',11),('S1',12)),1):
                event={**identity,'seq-no':str(seq),'evt_id':'101','date-yyyy':'2026','date-mm':'12','date-dd':'1','time-hh':'3','time-mm':str(seq),'time-ss':'0',
                       'field-1':str(ref),'field-3':'1','field-5':user}
                self.assertIn('<status>1</status>',device.get('/matrix/push/setevent',params=event,headers=auth).text)
        report=lambda **q: [(r['employee_id'],r['employee_group']) for r in self.client.get('/api/reports/attendance',headers=self.auth,
                             params={'start':'2026-12-01','end':'2026-12-01',**q}).json()['items']]
        self.assertEqual(sorted(report()),[('S1','staff'),('W1','worker')])
        self.assertEqual(report(employee_group='worker'),[('W1','worker')])
        self.assertEqual(report(employee_site='South'),[('S1','staff')])
        self.assertEqual(report(employee_group='none'),[])
        self.assertEqual(self.client.get('/api/reports/attendance',headers=self.auth,params={'employee_group':'x'}).status_code,400)
        row=self.client.get('/api/reports/attendance',headers=self.auth,params={'start':'2026-12-01','end':'2026-12-01','employee_id':'W1'}).json()['items'][0]
        detail=self.client.get('/api/reports/attendance/day-punches',headers=self.auth,params={'day':row['day'],'site':row['site'],'employee_id':'W1'}).json()['items']
        self.assertEqual(len(detail),row['punches'])
        self.assertTrue(detail[0]['terminal'])
        self.assertEqual(detail[0]['occurred_at'],row['first_punch'])
        self.assertEqual(self.client.get('/api/reports/attendance/day-punches',headers=self.auth,params={'day':row['day'],'employee_id':'S1','site':'nowhere'}).json()['items'],[])
        self.assertEqual(self.client.get('/api/reports/attendance/day-punches',headers=self.auth,params={'day':row['day']}).status_code,400)
        self.assertEqual(self.client.get('/api/reports/attendance/day-punches').status_code,401)
        from io import BytesIO
        def excel(**q):
            r=self.client.get('/api/reports/punch-import.xlsx',headers=self.auth,params={'month':'2026-12',**q})
            self.assertEqual(r.status_code,200,r.text); return int(r.headers['X-Punch-Rows']),r.headers['Content-Disposition']
        self.assertEqual(excel()[0],2); self.assertEqual(excel(employee_group='worker'),(1,'attachment; filename="punch-import-2026-12-worker.xlsx"'))
        self.assertEqual(excel(employee_site='South')[0],1); self.assertEqual(excel(employee_group='worker',employee_site='South')[0],0)
        self.assertEqual(self.client.get('/api/reports/punch-import.xlsx',headers=self.auth,params={'month':'2026-12','employee_group':'x'}).status_code,400)
        csv=self.client.get('/api/reports/attendance.csv',headers=self.auth,params={'start':'2026-12-01','end':'2026-12-01','employee_group':'staff'}).text
        self.assertTrue(csv.splitlines()[0].endswith(',employee_group')); self.assertIn(',staff',csv.splitlines()[1])

    def test_report_filter_options_exclude_blanks_and_deduplicate(self):
        path = '/api/reports/filter-options'
        self.assertEqual(self.client.get(path).status_code, 401)
        for key, name, contractor in [('E1', 'Zara', 'Vendor'), ('E2', 'Asha', 'Vendor'), ('E3', 'Ravi', '')]:
            response = self.client.post('/api/employees', headers=self.auth, json={
                'id': key, 'name': name, 'site': 'Home only', 'contractor_name': contractor,
            })
            self.assertEqual(response.status_code, 201)
        for key in ('gate-1', 'gate-2'):
            response = self.client.post('/api/devices', headers=self.auth, json={
                'id': key, 'name': key, 'site': 'Plant',
            })
            self.assertEqual(response.status_code, 201)
        options = self.client.get(path, headers=self.auth).json()
        self.assertEqual(options.pop('employee_sites'), sorted(['Test','Factory','Home','Local','New home','North','Pune plant','Remote','South','Home only','Plant'], key=str.lower))
        self.assertEqual(options, {
            'employees': [{'id': 'E2', 'name': 'Asha'}, {'id': 'E3', 'name': 'Ravi'}, {'id': 'E1', 'name': 'Zara'}],
            'contractors': ['Vendor'],
            'sites': ['Plant'],
        })

    def test_reports_counts_filters_dates_pagination_and_csv(self):
        for employee,name in (('E1','Acme'),('E2','Acme')):
            self.client.post('/api/employees',headers=self.auth,json={
                'id':employee,'name':employee,'site':'Home','contractor_name':name})
        for device,site,events in (
            ('north','North',[('E1','IN','18:30'),('E1','OUT','19:30'),('E2','UNKNOWN','20:30'),('unmapped','IN','21:30')]),
            ('south','South',[('E1','IN','22:30')])):
            registered=self.client.post('/api/devices',headers=self.auth,json={'id':device,'name':device,'site':site}).json()
            body={'events':[{'event_id':str(i),'employee_id':e,'occurred_at':'2026-11-17T'+t+':00+00:00','direction':d}
                            for i,(e,d,t) in enumerate(events)]}
            response=self.client.post('/api/simulator/'+device+'/events',headers={'Authorization':'Bearer '+registered['token']},json=body)
            self.assertEqual(response.status_code,200)
        base='/api/reports/attendance'
        self.assertEqual(self.client.get(base).status_code,401)
        q={'start':'2026-11-18','end':'2026-11-18','source':'simulator'}
        response=self.client.get(base,headers=self.auth,params={**q,'group_by':'contractor'})
        self.assertEqual(response.status_code,200,response.text)
        rows={r['contractor_name']:r for r in response.json()['items']}
        self.assertEqual((rows['Acme']['punches'],rows['Acme']['employees'],rows['Acme']['person_days'],rows['Acme']['terminals']),(4,2,2,2))
        self.assertEqual(rows['']['unmapped_punches'],1)
        sites=self.client.get(base,headers=self.auth,params={**q,'group_by':'site'}).json()['items']
        self.assertEqual({r['site']:r['punches'] for r in sites},{'North':4,'South':1})
        first=self.client.get(base,headers=self.auth,params={**q,'limit':1}).json()
        self.assertEqual(first['next_offset'],1)
        self.assertEqual(first['items'][0]['day'],'2026-11-18')
        self.assertIn('as_of',first)
        # A later backfill must not change this paginated report's original punch set.
        registered=self.client.post('/api/devices',headers=self.auth,json={'id':'later','name':'Later','site':'North'}).json()
        self.client.post('/api/simulator/later/events',headers={'Authorization':'Bearer '+registered['token']},
            json={'events':[{'event_id':'later','employee_id':'E1','occurred_at':'2026-11-18T09:00:00+05:30'}]})
        frozen=self.client.get(base,headers=self.auth,params={**q,'group_by':'site','as_of':first['as_of']}).json()['items']
        self.assertEqual(sum(row['punches'] for row in frozen),5)

        second=self.client.get(base,headers=self.auth,params={**q,'as_of':first['as_of'],'offset':1,'limit':1}).json()
        self.assertNotEqual(first['items'],second['items'])
        filtered=self.client.get(base,headers=self.auth,params={**q,'employee_id':'E1','site':'South'}).json()['items']
        self.assertEqual(len(filtered),1)
        self.assertEqual(filtered[0]['punches'],1)
        self.assertEqual(self.client.get(base,headers=self.auth,params={**q,'source':'matrix'}).json()['items'],[])
        self.assertEqual(self.client.get(base,headers=self.auth,params={**q,'end':'2027-11-18'}).status_code,400)
        csv=self.client.get(base+'.csv',headers=self.auth,params={**q,'limit':1})
        self.assertEqual(csv.status_code,200)
        self.assertEqual(csv.headers['X-Next-Offset'],'1')
        self.assertIn('contractor_name',csv.text)
        self.assertEqual(self.client.get('/reports').status_code,200)

    def test_reports_resolve_matrix_ids_and_reference_fallback(self):
        import base64
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        secret=self.matrix()
        for employee,user,reference in (('CENTRAL1','TERM1',77),('CENTRAL2','77',88)):
            self.client.post('/api/employees',headers=self.auth,json={
                'id':employee,'name':employee,'site':'Home','contractor_name':'Vendor'})
            self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,
                json={'employee_id':employee,'terminal_user_id':user,'reference_id':reference})
        auth={'Authorization':'Basic '+base64.b64encode(('matrix-1:'+secret).encode()).decode()}
        identity={'device-type':'8','serial-no':'AABBCCDDEEFF'}
        with TestClient(create_device_app(),client=('192.168.5.80',12345)) as device:
            for sequence,user,reference in ((1,'TERM1','77'),(2,'','77'),(3,'77','88'),(4,'unknown','99')):
                event={**identity,'seq-no':str(sequence),'evt_id':'101','date-yyyy':'2026','date-mm':'11','date-dd':'18',
                    'time-hh':'9','time-mm':'0','time-ss':'0','field-1':reference,'field-3':'0','field-5':user}
                self.assertIn('<status>1</status>',device.post('/matrix/push/setevent',data=event,headers=auth).text)
            self.assertEqual(device.get('/api/reports/attendance',headers=self.auth).status_code,404)
        response=self.client.get('/api/reports/attendance',headers=self.auth,params={
            'start':'2026-11-18','end':'2026-11-18','group_by':'employee'})
        self.assertEqual(response.status_code,200,response.text)
        rows=response.json()['items']
        self.assertEqual({r['employee_id']:r['punches'] for r in rows},{'CENTRAL1':2,'CENTRAL2':1,'':1})
        self.assertEqual(sum(r['punches'] for r in rows),4)
        unknown=next(row for row in rows if not row['employee_id'])
        self.assertEqual((unknown['unmapped_device_id'],unknown['terminal_user_id']),('matrix-1','unknown'))

        # The payroll format preserves one row per mapped punch with literal IST date and time.
        from io import BytesIO
        from xml.etree import ElementTree
        from zipfile import ZipFile

        path = '/api/reports/punch-import.xlsx'
        self.assertEqual(self.client.get(path, params={'month': '2026-11'}).status_code, 401)
        self.assertEqual(self.client.get(path, headers=self.auth, params={'month': '2026-13'}).status_code, 400)
        exported = self.client.get(path, headers=self.auth, params={'month': '2026-11'})
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported.headers['X-Punch-Rows'], '3')
        self.assertEqual(exported.headers['X-Unmapped-Punches'], '1')
        self.assertIn('punch-import-2026-11.xlsx', exported.headers['Content-Disposition'])
        with ZipFile(BytesIO(exported.content)) as workbook:
            xml = ElementTree.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
        ns = {'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        rows = [[cell.text for cell in row.findall('x:c/x:is/x:t', ns)]
                for row in xml.findall('x:sheetData/x:row', ns)]
        self.assertEqual(rows, [
            ['EMPLOYEE CODE', 'PUNCH DATE', 'TIME'],
            ['CENTRAL1', '18/11/2026', '09:00'],
            ['CENTRAL1', '18/11/2026', '09:00'],
            ['CENTRAL2', '18/11/2026', '09:00'],
        ])
        empty_export = self.client.get(path, headers=self.auth, params={'month': '2026-12'})
        self.assertEqual(empty_export.headers['X-Punch-Rows'], '0')



    def test_punch_history_resolves_names_dates_and_employee_filter(self):
        import base64
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        secret=self.matrix()
        for employee,name,user,reference in (('CENTRAL1','Asha Rao','TERM1',77),('CENTRAL2','Vikram N','77',88)):
            self.client.post('/api/employees',headers=self.auth,json={'id':employee,'name':name,'site':'Home'})
            self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,
                json={'employee_id':employee,'terminal_user_id':user,'reference_id':reference})
        auth={'Authorization':'Basic '+base64.b64encode(('matrix-1:'+secret).encode()).decode()}
        identity={'device-type':'8','serial-no':'AABBCCDDEEFF'}
        today=datetime.now(ZoneInfo('Asia/Kolkata')).date()
        days=(today-timedelta(days=1),today,today,today)
        with TestClient(create_device_app(),client=('192.168.5.80',12345)) as device:
            for sequence,(day,user,reference) in enumerate(zip(days,('TERM1','','77','unknown'),('77','77','88','99')),1):
                event={**identity,'seq-no':str(sequence),'evt_id':'101','date-yyyy':str(day.year),'date-mm':str(day.month),
                    'date-dd':str(day.day),'time-hh':'0','time-mm':'10','time-ss':'0','field-1':reference,'field-3':'0','field-5':user}
                self.assertIn('<status>1</status>',device.post('/matrix/push/setevent',data=event,headers=auth).text)
        rows=self.client.get('/api/punches',headers=self.auth).json()
        # field-5 maps by terminal user; reference-only maps by field-1; a terminal user "77" is not reference 77.
        self.assertEqual([(r['employee_id'],r['omnis_employee_id'],r['employee_name']) for r in rows],
            [('unknown',None,None),('77','CENTRAL2','Vikram N'),('77','CENTRAL1','Asha Rao'),('TERM1','CENTRAL1','Asha Rao')])
        self.assertEqual({r['device_name'] for r in rows},{'Pilot'})
        query=lambda **params:self.client.get('/api/punches',headers=self.auth,params=params)
        self.assertEqual(len(query(start=today.isoformat(),end=today.isoformat()).json()),3)
        self.assertEqual(len(query(end=(today-timedelta(days=1)).isoformat()).json()),1)
        self.assertEqual([r['employee_id'] for r in query(omnis_employee_id='CENTRAL1').json()],['77','TERM1'])
        self.assertEqual([r['employee_id'] for r in query(omnis_employee_id='CENTRAL2').json()],['77'])
        self.assertEqual(query(omnis_employee_id='CENTRAL1',start=today.isoformat()).json()[0]['employee_name'],'Asha Rao')
        self.assertEqual(query(start='yesterday').status_code,400)
        self.assertEqual(query(start=today.isoformat(),end=(today-timedelta(days=1)).isoformat()).status_code,400)
        csv=self.client.get('/api/punches.csv',headers=self.auth,params={'omnis_employee_id':'CENTRAL2'}).text.splitlines()
        self.assertTrue(csv[0].endswith('omnis_employee_id,employee_name,device_name'))
        self.assertTrue(csv[1].endswith('CENTRAL2,Vikram N,Pilot'))
        overview=self.client.get('/api/overview/today',headers=self.auth)
        self.assertEqual(self.client.get('/api/overview/today').status_code,401)
        self.assertEqual({k:overview.json()[k] for k in ('punches','employees','unknown_people','in_count')},
            {'punches':3,'employees':2,'unknown_people':1,'in_count':3})

    def test_employee_terminals_operation_names_and_assignment_suggestion(self):
        self.matrix()
        self.client.put('/api/matrix/devices/matrix-1/commands',headers=self.auth,json={'enabled':True})
        for employee,name in (('PMI-1698','Agastya Raj'),('PMI-0042','Bhuvaneshwari Krishnamurthy'),
                              ('VERY-LONG-EMPLOYEE-7','Ravi')):
            self.assertEqual(self.client.post('/api/employees',headers=self.auth,json={'id':employee,'name':name,'site':'Home'}).status_code,201)
        url='/api/matrix/devices/matrix-1/assignment-suggestion'
        self.assertEqual(self.client.get(url,params={'employee_id':'PMI-1698'}).status_code,401)
        self.assertEqual(self.client.get(url,headers=self.auth,params={'employee_id':'nobody'}).status_code,404)
        first=self.client.get(url,headers=self.auth,params={'employee_id':'PMI-1698'}).json()
        self.assertEqual(first,{'terminal_name':'Agastya Raj','assigned':False,'terminal_user_id':'PMI-1698','reference_id':1698})
        self.assertEqual(self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,json={
            'employee_id':'PMI-1698','terminal_user_id':first['terminal_user_id'],'reference_id':first['reference_id']}).status_code,201)
        again=self.client.get(url,headers=self.auth,params={'employee_id':'PMI-1698'}).json()
        self.assertEqual((again['assigned'],again['sync_state']),(True,'not_sent'))
        long=self.client.get(url,headers=self.auth,params={'employee_id':'PMI-0042'}).json()
        self.assertEqual((long['terminal_name'],long['terminal_user_id'],long['reference_id']),('Bhuvaneshwari K','PMI-0042',42))
        # A taken numeric reference falls back to the next free value; long IDs fall back to the reference.
        self.client.post('/api/matrix/devices/matrix-1/assignments',headers=self.auth,json={
            'employee_id':'PMI-0042','terminal_user_id':'X7','reference_id':7})
        other=self.client.get(url,headers=self.auth,params={'employee_id':'VERY-LONG-EMPLOYEE-7'}).json()
        self.assertEqual((other['terminal_user_id'],other['reference_id']),('1699',1699))
        self.assertEqual(self.client.post('/api/operations',headers=self.auth,json={
            'employee_id':'PMI-1698','device_id':'matrix-1','kind':'user_sync','terminal_name':first['terminal_name']}).status_code,201)
        operation=self.client.get('/api/operations',headers=self.auth).json()[0]
        self.assertEqual((operation['employee_name'],operation['device_name']),('Agastya Raj','Pilot'))
        directory=self.client.get('/api/employees',headers=self.auth,params={'search':'PMI'}).json()['items']
        terminals={item['id']:item['terminals'] for item in directory}
        self.assertEqual(terminals['PMI-1698'],[{'device_id':'matrix-1','device_name':'Pilot','sync_state':'queued','enrolled':[]}])
        self.assertEqual(terminals['PMI-0042'][0]['sync_state'],'not_sent')

    def test_parason_logo_asset_is_portal_only(self):
        from fastapi.testclient import TestClient
        from attendance.server import create_device_app
        response=self.client.get('/theme/parason-logo.png')
        self.assertEqual((response.status_code,response.headers['content-type']),(200,'image/png'))
        self.assertTrue(response.content.startswith(b'\x89PNG'))
        with TestClient(create_device_app()) as device:
            self.assertEqual(device.get('/theme/parason-logo.png').status_code,404)


@unittest.skipUnless(available and os.environ.get('TEST_POSTGRES_URL') and importlib.util.find_spec('psycopg_pool'),
                     'PostgreSQL API tests require TEST_POSTGRES_URL and dependencies')
class PostgresApiTests(ApiTests):
    def database_url(self):
        import secrets
        import psycopg
        from psycopg import sql
        from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
        self.schema='attendance_test_api_'+secrets.token_hex(8)
        self.base_url=os.environ['TEST_POSTGRES_URL']
        with psycopg.connect(self.base_url,autocommit=True) as db:
            db.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(self.schema)))
        parts=urlsplit(self.base_url)
        query=dict(parse_qsl(parts.query))
        query['options']='-csearch_path='+self.schema
        return urlunsplit(parts._replace(query=urlencode(query)))

    def tearDown(self):
        super().tearDown()
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.base_url,autocommit=True) as db:
            db.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))
