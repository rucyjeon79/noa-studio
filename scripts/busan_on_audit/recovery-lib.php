<?php
// Candidate only. No creation or replacement of authentication/settings files.
function br_atomic_json(string $path,array $value):void {
    if(!is_file($path)||is_link($path)||(fileperms($path)&0777)!==0600)throw new RuntimeException('unsafe_state_file');
    $temp=$path.'.tmp-'.bin2hex(random_bytes(12));$old=umask(0077);$f=null;
    try{
        $f=fopen($temp,'x');if(!$f)throw new RuntimeException('state_temp_failed');
        $data=json_encode($value,JSON_THROW_ON_ERROR);
        if(fwrite($f,$data)!==strlen($data)||!fflush($f)||(function_exists('fsync')&&!fsync($f)))throw new RuntimeException('state_write_failed');
        fclose($f);$f=null;
        if(!chmod($temp,0600)||!rename($temp,$path))throw new RuntimeException('state_replace_failed');
    }finally{if(is_resource($f))fclose($f);if(is_file($temp))unlink($temp);umask($old);}
}
function br_locked(string $path,callable $fn){
    if(is_link($path)||is_link($path.'.lock'))throw new RuntimeException('unsafe_state_path');
    $old=umask(0077);try{$lock=fopen($path.'.lock','c');}finally{umask($old);}
    if(!$lock)throw new RuntimeException('state_lock_failed');
    try{
        if(!chmod($path.'.lock',0600)||!flock($lock,LOCK_EX))throw new RuntimeException('state_lock_failed');
        if(!is_file($path))return null;
        if((fileperms($path)&0777)!==0600)throw new RuntimeException('unsafe_state_mode');
        $s=json_decode(file_get_contents($path),true,64,JSON_THROW_ON_ERROR);if(!is_array($s))throw new RuntimeException('state_invalid');
        return $fn($s);
    }finally{flock($lock,LOCK_UN);fclose($lock);}
}
function br_stream(array $job):?string {
    $found=array_values(array_intersect(['cursor','news_cursor','slot','incident'],array_keys($job)));
    return count($found)===1?$found[0]:null;
}
function br_pending(array $s,string $kind,$value):bool {
    if($kind==='cursor'||$kind==='news_cursor')return is_int($value)&&$value>(int)($s[$kind]??$s['cursor']??0);
    if($kind==='slot')return is_string($value)&&preg_match('/^[0-9]{8}-(9|12|18)$/D',$value)&&!in_array($value,$s['slots']??[],true);
    return $kind==='incident'&&is_string($value)&&preg_match('/^[a-f0-9]{32}$/D',$value)&&!in_array($value,$s['incidents']??[],true);
}
function br_claim_jobs(array $jobs,string $dir):array {
    $out=[];
    foreach(array_slice($jobs,0,200) as $job){
        $id=$job['id']??'';$kind=br_stream($job);
        if(!is_string($id)||!preg_match('/^[a-f0-9]{64}$/D',$id)||!$kind)continue;
        $path=$dir.'/'.$id.'.json';
        $result=br_locked($path,function($s)use($job,$kind,$path){
            if(function_exists('busan_push_pref_read')&&busan_push_pref_read((string)($s['member']??''))===false)return null;
            if(empty($s['generation'])||($s['generation']!==($job['generation']??null))||!br_pending($s,$kind,$job[$kind])||!empty($s['recovery_claims'][$kind]))return null;
            // An uncertain prior attempt blocks the entire stream, even if cursor increases.
            $claim=bin2hex(random_bytes(16));$s['recovery_claims'][$kind]=['token'=>$claim,'value'=>$job[$kind],'created'=>time(),'status'=>'claimed'];
            br_atomic_json($path,$s);
            $job['claim']=$claim;$job['subscription']=$s['subscription'];return $job;
        });
        if($result!==null)$out[]=$result;
    }
    return $out;
}
function br_ack(array $item,string $dir):bool {
    $id=$item['id']??'';$kind=br_stream($item);$token=$item['claim']??'';
    if(!is_string($id)||!preg_match('/^[a-f0-9]{64}$/D',$id)||!$kind||!is_string($token)||!preg_match('/^[a-f0-9]{32}$/D',$token))return false;
    $path=$dir.'/'.$id.'.json';
    return br_locked($path,function($s)use($item,$kind,$path,$token){
        if(($s['generation']??null)!==($item['generation']??null))return false;
        $claim=$s['recovery_claims'][$kind]??null;
        if(!is_array($claim)||!hash_equals($claim['token']??'',$token)||($claim['value']??null)!==$item[$kind])return false;
        if(($item['expired']??false)===true&&in_array($item['http']??0,[404,410],true)){if(!unlink($path))throw new RuntimeException('expired_remove_failed');return true;}
        if(($item['ok']??false)===true&&is_int($item['http']??null)&&$item['http']>=200&&$item['http']<300){
            if($kind==='cursor'||$kind==='news_cursor'){$s['news_cursor']??=(int)$s['cursor'];$s[$kind]=max((int)$s[$kind],$item[$kind]);}
            else{$field=$kind==='slot'?'slots':'incidents';$s[$field]=array_slice(array_values(array_unique(array_merge($s[$field]??[],[$item[$kind]]))),-20);}
            unset($s['recovery_claims'][$kind]);
        }elseif(($item['deferred']??false)===true&&($item['ok']??null)===false){
            // Existing deliver() returns deferred before invoking the provider.
            unset($s['recovery_claims'][$kind]);
        }else{$s['recovery_claims'][$kind]['status']='uncertain';}
        br_atomic_json($path,$s);return true;
    })===true;
}
function br_comment_reconcile(array $job,?int $proof):array {
    // A posting record is never put back in pending automatically.
    $job['status']=$proof&&$proof>0?'posted':'uncertain';$job['checked']=time();
    if($proof&&$proof>0)$job['comment']=$proof;
    return $job;
}
function br_held_count(array $files):int {
    $count=0;
    foreach(array_slice($files,0,1000) as $path){
        if(is_link($path)||!is_file($path)||(fileperms($path)&0777)!==0600)throw new RuntimeException('unsafe_subscription');
        $s=json_decode(file_get_contents($path),true,64,JSON_THROW_ON_ERROR);
        if(!is_array($s))throw new RuntimeException('invalid_subscription');
        $count+=count($s['recovery_claims']??[]);
    }
    return $count;
}
