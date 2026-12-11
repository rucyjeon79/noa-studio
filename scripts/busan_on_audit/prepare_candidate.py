"""Offline builder: read a pinned checkout and optionally a separately acquired live source snapshot.
Never connects to hosting, never runs git, never writes into the input checkout.
"""
import argparse,base64,hashlib,io,json,re,zipfile
from pathlib import Path
BASE='b749880a7fba704739500a37583d3c149e18f333'
BLOB='a9782c08205c4725b6b23faf7cafa950f3de1cb3'
HERE=Path(__file__).resolve().parent

def replace(s,old,new):
    if s.count(old)!=1:raise ValueError('source anchor mismatch: '+old[:100])
    return s.replace(old,new,1)

def patch_comment(s):
    s=replace(s,"require __DIR__.'/persona.php';","require __DIR__.'/persona.php';\nrequire_once __DIR__.'/recovery-lib.php';")
    s=replace(s,"if(($_SERVER['HTTP_X_BUSAN_DIAGNOSTIC']??'')==='ai-health-v1'){","if(($_SERVER['HTTP_X_BUSAN_DIAGNOSTIC']??'')==='recovery-health-v1')worker_done(['protocol'=>'busan-recovery-v1']);\nif(($_SERVER['HTTP_X_BUSAN_DIAGNOSTIC']??'')==='ai-health-v1'){")
    s=replace(s,"$lock=fopen($private.'/comment-worker.lock','c');\nchmod($private.'/comment-worker.lock',0600);\nif(!$lock||!flock($lock,LOCK_EX|LOCK_NB))", "$lockPath=$private.'/comment-worker.lock';\nif(is_link($lockPath))worker_done(['processed'=>false,'status'=>'blocked']);\n$oldMask=umask(0077);$lock=fopen($lockPath,'c');umask($oldMask);\nif(!$lock||!chmod($lockPath,0600)||!flock($lock,LOCK_EX|LOCK_NB))")
    s=replace(s,"($data['status']??'')==='pending'","in_array($data['status']??'',['posting','pending'],true)")
    s=replace(s,"file_put_contents($jobPath,json_encode($job),LOCK_EX);\n    worker_done", "br_atomic_json($jobPath,$job);\n    worker_done")
    s=replace(s,"$write_table=$g5['write_prefix'].$bo_table;\n$write=get_write", """$write_table=$g5['write_prefix'].$bo_table;
if(!preg_match('/^[a-zA-Z0-9_]+$/D',$write_table))worker_finish('invalid');
if(($job['status']??'')==='posting'){
    $proof=sql_fetch("SELECT wr_id FROM {$write_table} WHERE wr_parent={$wr_id} AND wr_is_comment=1 AND mb_id='busanjibuon' AND wr_1='busan_on_supplement_v1' ORDER BY wr_id DESC LIMIT 1",false);
    $job=br_comment_reconcile($job,empty($proof['wr_id'])?null:(int)$proof['wr_id']);
    br_atomic_json($jobPath,$job);
    worker_done(['processed'=>true,'status'=>$job['status'],'comment_id'=>$job['comment']??0]);
}
$write=get_write""")
    s=replace(s,"AND (mb_id='busanjibuon' OR wr_content LIKE '%조직부장%')\");\nif(!empty($existing['total']))", "AND (mb_id='busanjibuon' OR wr_content LIKE '%조직부장%')\",false);\nif(!is_array($existing)||!isset($existing['total']))worker_done(['processed'=>false,'status'=>'blocked']);\nif(!empty($existing['total']))")
    s=replace(s,"$job['status']='posting';file_put_contents($jobPath,json_encode($job),LOCK_EX);","$job['status']='posting';br_atomic_json($jobPath,$job);")
    s=replace(s,"$job['status']=!empty($proof['wr_id'])?'posted':'native_rejected';$job['checked']=time();\n    file_put_contents($jobPath,json_encode($job),LOCK_EX);","$job=br_comment_reconcile($job,empty($proof['wr_id'])?null:(int)$proof['wr_id']);\n    br_atomic_json($jobPath,$job);")
    return s

def patch_notification(s):
    s=replace(s,"if($worker){","if($worker){\n require_once __DIR__.'/recovery-lib.php';")
    s=replace(s,"'subscriptions'=>count($files)]);","'subscriptions'=>count($files),'protocol'=>'busan-recovery-v1','held_claims'=>br_held_count($files)]);")
    start=s.index(" if($action==='ack'){");end=s.index(" if($action!=='pull')",start)
    s=s[:start]+""" if($action==='ack'){
  $matched=0;
  foreach(array_slice($in['results']??[],0,300) as $item)if(is_array($item)&&br_ack($item,$dir))$matched++;
  push_reply(['acknowledged'=>true,'matched'=>$matched]);
 }
"""+s[end:]
    s=replace(s,"if(($current['generation']??'')===$s['generation']){","if(($current['generation']??'')===$s['generation']&&empty($current['recovery_claims'][$field])){")
    s=replace(s,"push_reply(['jobs'=>$jobs]);","push_reply(['jobs'=>br_claim_jobs($jobs,$dir)]);")
    return s

def patch_dispatch(s):
    s=replace(s,"'slot','incident'] if k in job}","'slot','incident','claim'] if k in job}")
    # prevent accidental invocation of old unclaimed main; deliver() stays unchanged.
    start=s.index('\ndef main():')
    return s[:start]+"\nif __name__=='__main__':raise SystemExit('Use busan_on_recovery.py; standalone dispatch disabled')\n"

def build(checkout,out,live=None):
    checkout=Path(checkout).resolve();out=Path(out).resolve()
    if out==checkout or checkout in out.parents:raise ValueError('candidate output must be outside source checkout')
    if out.exists():raise ValueError('output must not exist')
    raw=(checkout/'.github/workflows/busan-widget.yml').read_bytes()
    digest=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    if digest!=BLOB:raise ValueError('unexpected workflow blob; re-review newer source')
    encoded=re.search(rb"base64\.b64decode\('([A-Za-z0-9+/=]+)'\)",raw)[1]
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(encoded,validate=True))) as z:
        c=z.read('busan-assistant/comment-worker.php').decode();n=z.read('busan-assistant/notification-api.php').decode();p=z.read('scripts/busan_push_dispatch.py').decode()
    if live:
        # Use a separately approved local snapshot of both current server files.
        live=Path(live).resolve();c=(live/'busan-assistant/comment-worker.php').read_text();n=(live/'busan-assistant/notification-api.php').read_text()
        if "notification-member-preferences.php" not in n or "busan_push_pref_read((string)$m['mb_id'])" not in n:raise ValueError('member preference integration not verified')
    input_hashes={'comment-worker.php':hashlib.sha256(c.encode()).hexdigest(),'notification-api.php':hashlib.sha256(n.encode()).hexdigest(),'packed_push_dispatch.py':hashlib.sha256(p.encode()).hexdigest()}
    candidate={'busan-assistant/comment-worker.php':patch_comment(c),'busan-assistant/notification-api.php':patch_notification(n),'scripts/busan_push_dispatch.py':patch_dispatch(p),'busan-assistant/recovery-lib.php':(HERE/'recovery-lib.php').read_text(),'scripts/busan_on_recovery.py':(HERE/'busan_on_recovery.py').read_text(),'.github/workflows/busan-widget.yml':(HERE/'workflow-candidate.yml').read_text()}
    # A bundle-derived candidate is review-only, not suitable for deployment over newer live files.
    out.mkdir(parents=True)
    for name,content in candidate.items():
        dest=out/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(content)
    (out/'SOURCE_STATUS.txt').write_text(('LIVE_SNAPSHOT_INPUT (requires independent approval and hash verification)' if live else 'BUNDLE_ONLY — REVIEW ONLY; DO NOT DEPLOY')+'\nBase: '+BASE+'\n')
    (out/'REVIEW_MANIFEST.json').write_text(json.dumps({'base_commit':BASE,'workflow_blob':BLOB,'live_snapshot_used':bool(live),'input_sha256':input_hashes,'candidate_sha256':{n:hashlib.sha256(v.encode()).hexdigest() for n,v in candidate.items()}},indent=2)+'\n')
    print('Offline candidate files:',len(candidate),'live snapshot:',bool(live))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('checkout');p.add_argument('output');p.add_argument('--live-dir');a=p.parse_args();build(a.checkout,a.output,a.live_dir)
