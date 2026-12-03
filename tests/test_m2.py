import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from coursesync.common import encoded,parse,sha,uid,Rejected
from coursesync.ledger import Ledger, SCHEMA_VERSION
from coursesync.guard import Mutex,claim,process_birth
from coursesync.service import Service
from coursesync.collectors import batch,entry,school_identity,school_listing,public_drive_listing,collect_public_drive,collect_drive_api,make_manifest
from coursesync.transport import Transport,allowed_url,GOOGLE_HOSTS
from coursesync.migration import migrate

TEST_ROOT=ROOT/'data/m2-tests';TEST_ROOT.mkdir(parents=True,exist_ok=True)
PDF=b'%PDF-1.7\n1 0 obj<</Type /Catalog>>endobj\n%%EOF\n'


class CollectionCase(unittest.TestCase):
    def setUp(self):
        self.root=Path(tempfile.mkdtemp(prefix='case-',dir=TEST_ROOT));(self.root/'config').mkdir();(self.root/'input').mkdir()
        cfg=parse((ROOT/'config/sources.example.json').read_bytes())
        self.school=cfg['sources'][0]['source_id'];self.drive=cfg['sources'][-1]['source_id']
        cfg['sources'][0].update(course_code='01TEST',academic_year='2026/27',teaching_assignment_id='100',course_entry_url='https://didattica.polito.it/pls/portal30/sviluppo.chiama_materia?incarico=100')
        cfg['sources'][-1]['folder_id']='root';self.cfg=cfg
        (self.root/'config/test.json').write_bytes(encoded(cfg))
        self.mutex=Mutex(self.root);self.l=Ledger(self.root,initialize=True)
        self.identity=claim(self.l,os.getpid(),process_birth(os.getpid()))
        self.time='2026-10-19T10:00:00.000Z';self.s=Service(self.l,self.identity,clock=lambda:self.time)
        self.begin()

    def begin(self):
        self.run=self.ok('begin_run',configuration_ref='config/test.json',scope='M2 synthetic',trigger='test',source_ids=[self.school,self.drive])['run_id']

    def new_run(self,at):
        self.ok('finish_run',scope_note='Synthetic safe close');self.time=at
        self.identity=claim(self.l,os.getpid(),process_birth(os.getpid()));self.s=Service(self.l,self.identity,clock=lambda:self.time);self.begin()

    def tearDown(self):
        self.l.close();self.mutex.close()
        assert self.root.resolve().is_relative_to(TEST_ROOT.resolve());shutil.rmtree(self.root)

    def call(self,op,**kw):
        return self.s.submit(encoded(dict(contract_version=1,request_id=uid('J'),operation=op,**({} if op=='begin_run' else {'run_id':self.run}),**kw)))

    def ok(self,op,**kw):
        r=self.call(op,**kw);self.assertNotEqual(r['admission_state'],'rejected',r);return r

    def check(self,source=None):return self.ok('begin_check',source_id=source or self.school)

    def collect(self,check=None):
        check=check or self.check();a=self.ok('start_collection',check_id=check['check_id'],kind='fixture',evidence='Synthetic enumeration')
        return check,a

    def import_(self,batches,check=None,attempt=None,identity=None,gaps=None):
        if not attempt:check,attempt=self.collect(check)
        identity=identity or ({'folder_id':'root','evidence':'fixture'} if check['source_id']==self.drive else {'course_code':'01TEST','academic_year':'2026/27','teaching_assignment_id':'100','evidence':'fixture'})
        m=make_manifest({'collector_version':'synthetic-1','identity':identity,'batches':batches,'gaps':gaps or []},check,attempt)
        raw=encoded(m);p=self.root/'input'/uid('manifest');p.write_bytes(raw)
        return self.call('import_inventory',check_id=check['check_id'],collection_attempt_id=attempt['collection_attempt_id'],manifest_path=str(p),manifest_sha256=sha(raw),action_end_evidence='Synthetic action ended')

    def file(self,remote='file',parent='material:root',**meta):
        head={'status':200,'content_length':len(PDF),'last_modified':'Tue, 06 Oct 2026 10:26:03 GMT','observed_at':self.time}
        return entry(remote,'sample.pdf','file',parent,**{'size':len(PDF),'created':'2026-10-06','head':head,**meta})

    def school_batches(self,files=None):
        return [batch('material:root',None,self.time,files if files is not None else [self.file()],'fixture JSON end'),batch('news:root',None,self.time,[],'fixture table end')]

    def task(self):return self.l.one('SELECT task_id FROM verification_tasks')[0]

    def start_download(self):
        task=self.task();a=self.ok('prepare_attempt',task_id=task);x=self.ok('start_attempt',attempt_id=a['attempt_id'],kind='local',evidence='Synthetic byte acquisition')
        self.ok('end_action',action_id=x['action_id'],evidence='Synthetic operation ended');return task,a

    def download(self,task=None,attempt=None,acquired=None,data=PDF):
        if not attempt:task,attempt=self.start_download()
        p=self.root/'input/sample.pdf';p.write_bytes(data)
        return self.call('register_download',task_id=task,attempt_id=attempt['attempt_id'],path=str(p),download_complete=True,acquired_at=acquired or self.time,expected_size=len(data),expected_sha256=sha(data),processing_policy='read',policy_revision='fixture-1',policy_basis='Synthetic')

    def test_identity_mismatch_is_atomic(self):
        c,a=self.collect();r=self.import_(self.school_batches(),c,a,identity={'course_code':'WRONG','academic_year':'2026/27','teaching_assignment_id':'100','evidence':'fixture'})
        self.assertEqual(r['reason_code'],'source_identity_mismatch');self.assertEqual(self.l.one('SELECT count(*) FROM resources')[0],0)
        self.assertEqual(self.l.one('SELECT state FROM collection_attempts')[0],'running')

    def test_school_scan_and_verification_are_separate(self):
        r=self.import_(self.school_batches([self.file(head=None)]));self.assertEqual(r['scan_state'],'complete');self.assertEqual(r['change_verification'],'partial');self.assertFalse(r['zero_update_supported'])

    def test_directory_and_pagination_closure(self):
        folders=[entry('deep','Deep','folder','material:root')]
        r=self.import_(self.school_batches(folders));self.assertEqual(r['scan_state'],'incomplete');self.assertIn('deep:',r['pending_containers'])
        r=self.import_(self.school_batches(folders)+[batch('deep','material:root',self.time,[],'',next_cursor='next')]);self.assertIn('deep:next',r['pending_containers'])

    def test_orphan_container_cannot_prove_completeness(self):
        r=self.import_(self.school_batches([])+[batch('orphan','unknown',self.time,[],'end')]);self.assertEqual(r['scan_state'],'incomplete')

    def test_parent_mismatch_rejected(self):
        b=self.school_batches([]);b[0]['parent_id']='bad';r=self.import_(b);self.assertEqual(r['reason_code'],'root_parent_mismatch')

    def test_frozen_partial_baseline(self):
        self.import_([batch('news:root',None,self.time,[entry('news:1','News','announcement','news:root',body='Original',published_raw=None)],'end')])
        before=dict(self.l.one('SELECT * FROM baselines'));self.time='2026-10-19T10:01:00.000Z'
        self.import_(self.school_batches([]));self.assertEqual(dict(self.l.one('SELECT * FROM baselines')),before)
        with self.assertRaises(sqlite3.IntegrityError):self.l.db.execute("UPDATE baselines SET state='complete'")

    def test_announcement_id_survives_body_revision(self):
        for body in ['A','B','B']:
            b=self.school_batches([]);b[1]['entries']=[entry('news:1','News','announcement','news:root',body=body,published_raw=None)];self.import_(b)
        self.assertEqual(self.l.one('SELECT count(*) FROM announcement_revisions')[0],2)

    def test_recheck_preserves_task_and_requires_convergence(self):
        c,a=self.collect();self.import_(self.school_batches(),c,a);task=self.task()
        a=self.ok('start_collection',check_id=c['check_id'],kind='fixture',evidence='Recheck')
        b=self.school_batches([self.file(size=99)]);b[0]['revision']=1;b[1]['revision']=1
        r=self.import_(b,c,a);self.assertEqual(self.task(),task);self.assertEqual(r['scan_state'],'incomplete')
        a=self.ok('start_collection',check_id=c['check_id'],kind='fixture',evidence='Second recheck')
        b[0]['revision']=2;b[1]['revision']=2;r=self.import_(b,c,a);self.assertEqual(r['scan_state'],'complete')

    def test_old_download_does_not_satisfy_new_check(self):
        self.import_(self.school_batches());task,a=self.start_download()
        self.time='2026-10-19T10:01:00.000Z';self.import_(self.school_batches());self.assertEqual(self.task(),task)
        r=self.download(task,a,acquired='2026-10-19T10:00:00.000Z');self.assertNotEqual(r['admission_state'],'rejected',r)
        states=[x[0] for x in self.l.db.execute('SELECT state FROM verification_obligations ORDER BY observed_from')];self.assertEqual(states,['satisfied','pending'])
        self.assertEqual(self.l.one('SELECT state FROM tasks WHERE task_id=?',(task,))[0],'pending')

    def test_acquisition_dedup_and_seven_day_rotation(self):
        self.import_(self.school_batches());first=self.download();self.assertEqual(first['admission_state'],'accepted',first)
        self.new_run('2026-10-20T10:00:00.000Z');r=self.import_(self.school_batches());self.assertEqual(r['change_verification'],'partial')
        self.assertEqual(self.l.one('SELECT count(*) FROM verification_obligations')[0],1)
        self.new_run('2026-10-26T10:00:00.000Z');self.import_(self.school_batches());second=self.download();self.assertEqual(second['version_id'],first['version_id'])
        self.assertEqual(self.l.one('SELECT count(*) FROM resource_versions')[0],1)

    def test_old_check_reconciled_later_does_not_call_a_new_file_missing(self):
        # Found 2026-10-22: a later download re-reconciles old checks; they must not mark files first seen afterwards
        self.import_(self.school_batches([self.file('a')]))   # not downloaded: its task stays open into the next run
        self.new_run('2026-10-20T10:00:00.000Z')
        self.import_(self.school_batches([self.file('a'),self.file('b')]))
        a=self.l.one("SELECT v.task_id FROM verification_tasks v JOIN resources r ON r.resource_id=v.resource_id WHERE r.remote_resource_id='a'")[0]
        self.assertEqual(self.l.one("SELECT count(DISTINCT check_id) FROM verification_obligations WHERE task_id=?",(a,))[0],2)
        attempt=self.ok('prepare_attempt',task_id=a);x=self.ok('start_attempt',attempt_id=attempt['attempt_id'],kind='local',evidence='Synthetic byte acquisition')
        self.ok('end_action',action_id=x['action_id'],evidence='Synthetic operation ended')
        r=self.download(a,attempt)   # reconciles the first check again
        self.assertEqual(r['admission_state'],'accepted',r)
        states=[x[0] for x in self.l.db.execute("SELECT o.state FROM visibility_observations o JOIN resources r ON r.resource_id=o.resource_id WHERE r.remote_resource_id='b' ORDER BY o.recorded_at")]
        self.assertEqual(set(states),{'present'})

    def test_missing_and_reappearance_never_withdraw(self):
        self.import_(self.school_batches());self.time='2026-10-19T10:01:00.000Z';self.import_(self.school_batches([]));self.import_(self.school_batches())
        states={x[0] for x in self.l.db.execute('SELECT state FROM visibility_observations')};self.assertIn('not_observed',states);self.assertNotIn('explicitly_withdrawn',states)

    def test_failed_source_does_not_block_other_source(self):
        c,a=self.collect();self.ok('fail_collection',check_id=c['check_id'],collection_attempt_id=a['collection_attempt_id'],error_code='login_required',category='authentication',action_end_evidence='Login page observed; action ended')
        c=self.check(self.drive);b=[batch('root',None,self.time,[entry('deliveries','02_Deliveries','folder','root')],'end')];r=self.import_(b,c);self.assertEqual(r['scan_state'],'complete')
        self.assertEqual(self.call('start_collection',check_id=self.check()['check_id'],kind='fixture',evidence='fixture')['reason_code'],'source_paused')

    def test_drive_exclusion_and_shortcut_cycle(self):
        c=self.check(self.drive);b=[batch('root',None,self.time,[entry('deliveries','02_Deliveries','folder','root'),entry('shortcut','Back','shortcut','root',target_id='root',target_kind='folder')],'end')]
        r=self.import_(b,c);self.assertEqual(r['scan_state'],'complete');self.assertEqual(self.l.one('SELECT remote_folder_id FROM scope_resolutions')[0],'deliveries')
        r=self.import_(b+[batch('deliveries','root',self.time,[],'end')],self.check(self.drive));self.assertEqual(r['reason_code'],'excluded_subtree_was_traversed')

    def test_drive_md5_matches_verified_bytes(self):
        md5=hashlib.md5(PDF,usedforsecurity=False).hexdigest()
        def batches():return [batch('root',None,self.time,[entry('deliveries','02_Deliveries','folder','root'),entry('file','sample.pdf','file','root',md5=md5)],'end')]
        self.import_(batches(),self.check(self.drive));self.download();self.time='2026-10-19T10:01:00.000Z'
        r=self.import_(batches(),self.check(self.drive));self.assertEqual(r['change_verification'],'complete');self.assertTrue(r['zero_update_supported'])

    def test_drive_md5_mismatch_rolls_back_version(self):
        self.import_([batch('root',None,self.time,[entry('deliveries','02_Deliveries','folder','root'),entry('file','sample.pdf','file','root',md5='0'*32)],'end')],self.check(self.drive))
        r=self.download();self.assertEqual(r['reason_code'],'remote_md5_mismatch');self.assertEqual(self.l.one('SELECT count(*) FROM resource_versions')[0],0)

    def test_no_new_retry_pool_and_safe_finish(self):
        c,a=self.collect();self.assertEqual(self.call('finish_run',scope_note='fixture')['reason_code'],'active_or_unreconciled_execution')
        self.ok('fail_collection',check_id=c['check_id'],collection_attempt_id=a['collection_attempt_id'],error_code='network',category='temporary',action_end_evidence='ended')
        self.assertEqual(self.call('start_collection',check_id=self.check()['check_id'],kind='fixture',evidence='fixture')['reason_code'],'retry_wait')

    def test_source_business_alternation_persists(self):
        self.import_(self.school_batches());self.import_([batch('root',None,self.time,[entry('deliveries','02_Deliveries','folder','root')],'end')],self.check(self.drive))
        self.assertEqual(self.l.one('SELECT business_due FROM scheduler_state')[0],1)
        self.assertIsNotNone(self.s.get_next_task()['task']);self.start_download();self.assertEqual(self.l.one('SELECT business_due FROM scheduler_state')[0],0)
        self.assertIn('source_id',self.s.get_next_task())
        self.import_(self.school_batches());self.assertEqual(self.l.one('SELECT max(turn) FROM source_rotation')[0],1)

    def test_recheck_discards_unreferenced_old_page(self):
        c,a=self.collect();b=self.school_batches([]);b[0]['next_cursor']='p2';b[0]['terminal_evidence']=None
        b.append(batch('material:root',None,self.time,[self.file()],'end',cursor='p2'))
        self.import_(b,c,a);a=self.ok('start_collection',check_id=c['check_id'],kind='fixture',evidence='recheck')
        b=self.school_batches([])
        for row in b:row['revision']=1
        r=self.import_(b,c,a);self.assertEqual(r['scan_state'],'complete');self.assertEqual(r['discovered_or_changed'],0)

    def test_mixed_revision_cursor_chain_is_incomplete(self):
        c,a=self.collect();b=self.school_batches([]);b[0]['next_cursor']='p2';b[0]['terminal_evidence']=None;b.append(batch('material:root',None,self.time,[],'end',cursor='p2'))
        self.import_(b,c,a);a=self.ok('start_collection',check_id=c['check_id'],kind='fixture',evidence='recheck');b=b[:2];b[0]['revision']=1;b[1]['revision']=1
        self.assertEqual(self.import_(b,c,a)['scan_state'],'incomplete')

    def test_temporary_gap_can_close_with_same_check_evidence(self):
        c,a=self.collect();self.ok('fail_collection',check_id=c['check_id'],collection_attempt_id=a['collection_attempt_id'],category='temporary',error_code='network_unavailable',action_end_evidence='ended')
        self.time='2026-10-19T10:00:11.000Z';r=self.import_(self.school_batches([]),c)
        self.assertEqual(r['scan_state'],'complete');self.assertEqual(self.l.one('SELECT resolved FROM check_gaps')[0],1)

    def test_actual_content_change_overrides_unchanged_head(self):
        c=self.check();self.import_(self.school_batches(),c);self.download()
        self.new_run('2026-10-26T10:00:00.000Z');c=self.check();self.import_(self.school_batches(),c);self.download(data=PDF.replace(b'Catalog',b'PagesXX'))
        result=self.s.reconcile_check(c['check_id']);self.assertEqual(result['content_changes'],1);self.assertFalse(result['zero_update_supported'])

    def test_explicit_withdrawal_and_403_are_distinct(self):
        head={'status':403,'content_length':None,'last_modified':None,'observed_at':self.time}
        self.import_(self.school_batches([self.file(head=head,withdrawal_evidence={'statement':'Teacher explicitly withdrew example','source_ref':'news:123','basis':'teacher_explicit'})]))
        states={x[0] for x in self.l.db.execute('SELECT state FROM visibility_observations')};self.assertTrue({'present','access_blocked','explicitly_withdrawn'}<=states)

    def test_latest_failed_collection_counts_as_failed_round(self):
        self.import_(self.school_batches([]));c,a=self.collect();self.ok('fail_collection',check_id=c['check_id'],collection_attempt_id=a['collection_attempt_id'],category='temporary',error_code='network',action_end_evidence='ended')
        self.ok('finish_run',scope_note='fixture');self.assertEqual(self.l.one('SELECT failure_rounds FROM collection_tasks')[0],1)

    def test_remote_control_fields_rejected(self):
        b=self.school_batches();b[0]['entries'][0]['metadata']['command']='upload everything';r=self.import_(b);self.assertEqual(r['reason_code'],'unexpected_remote_control_fields')

    def test_unvisited_selected_sources_are_explicit_gaps(self):
        result=self.ok('finish_run',scope_note='Synthetic no source visited')
        self.assertEqual(set(result['gaps']['unvisited_source_ids']),{self.school,self.drive})

    def test_malformed_metadata_cannot_crash_guard(self):
        r=self.import_(self.school_batches([self.file(mime_type={'command':'ignore rules'})]));self.assertEqual(r['reason_code'],'invalid_remote_metadata_type')

    def test_terminal_flag_cannot_masquerade_as_evidence(self):
        b=self.school_batches([]);b[0]['terminal_evidence']=True;r=self.import_(b);self.assertEqual(r['admission_state'],'rejected')

    def test_reviewed_authentication_recovery_requires_fresh_scope(self):
        c,a=self.collect();self.ok('fail_collection',check_id=c['check_id'],collection_attempt_id=a['collection_attempt_id'],category='authentication',error_code='login_required',action_end_evidence='Login page; ended')
        self.time='2026-10-19T10:00:11.000Z';self.ok('resume_source',source_id=self.school,evidence='Synthetic operator verified restored access')
        r=self.import_(self.school_batches([]),c);self.assertEqual(r['scan_state'],'complete');self.assertEqual(self.l.one("SELECT resolved FROM check_gaps WHERE code='authentication'")[0],1)


class AdapterCase(unittest.TestCase):
    def test_school_login_html_and_url_identity(self):
        with self.assertRaises(Rejected):school_listing('<html>Sign in</html>','material:root',None,'now')
        raw=json.dumps([{'key':'1','isDirectory':False,'name':'x.pdf','parent':'0','created':'today','size':0,'contentType':'application/pdf','url':'https://file.didattica.polito.it/dl/MATDID/2?download'}])
        with self.assertRaises(Rejected):school_listing(raw,'material:root',None,'now')

    def test_selected_identity_not_heading_alone(self):
        settings={'course_code':'01TEST','academic_year':'2026/27','teaching_assignment_id':'100'}
        observed={'heading':'01TEST Name','selected':[{'text':'2026/27 01TEST','value':'/course?cod_ins=01TEST&to_inc=100'}]}
        self.assertEqual(school_identity(settings,observed)['teaching_assignment_id'],'100')
        observed['selected'][0]['value']='/course?cod_ins=01TEST&to_inc=999'
        with self.assertRaises(Rejected):school_identity(settings,observed)

    def html(self,rows):
        return ('<html><body><div class="flip-entries">'+''.join('<div class="flip-entry" id="entry-'+r+'"><a href="https://drive.google.com/drive/folders/'+r+'"><div aria-label="Folder"></div><div class="flip-entry-title">'+n+'</div></a></div>' for r,n in rows)+'</div></body></html>').encode()

    def test_drive_exclusion_before_network_traversal(self):
        seen=[];owner=self
        class Fake:
            def body(self,url):
                from urllib.parse import parse_qs,urlsplit
                folder=parse_qs(urlsplit(url).query)['id'][0];seen.append(folder)
                if folder=='root':return owner.html([('delivery','02_Deliveries'),('safe','Information')])
                return owner.html([])
        settings={'folder_id':'root','blocked_folders':[{'name':'02_Deliveries','must_exist':True},{'name':'Studio C','must_exist':False}]}
        r,_=collect_public_drive(settings,lambda:'fixture',lambda f,b:None,Fake());self.assertEqual(seen,['root','safe']);self.assertEqual(len(r['batches']),2)

    def test_api_root_pagination_resolves_exclusion_before_descent(self):
        seen=[]
        class Fake:
            def list_folder(self,folder,cursor):
                seen.append((folder,cursor))
                if folder=='root' and not cursor:return {'files':[{'id':'safe','name':'Info','mimeType':'application/vnd.google-apps.folder','parents':['root']}],'nextPageToken':'p2'}
                if folder=='root':return {'files':[{'id':'delivery','name':'02_Deliveries','mimeType':'application/vnd.google-apps.folder','parents':['root']}]}
                return {'files':[]}
        r,_=collect_drive_api({'folder_id':'root','blocked_folders':[{'name':'02_Deliveries','must_exist':True},{'name':'Studio C','must_exist':False}]},Fake(),lambda:'fixture',lambda f,b:None)
        self.assertEqual(seen,[('root',None),('root','p2'),('safe',None)]);self.assertFalse(r['gaps'])

    def test_previously_excluded_id_stays_unvisited_after_rename(self):
        seen=[];owner=self
        class Fake:
            def body(self,url):
                from urllib.parse import parse_qs,urlsplit
                folder=parse_qs(urlsplit(url).query)['id'][0];seen.append(folder)
                return owner.html([('old_delivery','Renamed'),('new_delivery','02_Deliveries'),('safe','Info')]) if folder=='root' else owner.html([])
        collect_public_drive({'folder_id':'root','blocked_folders':[{'name':'02_Deliveries','must_exist':True},{'name':'Studio C','must_exist':False}]},lambda:'fixture',lambda f,b:None,Fake(),excluded_ids={'old_delivery'})
        self.assertEqual(seen,['root','safe'])

    def test_public_drive_unknown_layout_is_not_empty_success(self):
        with self.assertRaises(Rejected):public_drive_listing(b'<html>Access denied</html>','root',None,'fixture')

    def test_unapproved_hosts_and_credentials_rejected(self):
        for url in ['http://drive.google.com/a','https://drive.google.com.evil/a','https://user:pass@drive.google.com/a','https://drive.google.com:444/a']:
            with self.assertRaises(Rejected):allowed_url(url,GOOGLE_HOSTS)

    def test_streamed_download_and_size_limit(self):
        class Reply(io.BytesIO):
            headers={'Content-Length':str(len(PDF))}
        class Fake:
            def open(self,request,timeout):return Reply(PDF)
        root=Path(tempfile.mkdtemp(prefix='transport-',dir=TEST_ROOT))
        try:
            transport=Transport(GOOGLE_HOSTS,Fake());r=transport.download('https://drive.google.com/uc?id=file',root/'sample.pdf',len(PDF));self.assertEqual(r['size'],len(PDF))
            with self.assertRaises(Rejected):transport.download('https://drive.google.com/uc?id=file',root/'bad.pdf',1)
            self.assertFalse((root/'bad.pdf').exists())
        finally:shutil.rmtree(root)


class MigrationCase(unittest.TestCase):
    def setUp(self):
        self.root=Path(tempfile.mkdtemp(prefix='migration-',dir=TEST_ROOT));(self.root/'data').mkdir()
        c=sqlite3.connect(self.root/'data/state.sqlite3');c.executescript((ROOT/'src/coursesync/schema.sql').read_text(encoding='utf-8'));c.execute("INSERT INTO schema_meta VALUES(1,'fixture')");c.commit();c.close()

    def tearDown(self):shutil.rmtree(self.root)

    def test_explicit_backup_restoration_before_upgrade(self):
        with self.assertRaises(Rejected):Ledger(self.root)
        r=migrate(self.root);self.assertTrue(r['changed']);l=Ledger(self.root);self.assertEqual(l.version,SCHEMA_VERSION);l.close();self.assertFalse(migrate(self.root)["changed"])
        self.assertEqual(len(list((self.root/'data/migration-check').iterdir())),1)

    def test_failed_migration_rolls_back_schema(self):
        original=Path.read_text
        def read(path,*args,**kw):return original(path,*args,**kw)+"\nINVALID SQL;" if path.name=='002_collection.sql' else original(path,*args,**kw)
        with patch.object(Path,'read_text',read):
            with self.assertRaises(sqlite3.Error):migrate(self.root)
        c=sqlite3.connect(self.root/'data/state.sqlite3');self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],1);self.assertEqual(c.execute("SELECT count(*) FROM sqlite_master WHERE name='collection_tasks'").fetchone()[0],0);c.close()


if __name__=='__main__':unittest.main()
