<?php
$sub_menu='200110';
include_once('./_common.php');
if ($is_admin !== 'super') alert('최고관리자만 접근할 수 있습니다.');
if (!function_exists('busan_grade_labels')) alert('회원등급 모듈이 설치되지 않았습니다.');
if ($_SERVER['REQUEST_METHOD']==='POST') {
    check_admin_token();
    $labels=array();
    foreach (busan_grade_defaults() as $i=>$unused) {
        $v=trim((string)($_POST['grade'][$i]??''));
        if (!busan_grade_valid_label($v)) alert('등급명은 한글, 영문, 숫자 및 공백 등 1~30자로 입력해 주세요.');
        $labels[$i]=$v;
    }
    $p=busan_grade_label_path();
    if (is_link($p)) alert('저장 경로를 확인해 주세요.');
    $tmp=tempnam(dirname($p),'busan-grade-');
    if (!$tmp) alert('등급명 저장 파일을 만들 수 없습니다.');
    $json=json_encode($labels,JSON_UNESCAPED_UNICODE|JSON_PRETTY_PRINT);
    if (file_put_contents($tmp,$json,LOCK_EX)!==strlen($json) || !chmod($tmp,0644) || !rename($tmp,$p)) {
        @unlink($tmp); alert('저장에 실패했습니다. 기존 등급명은 유지됩니다.');
    }
    goto_url(G5_ADMIN_URL.'/busan_member_grade.php?saved=1');
}
$g5['title']='회원등급 관리';
include_once('./admin.head.php');
$labels=busan_grade_labels();
?>
<div class="local_desc01 local_desc"><p>등급명만 관리합니다. 회원의 실제 숫자 레벨, 게시판 권한 및 포인트는 변경하지 않습니다.</p></div>
<?php if (isset($_GET['saved'])) { ?><div class="local_desc01 local_desc"><p>등급명이 저장되었습니다.</p></div><?php } ?>
<form method="post" action="./busan_member_grade.php">
<input type="hidden" name="token" value="<?php echo get_admin_token(); ?>">
<div class="tbl_frm01 tbl_wrap">
<table><caption>회원등급명 설정</caption><thead><tr><th scope="col">레벨</th><th scope="col">등급명</th><th scope="col">회원 이름 뒤 표시</th></tr></thead><tbody>
<?php foreach ($labels as $level=>$label) { ?>
<tr><th scope="row"><label for="grade_<?php echo $level; ?>"><?php echo $level; ?></label></th><td><input class="frm_input" id="grade_<?php echo $level; ?>" name="grade[<?php echo $level; ?>]" value="<?php echo busan_grade_escape($label); ?>" maxlength="30" required></td><td><?php echo $level>=4?'표시':'미표시'; ?></td></tr>
<?php } ?>
</tbody></table></div>
<div class="btn_fixed_top"><a href="./member_list.php" class="btn btn_02">회원관리</a><button type="submit" class="btn btn_01">저장</button></div>
</form>
<?php include_once('./admin.tail.php'); ?>
