<?php
declare(strict_types=1);
ini_set('display_errors','0');
error_reporting(0);
if (!hash_equals('__BOOTSTRAP_HASH__',hash('sha256',$_SERVER['HTTP_X_BUSAN_PROVISION']??''))) {http_response_code(404);exit;}
if (($_SERVER['REQUEST_METHOD']??'')!=='POST') {http_response_code(405);exit;}
require '/hosting/rucyjeon79/html/common.php';
header('Content-Type: application/json; charset=utf-8');header('Cache-Control: no-store');
function rotation_stop(string $reason): never { http_response_code(409);echo json_encode(['status'=>'blocked','reason'=>$reason]);exit; }
if (G5_PATH!=='/hosting/rucyjeon79/html'||G5_MYSQL_USER!=='rucyjeon79'||G5_MYSQL_DB!=='rucyjeon79') rotation_stop('target_mismatch');
$id='busanjibuon';$name='부산지부ON';$marker='BUSAN_ON_ASSISTANT_ACTIVITY_ACCOUNT_V1';
$private='/hosting/rucyjeon79/busan-assistant-private';
if(realpath($private)!==$private || (fileperms($private)&0777)!==0700) rotation_stop('private_path_unverified');
$credentialPath=$private.'/activity-account.json';
$tempPath=$private.'/activity-account.json.rotate-tmp';
$existing=get_member($id);
if (empty($existing['mb_id'])) rotation_stop('owned_account_missing');
if (($existing['mb_memo']??'')!==$marker) rotation_stop('existing_account_not_owned');
if (($existing['mb_name']??'')!==$name||($existing['mb_nick']??'')!==$name||(int)($existing['mb_level']??0)!==10||!empty($existing['mb_leave_date'])||!empty($existing['mb_intercept_date'])) rotation_stop('account_state_unverified');
$ownerBefore=$config['cf_admin'];
function rotation_read_credential(string $path,string $id): array {
    if(is_link($path)||(fileperms($path)&0777)!==0600) rotation_stop('credential_mode_mismatch');
    $credential=json_decode((string)file_get_contents($path),true);
    if(!is_array($credential)||($credential['id']??'')!==$id||!is_string($credential['password']??null)||!is_string($credential['agent_token']??null)||($credential['scope']??'')!=='status-only') rotation_stop('credential_invalid');
    return $credential;
}
if(is_file($credentialPath)) {
    $credential=rotation_read_credential($credentialPath,$id);
    if(!check_password($credential['password'],$existing['mb_password'])) rotation_stop('existing_credential_password_mismatch');
    echo json_encode(['status'=>'verified','rotated'=>false,'already_present'=>true,'member_id'=>$id],JSON_UNESCAPED_UNICODE);exit;
}
if(is_file($tempPath)) {
    $credential=rotation_read_credential($tempPath,$id);
    if(!check_password($credential['password'],$existing['mb_password'])) rotation_stop('temp_credential_password_mismatch');
    if(!rename($tempPath,$credentialPath)) rotation_stop('credential_recovery_commit_failed');
    chmod($credentialPath,0600);
    echo json_encode(['status'=>'verified','rotated'=>false,'recovered_temp'=>true,'member_id'=>$id],JSON_UNESCAPED_UNICODE);exit;
}
$credential=['id'=>$id,'password'=>bin2hex(random_bytes(32)),'agent_token'=>bin2hex(random_bytes(32)),'scope'=>'status-only'];
$passwordHash=get_encrypt_string($credential['password']);
if(!is_string($passwordHash)||$passwordHash===''||!check_password($credential['password'],$passwordHash)) rotation_stop('password_hash_unverified');
$oldMask=umask(0077);$f=fopen($tempPath,'x');
if(!$f) {umask($oldMask);rotation_stop('credential_temp_create_failed');}
$payload=json_encode($credential);
$written=fwrite($f,$payload);
$closed=fclose($f);
umask($oldMask);
if($written!==strlen($payload)||!$closed||!chmod($tempPath,0600)) {unlink($tempPath);rotation_stop('credential_temp_write_failed');}
$escapedHash=sql_real_escape_string($passwordHash);
$escapedId=sql_real_escape_string($id);
$escapedMarker=sql_real_escape_string($marker);
if(!sql_query("UPDATE {$g5['member_table']} SET mb_password='$escapedHash' WHERE mb_id='$escapedId' AND mb_memo='$escapedMarker'",false)) {unlink($tempPath);rotation_stop('native_member_password_update_failed');}
$memberCheck=get_member($id);
if(empty($memberCheck['mb_id'])||($memberCheck['mb_memo']??'')!==$marker||!check_password($credential['password'],$memberCheck['mb_password'])) rotation_stop('db_update_unverified_temp_retained');
if(!rename($tempPath,$credentialPath)) rotation_stop('credential_commit_failed_temp_retained');
chmod($credentialPath,0600);
$finalCredential=rotation_read_credential($credentialPath,$id);
if(!hash_equals($credential['agent_token'],$finalCredential['agent_token'])||!check_password($finalCredential['password'],$memberCheck['mb_password'])) rotation_stop('final_credential_verification_failed');
$ownerAfter=sql_fetch("SELECT cf_admin FROM {$g5['config_table']} LIMIT 1",false);
if(($ownerAfter['cf_admin']??null)!==$ownerBefore) rotation_stop('owner_changed');
echo json_encode(['status'=>'verified','rotated'=>true,'member_id'=>$id,'level'=>(int)$memberCheck['mb_level'],'credential_webroot_outside'=>true],JSON_UNESCAPED_UNICODE);
