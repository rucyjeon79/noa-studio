"""Inspect existing Busan dependencies independently. Never provision or send."""
import hmac
import os
import socket
import stat
import paramiko
from busan_readonly_check import configuration, fingerprint, PORT
from busan_on_recovery import (ROOT, PRIVATE, REQUIRED, inspect, read_json,
                               validate_keys, api_call, Blocked)

def audit(s):
    # Report only known account paths. An SFTP jail may expose a different root.
    print('home mapping', {ROOT:'web',PRIVATE.rsplit('/',1)[0]:'account','/':'jail'}.get(s.normalize('.'),'other'))
    for label,path in [('configured_web',ROOT),('configured_private',PRIVATE),
                       ('relative_web','html'),('relative_private','busan-assistant-private'),
                       ('jail_web','/html'),('jail_private','/busan-assistant-private'),
                       ('current_common','common.php')]:
        try:
            info=s.lstat(path)
            print(label,'directory' if stat.S_ISDIR(info.st_mode) else 'file_or_link')
        except OSError as exc:
            print(label,'errno',exc.errno)
    for label,path in [('home','.'),('web',ROOT),('private',PRIVATE)]:
        try:
            names=set(s.listdir(path))
            known={'html','www','public_html','htdocs','busan-assistant-private','common.php',
                   'busan-assistant','activity-account.json','push-vapid.json','ai-chat.json',
                   'comments-settings.json','comment-queue','push-subscriptions'}
            print('listing',label,'count',len(names),'expected',sorted(names & known))
        except OSError as exc:
            print('listing',label,'errno',exc.errno)
        try:
            print('stat',label,oct(stat.S_IMODE(s.stat(path).st_mode)))
        except OSError as exc:
            print('stat',label,'errno',exc.errno)
    owner = None
    errors = []
    def check(name, operation):
        try:
            operation()
            print(name, 'verified')
        except Exception as exc:
            errors.append(name)
            print(name, str(exc) if isinstance(exc, Blocked) else type(exc).__name__)

    check('web',lambda:inspect(s,ROOT,stat.S_ISDIR))
    try:
        owner=inspect(s,PRIVATE,stat.S_ISDIR)
    except Blocked as exc:
        print('private',str(exc))
        errors.append('private')

    def config(name):
        if owner is None:
            raise Blocked('private_unavailable')
        path = PRIVATE+'/'+name
        if s.lstat(path).st_uid != owner.st_uid:
            raise Blocked('owner_mismatch')
        return read_json(s,path)

    def actor():
        identity=config('activity-account.json')
        if identity.get('id')!='busanjibuon' or identity.get('scope')!='status-only':
            raise Blocked('identity_mismatch')
        response=api_call(identity,'activity.php')
        member=response.get('activity_member',{})
        if member.get('id')!='busanjibuon' or member.get('level')!=10 or 'status:read' not in response.get('scopes',[]):
            raise Blocked('php_actor_unverified')

    check('activity',actor)
    check('vapid',lambda:validate_keys(config('push-vapid.json')))
    check('comments-settings',lambda:config('comments-settings.json'))
    check('ai-chat',lambda:config('ai-chat.json'))
    for name in ('comment-queue','push-subscriptions'):
        check(name,lambda:inspect(s,PRIVATE+'/'+name,stat.S_ISDIR,0o700))
    for name in REQUIRED:
        check(name,lambda:inspect(s,ROOT+'/'+name,stat.S_ISREG,max_size=4194304))
    if errors:
        raise SystemExit('incomplete readiness')

def main():
    host,user,password,pin=configuration(os.environ)
    for domain in ('skhnslu-busan.com','rucyjeon79.dothome.co.kr'):
        addresses={entry[4][0] for entry in socket.getaddrinfo(domain,443,type=socket.SOCK_STREAM)}
        print(domain,'matches configured host',host in addresses)
    with socket.create_connection((host,PORT),timeout=15) as sock,paramiko.Transport(sock) as transport:
        transport.get_security_options().key_types=('ssh-ed25519',)
        transport.start_client(timeout=20)
        if not hmac.compare_digest(fingerprint(transport.get_remote_server_key()),pin):
            raise SystemExit('host key mismatch')
        transport.auth_password(user,password,fallback=False)
        # Compare the SSH shell view with SFTP without reading any credentials.
        # Only fixed account paths, and only boolean access results leave the host.
        try:
            with transport.open_session(timeout=15) as ch:
                ch.settimeout(15)
                ch.exec_command("for p in html html/common.php busan-assistant-private busan-assistant-private/activity-account.json; do if test -r \"$HOME/$p\"; then echo readable; else echo unavailable; fi; done")
                lines=ch.makefile('rb').read(1024).splitlines()
                if len(lines)==4 and all(x in (b'readable',b'unavailable') for x in lines):
                    print('SSH shell web/common/private/actor readable', [x==b'readable' for x in lines])
                else:
                    notice=b' '.join(lines+[ch.makefile_stderr('rb').read(1024)]).lower()
                    markers=[k for k in ('disabled','restricted','denied','sftp only','not available','not allowed','not found','permission','blocked','shell','login','access','expired') if k.encode() in notice]
                    print('SSH shell view unconfirmed',ch.recv_exit_status(),markers)
        except Exception as exc:
            print('SSH shell check unavailable',type(exc).__name__)
        with paramiko.SFTPClient.from_transport(transport) as s:
            s.get_channel().settimeout(20)
            audit(s)

if __name__=='__main__':
    main()
