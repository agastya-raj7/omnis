import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from attendance.store import Store


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'test.sqlite3'
        self.store = Store(self.path)
        self.device = self.store.register({'id':'gate-1','name':'Main gate','site':'Factory'})

    def tearDown(self):
        self.temp.cleanup()

    def event(self, event_id='1', employee_id='EMP-1', time='2026-10-27T09:00:00+05:30'):
        return {'event_id':event_id,'employee_id':employee_id,'occurred_at':time,'direction':'IN'}

    def send(self, events):
        body = {'events':events}
        return self.store.ingest('gate-1', body, json.dumps(body))

    def test_retry_is_durable_and_keeps_original_deliveries(self):
        self.assertEqual(self.send([self.event()])['accepted'], 1)
        if self.store.pool:
            self.store.pool.close()
        self.store = Store(self.path)  # reopen as after a process restart
        self.assertEqual(self.send([self.event()])['duplicates'], 1)
        self.assertEqual(self.store.summary(), {'punches':1,'deliveries':2,'duplicates':1})
        with self.store.connect() as db:
            self.assertEqual(json.loads(db.execute('SELECT raw_body FROM deliveries LIMIT 1').fetchone()[0])['events'][0]['employee_id'], 'EMP-1')

    def test_conflicting_id_rolls_back_entire_batch(self):
        self.send([self.event()])
        with self.assertRaises(ValueError):
            self.send([self.event('2'), self.event(employee_id='WRONG')])
        self.assertEqual(self.store.summary()['punches'], 1)
        self.assertEqual(self.store.summary()['deliveries'], 1)

    def test_timezone_is_required_and_normalized(self):
        with self.assertRaises(ValueError):
            self.send([self.event(time='2026-10-27T09:00:00')])
        self.send([self.event()])
        row = self.store.punches()[0]
        self.assertEqual(row['occurred_at'], '2026-10-27T03:30:00.000000+00:00')

    def test_same_ids_on_different_devices_remain_distinct(self):
        self.store.register({'id':'gate-2','name':'Other gate','site':'Factory'})
        self.send([self.event()])
        self.store.ingest('gate-2', {'events':[self.event()]}, '{}')
        self.assertEqual(self.store.summary()['punches'], 2)

    def test_parallel_retries(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.send([self.event()]), range(20)))
        self.assertEqual(sum(r['accepted'] for r in results), 1)
        self.assertEqual(sum(r['duplicates'] for r in results), 19)

    def test_delayed_event_does_not_move_latest_punch_backwards(self):
        self.send([self.event('new', time='2026-10-28T09:00:00+05:30')])
        self.send([self.event('old')])
        self.assertTrue(self.store.devices()[0]['last_punch'].startswith('2026-10-28'))

    def test_heartbeat_and_offline_status(self):
        self.assertEqual(self.store.devices()[0]['status'], 'never_seen')
        self.send([])
        self.assertEqual(self.store.devices()[0]['status'], 'online')
        with self.store.connect() as db:
            db.execute('UPDATE devices SET last_seen=?', ((datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(),))
        self.assertEqual(self.store.devices()[0]['status'], 'offline')

    def test_device_credentials_and_no_real_matrix_claim(self):
        self.assertTrue(self.store.authenticate_device('gate-1', self.device['token']))
        self.assertFalse(self.store.authenticate_device('gate-1', 'bad'))
        self.assertFalse(self.store.authenticate_device('missing', self.device['token']))
        self.assertNotIn('token_hash', self.store.devices()[0])
        with self.assertRaises(ValueError):
            self.store.register({'id':'real','name':'Real','site':'Factory','source':'matrix'})

    def test_pagination_and_exact_employee_filter(self):
        self.send([self.event(str(i), employee_id=f'E-{i%2}') for i in range(10)])
        page = self.store.punches(employee_id='E-1',limit=2)
        next_page = self.store.punches(employee_id='E-1',limit=10,before=page[-1]['id'])
        self.assertEqual(len(page+next_page),5)
        self.assertEqual(len({r['id'] for r in page+next_page}),5)

    def test_duplicate_within_one_batch(self):
        result = self.send([self.event(), self.event(), self.event('2')])
        self.assertEqual((result['accepted'], result['duplicates']), (2, 1))
        self.assertEqual(self.store.summary()['punches'], 2)

    def test_conflict_within_one_batch_rolls_back(self):
        with self.assertRaises(ValueError):
            self.send([self.event(), self.event(employee_id='CONFLICT')])
        self.assertEqual(self.store.summary()['punches'], 0)
        self.assertEqual(self.store.summary()['deliveries'], 0)

    def test_device_ids_are_safe_url_segments(self):
        for value in ('a/b', 'a b', 'a?b', 'x' * 81):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.store.register({'id':value,'name':'Test','site':'Test'})

    def test_1500_employees_eight_punches_each(self):
        start = datetime(2026,10,27,3,30,tzinfo=timezone.utc)
        events = [self.event(f'{employee}-{punch}',f'E-{employee}',(start+timedelta(hours=punch)).isoformat())
                  for employee in range(1500) for punch in range(8)]
        for offset in range(0,len(events),500):
            self.send(events[offset:offset+500])
        for offset in range(0,len(events),500):
            self.send(events[offset:offset+500])
        self.assertEqual(self.store.summary(),{'punches':12000,'deliveries':48,'duplicates':12000})
        self.assertEqual(len(self.store.punches(employee_id='E-1499')),8)

    def matrix(self):
        return self.store.register_matrix({'id':'matrix-1','name':'Pilot','site':'Test',
            'model':'ARGO FACEE','firmware':'V01R22.01','serial_no':'AABBCCDDEEFF',
            'device_type':8,'address':'192.168.5.80'})

    def assigned_employee(self):
        self.matrix()
        employee = self.store.save_employee({'id':'E1','name':'Test Person','site':'Test'})
        self.store.assign_employee('matrix-1', {'employee_id':'E1','terminal_user_id':'T001','reference_id':123})
        return employee

    def test_employee_directory_concurrency_and_literal_search(self):
        from attendance.errors import Conflict
        e = self.store.save_employee({'id':'E1','name':'Test_One','site':'Test'})
        self.store.save_employee({'id':'E2','name':'Test Two','site':'Test'})
        self.assertEqual(len(self.store.employees(search='_')['items']),1)
        page = self.store.employees(limit=1)
        self.assertEqual(page['next'],'E1')
        self.assertEqual(self.store.employees(after=page['next'])['items'][0]['id'],'E2')
        updated = self.store.save_employee({'name':'Updated','site':'Test','active':False,'version':1}, 'E1')
        self.assertEqual(updated['version'],2)
        with self.assertRaises(Conflict):
            self.store.save_employee({'name':'Stale','site':'Test','version':1}, 'E1')
        with self.assertRaises(ValueError):
            self.store.save_employee({'id':'BIO','name':'Test','site':'Test','face_image':'not-accepted'})

    def test_matrix_registry_authentication_and_isolation(self):
        matrix = self.matrix()
        self.assertFalse(matrix['commands_enabled'])
        self.assertTrue(self.store.matrix_auth('aabbccddeeff',8,'192.168.5.80','matrix-1',matrix['token']))
        # LAN mode accepts any address inside the trusted LAN networks (default 192.168.0.0/21).
        self.assertTrue(self.store.matrix_auth('AABBCCDDEEFF',8,'192.168.5.81','matrix-1',matrix['token']))
        for serial,kind,ip,user,token in [('AABBCCDDEEFF',8,'203.0.113.5','matrix-1',matrix['token']),
            ('AABBCCDDEEFF',8,'192.168.9.80','matrix-1',matrix['token']),
            ('AABBCCDDEEFF',8,'10.0.0.5','matrix-1',matrix['token']),
            ('AABBCCDDEEFF',7,'192.168.5.80','matrix-1',matrix['token']),
            ('AABBCCDDEEFF',8,'192.168.5.80','matrix-1','wrong')]:
            self.assertIsNone(self.store.matrix_auth(serial,kind,ip,user,token))
        self.assertNotIn('token_hash',self.store.matrix_devices()[0])
        with self.assertRaises(ValueError):
            self.store.ingest('matrix-1',{'events':[self.event()]},'{}')

    def test_assignment_ids_do_not_silently_merge(self):
        self.assigned_employee()
        self.store.save_employee({'id':'E2','name':'Other','site':'Test'})
        # Database uniqueness prevents a reference from being assigned to two people.
        import sqlite3
        if self.store.pool:
            from psycopg.errors import UniqueViolation
            integrity_error = UniqueViolation
        else:
            integrity_error = sqlite3.IntegrityError
        with self.assertRaises(integrity_error):
            self.store.assign_employee('matrix-1',{'employee_id':'E2','terminal_user_id':'T002','reference_id':123})
        self.assertEqual(len(self.store.assignments()),1)

    def test_user_sync_and_enrollment_require_real_acknowledgement(self):
        from attendance.errors import Conflict
        self.assigned_employee()
        request = {'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'}
        with self.assertRaises(Conflict):
            self.store.queue_operation(request)
        self.store.enable_commands('matrix-1',True)
        queued = self.store.queue_operation(request)
        self.assertEqual(self.store.matrix_exchange('matrix-1','poll',{})['cnfg-avlbl'],1)
        config = self.store.matrix_exchange('matrix-1','getconfig',{})
        self.assertEqual(config['config-id'],10)
        self.assertEqual(config['ref-user-id'],123)
        self.assertEqual(self.store.operations()[0]['state'],'sent')
        # A retry of getconfig must not resend an already dispatched mutation.
        self.assertEqual(self.store.matrix_exchange('matrix-1','getconfig',{})['status'],0)
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'10','status':'1'})
        self.assertEqual(self.store.assignments()[0]['sync_state'],'succeeded')
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'10','status':'1'})
        face = self.store.queue_operation({**request,'kind':'enroll_face'})
        command = self.store.matrix_exchange('matrix-1','getcmd',{})
        self.assertEqual(command['cred-type'],6)
        self.assertEqual(command['format'],1)
        self.store.matrix_exchange('matrix-1','updatecmd',{'cmd-id':'1','status':'1','face-no':'1'})
        self.assertEqual(self.store.operations()[0]['state'],'succeeded')
        self.assertEqual(json.loads(self.store.operations()[0]['result'])['credential_count'],1)
        with self.assertRaises(ValueError):
            self.store.queue_operation({**request,'kind':'enroll_finger'})

    def test_operation_pause_cancel_and_reconnect_uncertainty(self):
        from attendance.errors import Conflict
        self.assigned_employee()
        self.store.enable_commands('matrix-1',True)
        payload={'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'}
        first=self.store.queue_operation(payload)
        self.store.cancel_operation(first['id'])
        self.assertEqual(self.store.operations()[0]['state'],'cancelled')
        second=self.store.queue_operation(payload)
        self.store.enable_commands('matrix-1',False)
        self.assertEqual(self.store.matrix_exchange('matrix-1','getconfig',{})['status'],0)
        self.store.enable_commands('matrix-1',True)
        self.store.matrix_exchange('matrix-1','getconfig',{})
        self.store.matrix_exchange('matrix-1','login',{})
        self.assertEqual(self.store.operations()[0]['state'],'uncertain')
        with self.assertRaises(Conflict):self.store.queue_operation(payload)
        with self.assertRaises(Conflict):self.store.cancel_operation(second['id'])
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'10','status':'0'})
        self.assertEqual(self.store.operations()[0]['state'],'failed')

    def test_operator_clears_unanswered_request(self):
        from attendance.errors import Conflict
        self.assigned_employee()
        self.store.enable_commands('matrix-1',True)
        payload={'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'}
        first=self.store.queue_operation(payload)
        with self.assertRaises(Conflict):self.store.resolve_operation(first['id'],'failed')
        self.store.matrix_exchange('matrix-1','getconfig',{})
        with self.assertRaises(Conflict):self.store.resolve_operation(first['id'],'failed')
        self.store.matrix_exchange('matrix-1','login',{})
        self.assertEqual(self.store.operations()[0]['state'],'uncertain')
        with self.assertRaises(ValueError):self.store.resolve_operation(first['id'],'maybe')
        self.assertEqual(self.store.resolve_operation(first['id'],'failed'),{'state':'failed'})
        with self.assertRaises(Conflict):self.store.resolve_operation(first['id'],'failed')
        second=self.store.queue_operation(payload)
        self.store.matrix_exchange('matrix-1','getconfig',{})
        with self.store.connect() as db:
            db.execute("UPDATE device_operations SET updated_at='2020-01-01T00:00:00+00:00' WHERE id=?",(second['id'],))
        self.store.resolve_operation(second['id'],'succeeded')
        latest=self.store.operations()[0]
        self.assertEqual(latest['state'],'succeeded')
        self.assertIn('administrator',latest['result'])
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT sync_state FROM employee_devices WHERE employee_id='E1'").fetchone()['sync_state'],'succeeded')
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM audit WHERE action='operation.resolved'").fetchone()['n'],2)
        self.store.queue_operation({**payload,'kind':'enroll_face'})

    def test_employee_edit_during_sync_keeps_assignment_stale(self):
        self.assigned_employee()
        self.store.enable_commands('matrix-1',True)
        self.store.queue_operation({'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'})
        self.store.matrix_exchange('matrix-1','getconfig',{})
        self.store.save_employee({'name':'Changed','site':'Test','version':1},'E1')
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'10','status':'1'})
        self.assertEqual(self.store.assignments()[0]['sync_state'],'stale')

    def test_stale_queued_mutation_is_not_dispatched(self):
        self.assigned_employee()
        self.store.enable_commands('matrix-1',True)
        self.store.queue_operation({'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'})
        self.store.save_employee({'name':'Deactivated','site':'Test','active':False,'version':1},'E1')
        self.assertEqual(self.store.matrix_exchange('matrix-1','getconfig',{})['status'],0)
        self.assertEqual(self.store.operations()[0]['state'],'failed')

    def test_terminal_display_name_preserves_full_employee_name(self):
        self.assigned_employee()
        long_name='A Full Employee Name Longer Than Fifteen'
        self.store.save_employee({'name':long_name,'site':'Test','version':1},'E1')
        self.store.enable_commands('matrix-1',True)
        self.store.queue_operation({'device_id':'matrix-1','employee_id':'E1','kind':'user_sync','terminal_name':'Short Name'})
        self.assertEqual(self.store.matrix_exchange('matrix-1','getconfig',{})['name'],'Short Name')
        self.assertEqual(self.store.employee('E1')['name'],long_name)

    def test_user_sync_face_flag_follows_active_state(self):
        self.assigned_employee()
        self.store.enable_commands('matrix-1',True)
        request={'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'}
        self.store.queue_operation(request)
        config=self.store.matrix_exchange('matrix-1','getconfig',{})
        self.assertEqual((config['user-active'],config['enable-fr']),(1,1))
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'10','status':'1'})
        self.store.save_employee({'name':'Test Person','site':'Test','active':False,'version':1},'E1')
        self.store.queue_operation(request)
        config=self.store.matrix_exchange('matrix-1','getconfig',{})
        self.assertEqual((config['user-active'],config['enable-fr']),(0,0))

    def offline_mode(self):
        self.matrix()
        self.store.enable_commands('matrix-1',True)
        self.store.configure_offline('matrix-1',{'enabled':True})
        self.assertEqual(self.store.matrix_exchange('matrix-1','getconfig',{})['config-id'],4)
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'4','status':'1'})

    def offline_event(self,seq='1',code='405',user='LOCAL77',reference='77'):
        return {'seq-no':seq,'evt_id':code,'date-yyyy':'2026','date-mm':'10','date-dd':'28',
                'time-hh':'9','time-mm':'0','time-ss':'0','field-1':reference,'field-3':'0','field-5':user}

    def test_offline_discovery_survives_reconnect_and_duplicate_replay(self):
        self.offline_mode()
        self.store.matrix_exchange('matrix-1','setevent',self.offline_event(),'original-enrolment')
        if self.store.pool:self.store.pool.close()
        self.store=Store(self.path)
        self.store.matrix_exchange('matrix-1','login',{})
        for seq in ('2','3'):
            self.store.matrix_exchange('matrix-1','setevent',self.offline_event(seq,'101'),'buffered-punch')
        self.store.matrix_exchange('matrix-1','setevent',self.offline_event('3','101'),'lost-ack-retry')
        registration=self.store.offline_registrations()['items'][0]
        self.assertEqual((registration['terminal_user_id'],registration['reference_id'],registration['event_count']),('LOCAL77',77,3))
        self.assertEqual(self.store.summary(),{'punches':2,'deliveries':4,'duplicates':1})
        self.assertEqual(self.store.employees()['items'],[])

    def test_offline_import_keeps_device_face_and_punch_identity(self):
        self.offline_mode()
        self.store.matrix_exchange('matrix-1','setevent',self.offline_event('1','101'),'device-punch')
        registration=self.store.offline_registrations()['items'][0]
        result=self.store.import_offline_user(registration['id'],{'action':'create','employee_id':'CENTRAL77','name':'Test Person','site':'Remote'})
        self.assertFalse(result['device_changed'])
        self.assertEqual(self.store.assignments('CENTRAL77')[0]['sync_state'],'device_created')
        self.assertEqual(self.store.punches()[0]['employee_id'],'LOCAL77')
        self.assertEqual(self.store.operations(),[])
        self.assertEqual(self.store.matrix_exchange('matrix-1','poll',{})['cnfg-avlbl'],0)
        self.assertEqual(self.store.offline_registrations()['items'],[])

    def test_offline_import_requires_explicit_link_and_rejects_reimport(self):
        from attendance.errors import Conflict
        self.offline_mode()
        self.store.save_employee({'id':'E1','name':'Original','site':'Local'})
        self.store.matrix_exchange('matrix-1','setevent',self.offline_event(),'native-enrolment')
        registration=self.store.offline_registrations()['items'][0]
        with self.assertRaises(Conflict):
            self.store.import_offline_user(registration['id'],{'action':'create','employee_id':'E1','name':'Wrong','site':'Remote'})
        self.assertEqual(self.store.employee('E1')['name'],'Original')
        self.assertEqual(self.store.offline_registrations()['items'][0]['status'],'pending')
        self.store.import_offline_user(registration['id'],{'action':'link','employee_id':'E1'})
        with self.assertRaises(Conflict):
            self.store.import_offline_user(registration['id'],{'action':'link','employee_id':'E1'})

    def test_offline_identity_conflicts_are_retained_without_merging(self):
        from attendance.errors import Conflict
        self.offline_mode()
        self.store.matrix_exchange('matrix-1','setevent',self.offline_event(),'first')
        self.store.matrix_exchange('matrix-1','setevent',self.offline_event('2',user='DIFFERENT'),'changed-identity')
        rows=self.store.offline_registrations('conflict')['items']
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['terminal_user_id'],'LOCAL77')
        with self.assertRaises(Conflict):
            self.store.import_offline_user(rows[0]['id'],{'action':'create','employee_id':'E77','name':'Test','site':'Test'})
        self.assertEqual(self.store.summary()['deliveries'],2)

    def test_offline_reference_only_and_retained_scan_are_idempotent(self):
        self.matrix()
        self.store.matrix_exchange('matrix-1','setevent',self.offline_event(user=''),'before-mode-enabled')
        self.assertEqual(self.store.offline_registrations()['items'],[])
        self.store.enable_commands('matrix-1',True)
        self.store.configure_offline('matrix-1',{'enabled':True})
        self.assertEqual(self.store.scan_offline_events('matrix-1')['discovered_events'],1)
        self.assertEqual(self.store.scan_offline_events('matrix-1')['discovered_events'],0)
        registration=self.store.offline_registrations()['items'][0]
        self.assertEqual(registration['event_count'],1)
        with self.assertRaises(ValueError):
            self.store.import_offline_user(registration['id'],{'action':'create','employee_id':'E77','name':'Test','site':'Remote'})
        self.store.import_offline_user(registration['id'],{'action':'create','employee_id':'E77','name':'Test','site':'Remote','terminal_user_id':'LOCAL77'})
        self.assertEqual(self.store.assignments('E77')[0]['terminal_user_id'],'LOCAL77')

    def test_offline_settings_share_the_user_operation_lock_and_ack_correlation(self):
        from attendance.errors import Conflict
        self.assigned_employee()
        self.store.enable_commands('matrix-1',True)
        self.store.configure_offline('matrix-1',{'enabled':True})
        request={'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'}
        with self.assertRaises(Conflict):self.store.queue_operation(request)
        config=self.store.matrix_exchange('matrix-1','getconfig',{})
        self.assertEqual((config['config-id'],config['enroll-on-device'],config['enroll-mode']),(4,1,7))
        self.store.matrix_exchange('matrix-1','login',{})
        self.assertEqual(self.store.settings_jobs()[0]['state'],'uncertain')
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'4','status':'1'})
        self.store.queue_operation(request)
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'4','status':'1'})
        self.assertEqual(self.store.operations()[0]['state'],'queued')
        with self.assertRaises(Conflict):self.store.configure_offline('matrix-1',{'enabled':False})

    def test_internet_auth_requires_tls_and_supports_changing_public_ips(self):
        device=self.matrix()
        self.store.connection_mode('matrix-1','internet')
        self.assertIsNone(self.store.matrix_peer_auth('203.0.113.10','matrix-1',device['token']))
        for ip in ('203.0.113.10','198.51.100.20'):
            self.assertTrue(self.store.matrix_peer_auth(ip,'matrix-1',device['token'],True))
            self.assertTrue(self.store.matrix_auth('AABBCCDDEEFF',8,ip,'matrix-1',device['token'],True))
        self.assertIsNone(self.store.matrix_auth('000000000000',8,'203.0.113.10','matrix-1',device['token'],True))
        self.assertIsNone(self.store.matrix_peer_auth('203.0.113.10','matrix-1','wrong',True))

    def test_fingerprint_command_for_fingerprint_device_family(self):
        self.store.register_matrix({'id':'finger','name':'Fingerprint pilot','site':'Test',
            'model':'ARGO','firmware':'pilot','serial_no':'AABBCCDDEEF1','device_type':7,'address':'192.168.5.81'})
        self.store.save_employee({'id':'E1','name':'Test','site':'Test'})
        self.store.assign_employee('finger',{'employee_id':'E1','terminal_user_id':'E1','reference_id':1})
        self.store.enable_commands('finger',True)
        request={'device_id':'finger','employee_id':'E1','kind':'user_sync'}
        self.store.queue_operation(request)
        self.store.matrix_exchange('finger','getconfig',{})
        self.store.matrix_exchange('finger','updateconfig',{'config-id':'10','status':'1'})
        self.store.queue_operation({**request,'kind':'enroll_finger'})
        command=self.store.matrix_exchange('finger','getcmd',{})
        self.assertEqual((command['cred-type'],command['finger-no']),(3,1))
        self.store.matrix_exchange('finger','updatecmd',{'cmd-id':'1','status':'0'})
        self.assertEqual(self.store.operations()[0]['state'],'failed')

    def test_matrix_event_commit_retry_conflict_and_sequence_guard(self):
        from attendance.errors import Conflict
        self.matrix()
        fields={'seq-no':'1','evt_id':'101','date-yyyy':'2025','date-mm':'10','date-dd':'30',
            'time-hh':'3','time-mm':'0','time-ss':'0','field-1':'123','field-3':'0','field-5':'T001'}
        self.store.matrix_exchange('matrix-1','setevent',fields,'original-raw-query')
        self.store.matrix_exchange('matrix-1','setevent',fields,'retried-raw-query')
        self.assertEqual(self.store.summary(),{'punches':1,'deliveries':2,'duplicates':1})
        self.assertEqual(self.store.punches()[0]['occurred_at'],'2025-10-29T21:30:00.000000+00:00')
        with self.assertRaises(Conflict):
            self.store.matrix_exchange('matrix-1','setevent',{**fields,'field-5':'DIFFERENT'},'conflict')
        self.store.matrix_exchange('matrix-1','setevent',{**fields,'seq-no':'3','evt_id':'453'},'system-event')
        with self.assertRaises(Conflict):
            self.store.matrix_exchange('matrix-1','setevent',{**fields,'seq-no':'2'},'out-of-order')
        self.assertEqual(self.store.summary()['punches'],1)
        self.assertEqual(self.store.summary()['deliveries'],3)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM matrix_events').fetchone()[0],2)
            self.assertEqual(db.execute('SELECT raw_body FROM deliveries ORDER BY id LIMIT 1').fetchone()[0],'original-raw-query')

    def test_contractor_edits_do_not_invalidate_enrolment(self):
        self.assigned_employee()
        self.store.enable_commands('matrix-1',True)
        self.store.queue_operation({'device_id':'matrix-1','employee_id':'E1','kind':'user_sync'})
        employee=self.store.employee('E1')
        saved=self.store.save_employee({'name':employee['name'],'site':employee['site'],
            'contractor_name':'Vendor','version':employee['version']},'E1')
        self.assertEqual(saved['version'],2)
        self.assertEqual(saved['device_version'],1)
        self.assertEqual(self.store.assignments()[0]['sync_state'],'queued')
        self.assertEqual(self.store.matrix_exchange('matrix-1','getconfig',{})['config-id'],10)
        self.store.matrix_exchange('matrix-1','updateconfig',{'config-id':'10','status':'1'})
        self.assertEqual(self.store.assignments()[0]['sync_state'],'succeeded')
        self.store.queue_operation({'device_id':'matrix-1','employee_id':'E1','kind':'enroll_face'})
        self.store.save_employee({'name':saved['name'],'site':'New home','contractor_name':'New vendor','version':2},'E1')
        self.assertEqual(self.store.matrix_exchange('matrix-1','getcmd',{})['cred-type'],6)
        self.store.matrix_exchange('matrix-1','updatecmd',{'cmd-id':'1','status':'1','face-no':'1'})
        self.assertEqual(self.store.operations()[0]['state'],'succeeded')

    def test_migrations_are_idempotent_and_track_checksums(self):
        self.assigned_employee()
        if self.store.pool:self.store.pool.close()
        self.store=Store(self.path)
        self.assertEqual(len(self.store.employees()['items']),1)
        with self.store.connect() as db:
            rows=db.execute('SELECT * FROM schema_migrations ORDER BY version').fetchall()
            self.assertEqual([r['version'] for r in rows],[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18])
            self.assertTrue(all(len(r['checksum'])==64 for r in rows))


if __name__ == '__main__':
    unittest.main()
