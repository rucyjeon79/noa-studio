"""One authorized Busan deployment. Existing SFTP, pinned preimages and rollback."""
import os,sys,socket,hmac,stat,hashlib,json,re,secrets,subprocess,tempfile,time,urllib.request
from pathlib import Path
import paramiko
from busan_readonly_check import configuration,fingerprint,PORT,ROOT
BASE=Path(__file__).resolve().parents[1]/'deploy/busan/member-grades'
HASHES={"lib/common.lib.php":"5638bbe8bc4e60294c2f81172c45664c591bc8f00f93a0a79ecd688bb4e033e2","adm/admin.lib.php":"b81df7c8ef2bb8f581473afe7fc9476978087fc4dc73c0c8bc29a11f57199610","adm/admin.menu200.php":"a16f8ce61607e81e2a977e18cd0d0a6522d9dfe8ebf81503b3754ad45e26414f","extend/uxc_comment.extend.php":"0f9bce72ab1e9e67d8920e1f7e71c253914a1aba5cb51c59fe3268b0d8aee3ab","theme/UXC_Flarumix/skin/board/uxc_list/view.skin.php":"eb4f524afdfdcd477a3dab8326fe3117ac7e9310aeac3f0118a9e5ef9bdbcd24","theme/UXC_Flarumix/skin/board/uxc_list/view_comment.skin.php":"8b0b7aaf8c68e4519af5652d60a2336a8409827d459093e578f9033edb50b7e1","theme/UXC_Flarumix/skin/board/uxc_webzine/view.skin.php":"6477e43fbceae21d48f39b7ce1ae07d809728c94b04c3091151ffd41d1074baa","theme/UXC_Flarumix/skin/board/uxc_webzine/view_comment.skin.php":"70baeecb9f13fe7dd4b53cdd90225d7bd0b8622f1d61ee73f44182f83b6a526a","theme/UXC_Flarumix/skin/board/uxc_gallery/list.skin.php":"df9125c8e012a66aa18640852a165a7a8b7ae6c71d8a2ff786428afb34039f65","theme/UXC_Flarumix/skin/board/uxc_gallery/view.skin.php":"9a620783c48ac07a944cf8720d9160261114dcb58a52d71c6fdc11a32864118a","theme/UXC_Flarumix/skin/board/uxc_gallery/view_comment.skin.php":"70baeecb9f13fe7dd4b53cdd90225d7bd0b8622f1d61ee73f44182f83b6a526a","skin/board/basic/view.skin.php":"cd2caf574177a3e3fd243f644a3aa11da9b2f3608d5ef7bdc828966941f0156e","skin/board/basic/view_comment.skin.php":"d7be7435a9eeef94aed6fa2ffa344b75e958aa6caa5239aac64ee27776d479dc","skin/board/gallery/view.skin.php":"0ed4cd8622fe1d18fd319d8da76fe12296b5dc27714cdad22f19f99da929dd78","skin/board/gallery/view_comment.skin.php":"b9c732e1c6c4e6e3482d2d597533e9cddff1be30d64301a9de8319a28d84819c"}
NEW={'extend/busan-member-grade.extend.php':'busan-member-grade.extend.php','adm/busan_member_grade.php':'busan_member_grade.php'}
def sha(b):return hashlib.sha256(b).hexdigest()
def once(src,old,new,p):
    if src.count(old)!=1:raise RuntimeError('anchor mismatch '+p)
    return src.replace(old,new,1)
def wrap(old,expr):
    return "<?php if (!function_exists('busan_grade_marked') || !busan_grade_marked("+expr+")) { ?>"+old+"<?php } ?>"
def patch(p,b):
    s=b.decode('utf-8')
    if p=='adm/admin.lib.php':
        old=r'        $str .= ">{$i}</option>\n";'
        new=r'        $str .= ">" . (function_exists("busan_grade_option") ? busan_grade_option($i) : $i) . "</option>\n";'
        s=once(s,old,new,p)
    elif p=='adm/admin.menu200.php':
        old="    array('200100', '회원관리', G5_ADMIN_URL . '/member_list.php', 'mb_list'),"
        new=old+"\n    array('200110', '회원등급 관리', G5_ADMIN_URL . '/busan_member_grade.php', 'mb_grade'),"
        s=once(s,old,new,p)
    elif p=='lib/common.lib.php':
        old='    $str = \'<span class="sv_wrap">\';'+"\n    $str .= $items['name_tag_open']"
        new="    if (function_exists('busan_grade_sideview')) {\n        $items = busan_grade_sideview($items, array('mb_id'=>$mb_id,'name'=>$name,'bo_table'=>$bo_table));\n    }\n"+old
        s=once(s,old,new,p)
    elif p=='extend/uxc_comment.extend.php':
        old="$html .= '<div class=\"profile_img\">' . get_member_profile_img($comments[$i]['mb_id']) . '</div>';"
        new="$busan_grade_comment = function_exists('busan_grade_comment_name') ? busan_grade_comment_name($comments[$i], $board['bo_table'] ?? '') : null;\n        if ($busan_grade_comment === null) "+old
        s=once(s,old,new,p)
        old="$html .= '<span class=\"sv_wrap\">' . htmlspecialchars(get_text($comments[$i]['wr_name']), ENT_QUOTES, 'UTF-8') . '</span>';"
        new="$html .= '<span class=\"sv_wrap\">' . ($busan_grade_comment ?? htmlspecialchars(get_text($comments[$i]['wr_name']), ENT_QUOTES, 'UTF-8')) . '</span>';"
        s=once(s,old,new,p)
    elif p.endswith('/view.skin.php'):
        old='<div class="'+('pfImg' if p.startswith('theme/') else 'pf_img')+'"><?php echo get_member_profile_img($view[\'mb_id\']) ?></div>'
        s=once(s,old,wrap(old,"$view['name']"),p)
    elif p.endswith('/view_comment.skin.php'):
        cls='profile_img' if p.startswith('theme/') else 'pf_img'
        variants=["<div class=\""+cls+"\"><?php echo get_member_profile_img($list[$i]['mb_id']); ?></div>","<div class=\""+cls+"\"><?php echo get_member_profile_img($list[$i]['mb_id']) ?></div>"]
        old=[x for x in variants if s.count(x)==1]
        if len(old)!=1:raise RuntimeError('comment image anchor '+p)
        s=once(s,old[0],wrap(old[0],"$list[$i]['name']"),p)
    elif p.endswith('/uxc_gallery/list.skin.php'):
        old='<span class="user round-circle"><?php echo get_member_profile_img($list[$i][\'mb_id\'] ?? \'\') ?></span>'
        s=once(s,old,wrap(old,"$list[$i]['name']"),p)
    else:raise RuntimeError('unexpected target')
    return s.encode('utf-8')
def test(candidates):
    with tempfile.TemporaryDirectory() as d:
        d=Path(d)
        for p,b in candidates.items():
            f=d/p.replace('/','__');f.write_bytes(b)
            subprocess.run(['php','-l',str(f)],check=True,stdout=subprocess.DEVNULL)
        print('PHP_LINT_PASS',len(candidates),flush=True)
        s=candidates['adm/admin.lib.php'].decode()
        m=re.search(r'^function get_member_level_select\([^\n]+\)\s*\{.*?^\}',s,re.M|re.S)
        assert m
        fixture=d/'fixture.php'
        fixture.write_text("<?php\n"+m.group(0)+r'''
define('_GNUBOARD_',true);
define('G5_DATA_PATH',__DIR__.'/testdata');
define('G5_DATA_URL','https://example.invalid/data');
function get_member($id,$fields) { return ['mb_id'=>$id,'mb_level'=>(int)substr($id,1),'mb_nick'=>'테스트','mb_name'=>'테스트']; }
function get_mb_icon_name($id) { return $id; }
function get_member_profile_img($id,$w,$h,$alt) { return '<img src="/default.jpg" alt="프로필 사진">'; }
function cut_str($name,$n) { return $name; }
function must($v,$name) { if (!$v) { fwrite(STDERR,"FAIL $name\n"); exit(2); } echo "PASS $name\n"; }
$is_member=true;$board=['bo_table'=>'free','bo_subject'=>'자유게시판','bo_use_sideview'=>1];$config=[];
require __DIR__.'/extend__busan-member-grade.extend.php';
$x=get_member_level_select('mb_level',1,10,8);
must(strpos($x,'value="7">7 - 지부장')!==false,'grade_7');
must(strpos($x,'value="8" selected="selected">8 - 조합 집행부')!==false,'grade_8_selected_numeric');
must(substr_count($x,'<option value=')===10,'ten_options');
for($i=1;$i<=10;$i++) {
    $p=busan_grade_parts('u'.$i,'테스트','free');
    must($p!==null && isset($p['busan_badge'],$p['busan_photo'],$p['name']),'identity_'.$i);
    must(($p['busan_role']!=='')===($i>=4),'role_threshold_'.$i);
    $h=implode(' ',$p);
    must(strpos($h,'busan-grade-identity')<strpos($h,'busan-grade-photo') && strpos($h,'busan-grade-photo')<strpos($h,'테스트'),'order_'.$i);
}
$old=['name_tag'=>['name'=>'익명'],'menus'=>['profile'=>'existing']];
must(busan_grade_sideview($old,['mb_id'=>'u7','name'=>'익명','bo_table'=>'free'])===$old,'masked_name_unchanged');
$board=['bo_table'=>'minwon','bo_subject'=>'민원(익명)','bo_use_sideview'=>1];
must(busan_grade_parts('u7','테스트','minwon')===null,'anonymous_board_unchanged');
$board=['bo_table'=>'free','bo_subject'=>'자유게시판','bo_use_sideview'=>0];
must(busan_grade_parts('u7','테스트','free')===null,'disabled_sideview_unchanged');
$board['bo_use_sideview']=1;$is_member=false;
must(busan_grade_parts('u7','테스트','free')===null,'guest_unchanged');
$is_member=true;
must(busan_grade_parts('','테스트','free')===null,'unregistered_unchanged');
must(busan_grade_parts('u7','다른 사람','free')===null,'name_mismatch_unchanged');
must(!busan_grade_valid_label('<script>'),'reject_markup');
must(busan_grade_valid_label('조합 집행부'),'valid_korean_label');
''')
        subprocess.run(['php',str(fixture)],check=True)
def http_check():
    for path in ('/','/bbs/login.php'):
        req=urllib.request.Request('https://skhnslu-busan.com'+path+'?busan_grade_verify='+secrets.token_hex(5),headers={'User-Agent':'Mozilla/5.0','Cache-Control':'no-cache'})
        with urllib.request.urlopen(req,timeout=25) as r:
            data=r.read(1500000)
            if r.status!=200 or len(data)<500 or re.search(rb'(Fatal error:|Parse error:|Uncaught Error:)',data,re.I):raise RuntimeError('live HTTP verification '+path)
            print('LIVE_HTTP',path,r.status,len(data),flush=True)
def main():
    host,user,password,pin=configuration(os.environ)
    with socket.create_connection((host,PORT),timeout=15) as sock,paramiko.Transport(sock) as t:
        t.get_security_options().key_types=('ssh-ed25519',);t.start_client(timeout=20)
        assert hmac.compare_digest(fingerprint(t.get_remote_server_key()),pin)
        t.auth_password(user,password,fallback=False)
        with paramiko.SFTPClient.from_transport(t) as s:
            s.get_channel().settimeout(25)
            assert s.normalize(ROOT)==ROOT and stat.S_ISDIR(s.lstat(ROOT).st_mode)
            def read(p):
                a=s.lstat(p)
                assert s.normalize(p)==p and stat.S_ISREG(a.st_mode) and a.st_size<2000000
                with s.open(p,'rb') as f:return f.read()
            original={};candidate={};modes={}
            for p,name in NEW.items():
                dst=ROOT+'/'+p
                try:s.lstat(dst);raise RuntimeError('existing unmanaged target '+p)
                except FileNotFoundError:pass
                assert s.normalize(os.path.dirname(dst))==os.path.dirname(dst)
                original[p]=None;candidate[p]=(BASE/name).read_bytes();modes[p]=0o644
            for p,hash0 in HASHES.items():
                dst=ROOT+'/'+p;b=read(dst)
                if sha(b)!=hash0:raise RuntimeError('preimage changed '+p)
                original[p]=b;candidate[p]=patch(p,b);modes[p]=stat.S_IMODE(s.lstat(dst).st_mode)
            test(candidate)
            private=os.path.dirname(ROOT)+'/busan-assistant-private'
            assert s.normalize(private)==private and stat.S_ISDIR(s.lstat(private).st_mode)
            back=private+'/member-grades-backup-'+str(int(time.time()))+'-'+secrets.token_hex(4)
            s.mkdir(back,0o700)
            def write_new(path,b,mode):
                with s.open(path,'wx') as f:f.write(b)
                s.chmod(path,mode)
                assert read(path)==b
            def atomic(dest,b,mode):
                tmp=dest+'.grade-'+secrets.token_hex(6)+'.tmp'
                try:
                    write_new(tmp,b,mode)
                    s.posix_rename(tmp,dest)
                    assert read(dest)==b
                finally:
                    try:s.remove(tmp)
                    except FileNotFoundError:pass
            for p,b in original.items():
                if b is not None:write_new(back+'/'+p.replace('/','__'),b,0o600)
            manifest={p:{'old':None if original[p] is None else sha(original[p]),'new':sha(b),'mode':modes[p]} for p,b in candidate.items()}
            write_new(back+'/manifest.json',json.dumps(manifest).encode(),0o600)
            print('BACKUP_VERIFIED',len(original),flush=True)
            changed=[]
            try:
                for p,b in candidate.items():
                    dest=ROOT+'/'+p
                    if original[p] is not None:
                        assert read(dest)==original[p]
                    else:
                        try:s.lstat(dest);raise RuntimeError('concurrent new file '+p)
                        except FileNotFoundError:pass
                    changed.append(p);atomic(dest,b,modes[p])
                    print('APPLIED',p,sha(b),flush=True)
                for p,b in candidate.items():assert read(ROOT+'/'+p)==b
                http_check()
            except Exception:
                for p in reversed(changed):
                    dst=ROOT+'/'+p
                    if original[p] is None:
                        try:
                            if read(dst)==candidate[p]:s.remove(dst)
                        except FileNotFoundError:pass
                    else:
                        old=original[p]
                        current=read(dst)
                        if current==candidate[p]:atomic(dst,old,modes[p])
                        elif current!=old:raise RuntimeError('rollback concurrent conflict '+p)
                print('ROLLBACK_COMPLETE',flush=True);raise
            print('BUSAN_GRADE_RELEASE',json.dumps({'matches':len(candidate),'source_readback':True,'http_smoke':True,'db_mutations':0,'schedule_changes':0}),flush=True)
if __name__=='__main__':main()
