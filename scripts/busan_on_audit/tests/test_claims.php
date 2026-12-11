<?php
require __DIR__.'/../recovery-lib.php';
$dir=sys_get_temp_dir().'/busan-recovery-fixture-'.bin2hex(random_bytes(8));mkdir($dir,0700);
$id=str_repeat('a',64);$path=$dir.'/'.$id.'.json';$n=0;
function eq($a,$b,$name){global $n;if($a!==$b)throw new RuntimeException('FAIL '.$name);echo 'PASS '.$name.PHP_EOL;$n++;}
function resetRecord(){global $path;file_put_contents($path,json_encode(['member'=>'fixture','generation'=>'g1','cursor'=>10,'news_cursor'=>10,'slots'=>[],'incidents'=>[],'subscription'=>['endpoint'=>'fixture']]));chmod($path,0600);}
function job($kind='cursor',$value=11){global $id;return ['id'=>$id,'generation'=>'g1',$kind=>$value,'subscription'=>[]];}
function readRecord(){global $path;return json_decode(file_get_contents($path),true);}
try{
resetRecord();$j=br_claim_jobs([job()],$dir)[0];eq(count(br_claim_jobs([job()],$dir)),0,'second pull blocked');
eq(count(br_claim_jobs([job('cursor',12)],$dir)),0,'advanced cursor held after lost ack');
eq(br_held_count([$path]),1,'durable held count');
eq(br_ack(array_merge($j,['claim'=>str_repeat('b',32),'ok'=>true,'http'=>201]),$dir),false,'wrong token rejected');
eq(br_ack(array_merge($j,['generation'=>'other','ok'=>true,'http'=>201]),$dir),false,'stale generation rejected');
eq(br_ack(array_merge($j,['ok'=>true,'http'=>201]),$dir),true,'positive ack');
eq(readRecord()['cursor'],11,'cursor committed');eq(count(br_claim_jobs([job()],$dir)),0,'acknowledged job not repeated');
eq(br_ack(array_merge($j,['ok'=>true,'http'=>201]),$dir),false,'repeated ack does not change state');
$j=br_claim_jobs([job('cursor',12)],$dir)[0];eq(br_ack(array_merge($j,['ok'=>false,'error'=>'network']),$dir),true,'ambiguous network held');
eq(readRecord()['recovery_claims']['cursor']['status'],'uncertain','uncertainty recorded');eq(count(br_claim_jobs([job('cursor',13)],$dir)),0,'uncertain stream blocked');
$j=br_claim_jobs([job('news_cursor',20)],$dir)[0];eq(br_ack(array_merge($j,['ok'=>false,'deferred'=>true]),$dir),true,'pre-send defer released');eq(count(br_claim_jobs([job('news_cursor',20)],$dir)),1,'safe deferred retry');
resetRecord();$j=br_claim_jobs([job('slot','20261210-9')],$dir)[0];eq(br_ack(array_merge($j,['ok'=>true,'http'=>201]),$dir),true,'time slot ack');eq(count(br_claim_jobs([job('slot','20261210-9')],$dir)),0,'same slot not repeated');
$j=br_claim_jobs([job('incident',str_repeat('c',32))],$dir)[0];eq(br_ack(array_merge($j,['ok'=>true,'http'=>201]),$dir),true,'incident ack');eq(count(br_claim_jobs([job('incident',str_repeat('c',32))],$dir)),0,'same incident not repeated');
$j=br_claim_jobs([job()],$dir)[0];eq(br_ack(array_merge($j,['ok'=>false,'expired'=>true,'http'=>410]),$dir),true,'expired subscription removed');eq(is_file($path),false,'removed only expired record');
eq(br_comment_reconcile(['status'=>'posting'],123)['status'],'posted','comment verified by existing native ID');eq(br_comment_reconcile(['status'=>'posting'],null)['status'],'uncertain','no proof never requeued');
resetRecord();$j=br_claim_jobs([job()],$dir)[0];eq(br_ack(array_merge($j,['ok'=>true,'http'=>500]),$dir),true,'non-2xx held');eq(readRecord()['cursor'],10,'failed provider does not advance cursor');
resetRecord();chmod($path,0644);try{br_claim_jobs([job()],$dir);throw new LogicException('unsafe mode accepted');}catch(RuntimeException $e){eq($e->getMessage(),'unsafe_state_mode','unsafe mode rejected');}
echo "PASS assertions: $n\n";
}finally{foreach(glob($dir.'/*') as $f)unlink($f);rmdir($dir);}
