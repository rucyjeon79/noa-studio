import base64,copy,errno,io,json,stat,unittest
from types import SimpleNamespace
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from busan_on_recovery import *
from prepare_candidate import patch_comment,patch_notification,patch_dispatch

def keys():
    k=ec.generate_private_key(ec.SECP256R1())
    return {'public':base64.urlsafe_b64encode(k.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)).decode().rstrip('='),'private_pem':k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode()}
class FakeSFTP:
    def __init__(self):
        self.data={ROOT:(stat.S_IFDIR|0o755,b''),PRIVATE:(stat.S_IFDIR|0o700,b'')}
        for n in ['comment-queue','push-subscriptions']:self.data[PRIVATE+'/'+n]=(stat.S_IFDIR|0o700,b'')
        for n in REQUIRED:self.data[ROOT+'/'+n]=(stat.S_IFREG|0o644,b'<?php')
        self.set('activity-account.json',{'id':'busanjibuon','scope':'status-only','password':'fixture-not-production','agent_token':'fixture-not-production'})
        self.set('push-vapid.json',keys());self.set('comments-settings.json',{'enabled':True,'activated_at':1,'policy':'procedural-supplements-only-v1'})
        self.read_error=None;self.alias=None;self.operations=[]
    def set(self,n,v,mode=0o600):self.data[PRIVATE+'/'+n]=(stat.S_IFREG|mode,json.dumps(v).encode())
    def lstat(self,p):
        if p not in self.data:raise FileNotFoundError(errno.ENOENT,'synthetic')
        m,b=self.data[p];return SimpleNamespace(st_mode=m,st_size=len(b))
    def normalize(self,p):return '/wrong' if p==self.alias else p
    def open(self,p,m):
        self.operations.append(m);assert m=='rb'
        if p==self.read_error:raise FileNotFoundError(errno.ENOENT,'synthetic')
        return io.BytesIO(self.data[p][1])
class Preflight(unittest.TestCase):
    def test_preserves_bytes(self):
        s=FakeSFTP();before=copy.deepcopy(s.data);preflight(s);self.assertEqual(before,s.data);self.assertEqual(s.operations,['rb']*3)
    def test_missing_identity(self):
        s=FakeSFTP();del s.data[PRIVATE+'/activity-account.json'];self.assertRaisesRegex(Blocked,'not_visible_or_missing:activity-account.json',preflight,s);self.assertFalse(s.operations)
    def test_open_fails_after_lstat(self):
        s=FakeSFTP();s.read_error=PRIVATE+'/activity-account.json';self.assertRaisesRegex(Blocked,'not_visible_or_missing:activity-account.json',preflight,s)
    def test_missing_vapid_no_regeneration(self):
        s=FakeSFTP();del s.data[PRIVATE+'/push-vapid.json'];before=copy.deepcopy(s.data);self.assertRaisesRegex(Blocked,'push-vapid.json',preflight,s);self.assertEqual(before,s.data)
    def test_bad_mode(self):
        s=FakeSFTP();s.set('activity-account.json',{},0o644);self.assertRaisesRegex(Blocked,'unsafe_mode',preflight,s)
    def test_symlink(self):
        s=FakeSFTP();s.data[PRIVATE+'/activity-account.json']=(stat.S_IFLNK|0o777,b'test');self.assertRaisesRegex(Blocked,'wrong_type',preflight,s)
    def test_alias(self):
        s=FakeSFTP();s.alias=PRIVATE;self.assertRaisesRegex(Blocked,'path_mismatch',preflight,s)
    def test_bad_json(self):
        s=FakeSFTP();s.data[PRIVATE+'/activity-account.json']=(stat.S_IFREG|0o600,b'{');self.assertRaisesRegex(Blocked,'invalid_json',preflight,s)
    def test_wrong_identity(self):
        s=FakeSFTP();s.set('activity-account.json',{'id':'admin','scope':'status-only','password':'fake','agent_token':'fake'});self.assertRaisesRegex(Blocked,'invalid_activity_identity',preflight,s)
    def test_mismatched_keys(self):
        s=FakeSFTP();k=keys();k['public']=keys()['public'];s.set('push-vapid.json',k);self.assertRaisesRegex(Blocked,'mismatched_existing_vapid',preflight,s)
    def test_missing_worker_file(self):
        s=FakeSFTP();del s.data[ROOT+'/busan-assistant/recovery-lib.php'];self.assertRaisesRegex(Blocked,'recovery-lib.php',preflight,s)
    def test_missing_settings(self):
        s=FakeSFTP();del s.data[PRIVATE+'/comments-settings.json'];self.assertRaisesRegex(Blocked,'comments-settings.json',preflight,s)
    def test_disabled_setting_preserved(self):
        s=FakeSFTP();s.set('comments-settings.json',{'enabled':False,'activated_at':1,'policy':'procedural-supplements-only-v1'});self.assertFalse(preflight(s)[2]['enabled'])
class Execution(unittest.TestCase):
    def run_case(self,variant):
        calls=[];sent=[];job={'claim':'a'*32};key=keys()
        def call(path,body=None,diagnostic=None):
            calls.append((path,body,diagnostic))
            if path=='activity.php':return {'activity_member':{'id':'busanjibuon','level':10},'scopes':['status:read']}
            if path=='comment-worker.php':return {'protocol':'old' if variant=='old' else 'busan-recovery-v1'} if diagnostic else {'processed':False}
            if body['action']=='health':return {'protocol':'busan-recovery-v1','ready':True,'held_claims':0}
            if body['action']=='pull':return {'jobs':[{},job] if variant=='unclaimed' else [job,job] if variant=='duplicate' else [job]}
            if variant=='lost_ack':raise Blocked('unconfirmed_response')
            return {'acknowledged':True,'matched':1}
        def deliver(j,k):sent.append(j);return {'claim':j['claim'],'ok':True,'http':201}
        if variant=='ok':self.assertEqual(execute({},key,{'enabled':True},call,deliver,lambda _:None)['provider_accepted'],1)
        else:
            with self.assertRaises(Blocked):execute({},key,{'enabled':True},call,deliver,lambda _:None)
        return calls,sent
    def test_protocol_gate(self):
        calls,sent=self.run_case('old');self.assertFalse(sent);self.assertEqual(len(calls),3)
    def test_unclaimed_rejected_before_send(self):self.assertFalse(self.run_case('unclaimed')[1])
    def test_duplicate_rejected_before_send(self):self.assertFalse(self.run_case('duplicate')[1])
    def test_lost_ack_not_retried(self):self.assertEqual(len(self.run_case('lost_ack')[1]),1)
    def test_success(self):self.assertEqual(len(self.run_case('ok')[1]),1)
class Patches(unittest.TestCase):
    def test_missing_anchors_fail(self):
        for fn in (patch_comment,patch_notification,patch_dispatch):self.assertRaises(ValueError,fn,'unknown newer source')
    def test_dispatch_dedup_field(self):
        src="result={k:job[k] for k in ['id','generation','cursor','news_cursor','slot','incident'] if k in job}\ndef main():\n    pass\n"
        p=patch_dispatch(src);self.assertIn("'incident','claim'",p);self.assertNotIn('def main():',p)
if __name__=='__main__':unittest.main()
