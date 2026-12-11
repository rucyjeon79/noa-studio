"""Busan ON worker candidate. No SFTP writes, no credential provisioning.
Only run after separately approved server-side recovery patch is verified.
"""
import base64, errno, hmac, json, os, socket, stat, tempfile
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

PRIVATE = '/hosting/rucyjeon79/busan-assistant-private'
ROOT = '/hosting/rucyjeon79/html'
ORIGIN = 'https://skhnslu-busan.com'
REQUIRED = ('common.php','bbs/write_comment_update.php','busan-assistant/activity.php',
            'busan-assistant/comment-worker.php','busan-assistant/persona.php',
            'busan-assistant/notification-api.php','busan-assistant/notification-lib.php',
            'busan-assistant/notification-member-preferences.php',
            'busan-assistant/recovery-lib.php','extend/busan-on.extend.php')
class Blocked(RuntimeError): pass

def inspect(s,path,kind,mode=None,max_size=None):
    label=path.rsplit('/',1)[-1]
    try:
        a=s.lstat(path)
        if s.normalize(path)!=path: raise Blocked('path_mismatch:'+label)
    except OSError as e:
        reason={errno.ENOENT:'not_visible_or_missing',errno.EACCES:'permission_denied',errno.EPERM:'permission_denied'}.get(e.errno,'sftp_io')
        raise Blocked(reason+':'+label) from None
    if not kind(a.st_mode): raise Blocked('wrong_type:'+label)
    if mode is not None and stat.S_IMODE(a.st_mode)!=mode: raise Blocked('unsafe_mode:'+label)
    if max_size is not None and not 0<a.st_size<=max_size: raise Blocked('invalid_size:'+label)
    return a

def read_json(s,path):
    label=path.rsplit('/',1)[-1]
    a=inspect(s,path,stat.S_ISREG,0o600,8192)
    try:
        with s.open(path,'rb') as f: raw=f.read(8193)
    except OSError as e:
        raise Blocked(('not_visible_or_missing' if e.errno==errno.ENOENT else 'read_denied_or_io')+':'+label) from None
    if len(raw)!=a.st_size or len(raw)>8192: raise Blocked('file_changed:'+label)
    try: row=json.loads(raw)
    except (ValueError,UnicodeError): raise Blocked('invalid_json:'+label) from None
    if not isinstance(row,dict): raise Blocked('invalid_json:'+label)
    return row

def validate_keys(keys):
    try:
        key=serialization.load_pem_private_key(keys['private_pem'].encode(),password=None)
        if not isinstance(key,ec.EllipticCurvePrivateKey) or not isinstance(key.curve,ec.SECP256R1): raise ValueError()
        pub=key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
        if not hmac.compare_digest(base64.urlsafe_b64encode(pub).decode().rstrip('='),keys['public']): raise ValueError()
    except Exception: raise Blocked('invalid_or_mismatched_existing_vapid') from None

def preflight(s):
    inspect(s,ROOT,stat.S_ISDIR)
    inspect(s,PRIVATE,stat.S_ISDIR,0o700)
    # First diagnose the actual failing dependency. Do not search for secrets elsewhere.
    identity=read_json(s,PRIVATE+'/activity-account.json')
    if identity.get('id')!='busanjibuon' or identity.get('scope')!='status-only' or any(not isinstance(identity.get(k),str) or not identity[k] for k in ('password','agent_token')): raise Blocked('invalid_activity_identity')
    keys=read_json(s,PRIVATE+'/push-vapid.json');validate_keys(keys)
    settings=read_json(s,PRIVATE+'/comments-settings.json')
    if type(settings.get('enabled')) is not bool or type(settings.get('activated_at')) is not int or settings.get('activated_at',0)<=0 or settings.get('policy')!='procedural-supplements-only-v1': raise Blocked('invalid_comments_settings')
    for name in ('comment-queue','push-subscriptions'):inspect(s,PRIVATE+'/'+name,stat.S_ISDIR,0o700)
    for name in REQUIRED:inspect(s,ROOT+'/'+name,stat.S_ISREG,max_size=4*1024*1024)
    return identity,keys,settings

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def api_call(identity,path,body=None,diagnostic=None):
    # Never redirect credentials or log raw bodies/exception messages.
    if path not in ('activity.php','comment-worker.php','notification-api.php'):raise Blocked('invalid_endpoint')
    hdr={'X-Busan-Agent-Token':identity['agent_token'],'Content-Type':'application/json'}
    if diagnostic:hdr['X-Busan-Diagnostic']=diagnostic
    req=Request(ORIGIN+'/busan-assistant/'+path,data=None if body is None else json.dumps(body).encode(),headers=hdr)
    try:
        with build_opener(NoRedirect()).open(req,timeout=60) as r:
            raw=r.read(2000001)
            if len(raw)>2000000:raise Blocked('oversized_response:'+path)
            res=json.loads(raw)
            if not isinstance(res,dict):raise Blocked('invalid_response:'+path)
            return res
    except HTTPError as e:raise Blocked('http_'+str(e.code)+':'+path) from None
    except Blocked:raise
    except Exception:raise Blocked('unconfirmed_response:'+path) from None

def execute(identity,keys,settings,call,deliver,validate_signer):
    activity=call('activity.php')
    actor=activity.get('activity_member',{})
    if actor.get('id')!='busanjibuon' or actor.get('level')!=10 or 'status:read' not in activity.get('scopes',[]):raise Blocked('actor_not_verified')
    c=call('comment-worker.php',{},'recovery-health-v1')
    p=call('notification-api.php',{'action':'health'})
    if c.get('protocol')!='busan-recovery-v1' or p.get('protocol')!='busan-recovery-v1' or p.get('ready') is not True:raise Blocked('server_patch_or_push_not_ready')
    with tempfile.TemporaryDirectory() as d:
        keyfile=Path(d)/'vapid.pem'
        with os.fdopen(os.open(keyfile,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:f.write(keys['private_pem'])
        validate_signer(keyfile)
        if settings['enabled']:
            for _ in range(5):
                result=call('comment-worker.php',{})
                if result.get('status') in ('uncertain','native_rejected','blocked'):raise Blocked('comment_needs_review')
                if result.get('busy'):raise Blocked('comment_worker_busy')
                if not result.get('processed'):break
        jobs=call('notification-api.php',{'action':'pull'}).get('jobs')
        if not isinstance(jobs,list) or len(jobs)>200:raise Blocked('invalid_job_batch')
        seen=set()
        for j in jobs:
            if not isinstance(j,dict) or not isinstance(j.get('claim'),str) or len(j['claim'])!=32 or any(c not in '0123456789abcdef' for c in j['claim']) or j['claim'] in seen:raise Blocked('unclaimed_or_duplicate_job')
            seen.add(j['claim'])
        # Sequential sends; each durable claim exists before provider contact.
        sent=held=0
        for j in jobs:
            result=deliver(j,keyfile)
            if not isinstance(result,dict) or result.get('claim')!=j['claim']:raise Blocked('invalid_delivery_receipt')
            ack=call('notification-api.php',{'action':'ack','results':[result]})
            if ack.get('acknowledged') is not True or ack.get('matched')!=1:raise Blocked('push_ack_unconfirmed')
            if result.get('ok') is True and type(result.get('http')) is int and 200<=result['http']<300:sent+=1
            elif not result.get('expired') and not result.get('deferred'):held+=1
        final=call('notification-api.php',{'action':'health'})
        if type(final.get('held_claims')) is not int or final['held_claims']<0:raise Blocked('held_claim_count_unverified')
        return {'claimed':len(jobs),'provider_accepted':sent,'held_for_review':max(held,final['held_claims'])}

def main():
    import paramiko
    from busan_readonly_check import configuration,fingerprint,PORT,ROOT as PIN_ROOT
    from busan_push_dispatch import deliver,validate_signer
    try:
        if PIN_ROOT!=ROOT:raise Blocked('configured_root_mismatch')
        host,user,password,pin=configuration(os.environ)
        with socket.create_connection((host,PORT),timeout=15) as sock, paramiko.Transport(sock) as t:
            t.banner_timeout=15;t.auth_timeout=15;t.get_security_options().key_types=('ssh-ed25519',)
            t.start_client(timeout=20)
            if not hmac.compare_digest(fingerprint(t.get_remote_server_key()),pin):raise Blocked('host_key_mismatch')
            t.auth_password(user,password,fallback=False)
            if not t.is_authenticated():raise Blocked('authentication_incomplete')
            with paramiko.SFTPClient.from_transport(t) as s:
                s.get_channel().settimeout(25)
                identity,keys,settings=preflight(s)
        result=execute(identity,keys,settings,lambda path,body=None,diagnostic=None:api_call(identity,path,body,diagnostic),deliver,validate_signer)
        print(json.dumps({'status':'verified',**result}))
        return 2 if result['held_for_review'] else 0
    except Blocked as e:print(json.dumps({'status':'blocked','reason':str(e)}));return 2
    except Exception as e:print(json.dumps({'status':'blocked','reason':type(e).__name__}));return 2
if __name__=='__main__':raise SystemExit(main())
