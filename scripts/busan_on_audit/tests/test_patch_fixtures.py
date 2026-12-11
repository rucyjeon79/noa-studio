"""Reduced fixtures preserving exact patch anchors observed in the retrieved ZIP.
Not a complete checkout or a live-server integration test.
"""
import subprocess,tempfile,unittest
from pathlib import Path
from prepare_candidate import patch_comment,patch_notification
COMMENT='''<?php
require __DIR__.'/persona.php';
if(($_SERVER['HTTP_X_BUSAN_DIAGNOSTIC']??'')==='ai-health-v1'){}
$lock=fopen($private.'/comment-worker.lock','c');
chmod($private.'/comment-worker.lock',0600);
if(!$lock||!flock($lock,LOCK_EX|LOCK_NB))worker_done(['processed'=>false,'busy'=>true]);
foreach([] as $data){if(is_array($data)&&($data['status']??'')==='pending')break;}
function worker_finish(string $status,int $comment=0):never {
    global $job,$jobPath;
    file_put_contents($jobPath,json_encode($job),LOCK_EX);
    worker_done(['processed'=>true]);
}
$write_table=$g5['write_prefix'].$bo_table;
$write=get_write($write_table,$wr_id);
$existing=sql_fetch("SELECT COUNT(*) total FROM {$write_table} WHERE wr_parent={$wr_id} AND wr_is_comment=1 AND (mb_id='busanjibuon' OR wr_content LIKE '%조직부장%')");
if(!empty($existing['total']))worker_finish('already_supplemented');
$job['status']='posting';file_put_contents($jobPath,json_encode($job),LOCK_EX);
register_shutdown_function(function()use($jobPath,$job,$write_table,$wr_id){
    $job['status']=!empty($proof['wr_id'])?'posted':'native_rejected';$job['checked']=time();
    file_put_contents($jobPath,json_encode($job),LOCK_EX);
});
'''
NOTIFICATION='''<?php
require_once dirname(__DIR__).'/common.php';require_once __DIR__.'/notification-lib.php';require_once __DIR__.'/notification-member-preferences.php';
if($worker){
 if($action==='health')push_reply(['ready'=>!empty($keys['public']),'subscriptions'=>count($files)]);
 if($action==='ack'){
  push_reply(['acknowledged'=>true]);
 }
 if($action!=='pull')push_reply(['error'=>'action'],400);
 foreach([] as $m){if(!$m||!busan_push_active($m))continue;if(busan_push_pref_read((string)$m['mb_id'])===false)continue;
 if(($current['generation']??'')===$s['generation']){$current[$field]=$last;}}
 push_reply(['jobs'=>$jobs]);
}
if($action==='unsubscribe'){busan_push_pref_write((string)$member['mb_id'],false);if($own&&is_file($path))unlink($path);push_reply(['enabled'=>false,'member_enabled'=>false]);}
'''
class AnchorTests(unittest.TestCase):
    def lint(self,source):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'candidate.php';p.write_text(source)
            result=subprocess.run(['php','-l',str(p)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
    def test_comment_source_anchors_and_lint(self):
        s=patch_comment(COMMENT);self.lint(s);self.assertIn("br_comment_reconcile",s);self.assertIn("br_atomic_json($jobPath,$job)",s)
        self.assertNotIn("file_put_contents($jobPath",s)
    def test_notification_preference_preserved_and_lint(self):
        s=patch_notification(NOTIFICATION);self.lint(s);self.assertIn("notification-member-preferences.php",s);self.assertIn("busan_push_pref_read((string)$m['mb_id'])===false",s);self.assertIn("busan_push_pref_write((string)$member['mb_id'],false)",s);self.assertIn("br_claim_jobs($jobs,$dir)",s)
    def test_duplicate_anchor_rejected(self):
        with self.assertRaises(ValueError):patch_comment(COMMENT+"require __DIR__.'/persona.php';")
if __name__=='__main__':unittest.main()
