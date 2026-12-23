<?php
if (!defined('_GNUBOARD_')) exit;

function busan_grade_defaults() {
    return array(1=>'비회원',2=>'가입 승인 대기',3=>'일반 조합원',4=>'대의원',5=>'조직부장',6=>'지부 집행부',7=>'지부장',8=>'조합 집행부',9=>'운영관리자',10=>'최고관리자');
}
function busan_grade_label_path() { return G5_DATA_PATH.'/busan-member-grade-labels.json'; }
function busan_grade_valid_label($label) {
    return is_string($label) && preg_match('/^[\p{L}\p{N} ()·_-]{1,30}$/uD', $label) === 1;
}
function busan_grade_labels() {
    static $labels = null;
    if ($labels !== null) return $labels;
    $labels = busan_grade_defaults();
    $p = busan_grade_label_path();
    if (is_file($p) && !is_link($p) && filesize($p)<=8192) {
        $data = json_decode((string)file_get_contents($p), true);
        if (is_array($data)) foreach ($labels as $n=>$label) {
            if (isset($data[$n]) && busan_grade_valid_label($data[$n])) $labels[$n]=$data[$n];
        }
    }
    return $labels;
}
function busan_grade_escape($s) { return htmlspecialchars((string)$s, ENT_QUOTES|ENT_SUBSTITUTE, 'UTF-8'); }
function busan_grade_option($level) {
    $labels = busan_grade_labels(); $n=(int)$level;
    return isset($labels[$n]) ? $n.' - '.busan_grade_escape($labels[$n]) : (string)$n;
}
function busan_grade_name_key($s) {
    return trim(html_entity_decode(strip_tags((string)$s), ENT_QUOTES|ENT_HTML5, 'UTF-8'));
}
function busan_grade_author($id, $shown, $table) {
    global $is_member, $board, $config;
    // Never decorate a guest, a hidden/anonymous author, or a board with sideview disabled.
    if (!$is_member || !$id || !$table || empty($board['bo_use_sideview']) ||
        (string)($board['bo_table']??'') !== (string)$table ||
        !isset($board['bo_subject']) ||
        preg_match('/익명|민원|anonymous|anon|complaint|petition|minwon|civil| grievance/i', $table.' '.$board['bo_subject']) ||
        preg_match('/익명|anonymous/i', (string)$shown) ||
        !preg_match('/^[a-zA-Z0-9_]{1,64}$/D',(string)$id)) return null;
    static $cache=array();
    if (!array_key_exists($id,$cache)) {
        $cache[$id]=get_member($id,'mb_id, mb_level, mb_nick, mb_name');
    }
    $m=$cache[$id];
    if (!is_array($m) || ($m['mb_id']??'')!==$id) return null;
    $name=busan_grade_name_key($shown);
    if ($name==='') return null;
    $matches=false;
    foreach (array($m['mb_nick']??'', $m['mb_name']??'') as $real) {
        if ($real==='') continue;
        if ($name===busan_grade_name_key($real) ||
            (!empty($config['cf_cut_name']) && $name===busan_grade_name_key(cut_str($real,$config['cf_cut_name'])))) $matches=true;
    }
    $level=(int)($m['mb_level']??0);
    if (!$matches || $level<1 || $level>10) return null;
    return $level;
}
function busan_grade_parts($id,$shown,$table) {
    $level=busan_grade_author($id,$shown,$table);
    if ($level===null) return null;
    $labels=busan_grade_labels();
    $icon=G5_DATA_PATH.'/member/'.substr($id,0,2).'/'.get_mb_icon_name($id).'.gif';
    $badge='<span class="busan-grade-identity" style="display:inline-flex;vertical-align:middle;align-items:center;justify-content:center;min-width:1.6em;height:1.6em;padding:0 .25em;border:1px solid currentColor;border-radius:.45em;font-size:.7em;font-weight:700;line-height:1" aria-label="회원 등급 '.$level.'">LV'.$level.'</span>';
    if (is_file($icon)) {
        $url=G5_DATA_URL.'/member/'.substr($id,0,2).'/'.get_mb_icon_name($id).'.gif';
        $badge='<span class="busan-grade-identity" style="display:inline-flex;vertical-align:middle"><img src="'.busan_grade_escape($url).'" width="20" height="20" style="width:20px;height:20px;object-fit:contain" alt="회원배지"></span>';
    }
    $profile='<span class="busan-grade-photo" style="display:inline-flex;vertical-align:middle;align-items:center;width:22px;height:22px;border-radius:50%;overflow:hidden">'.get_member_profile_img($id,22,22,'프로필 사진').'</span>';
    $role=$level>=4?'<span class="busan-grade-role" style="display:inline-block;vertical-align:middle;font-size:.78em;font-weight:600;border:1px solid currentColor;border-radius:4px;padding:.1em .35em;line-height:1.3;white-space:nowrap">'.busan_grade_escape($labels[$level]).'</span>':'';
    return array('busan_badge'=>$badge,'busan_photo'=>$profile,'name'=>busan_grade_escape(busan_grade_name_key($shown)),'busan_role'=>$role);
}
function busan_grade_sideview($items,$context) {
    if (!is_array($items) || !is_array($context)) return $items;
    $parts=busan_grade_parts($context['mb_id']??'', $context['name']??'', $context['bo_table']??'');
    if ($parts!==null) $items['name_tag']=$parts;
    return $items;
}
function busan_grade_marked($html) { return strpos((string)$html,'class="busan-grade-identity"')!==false; }
function busan_grade_comment_name($row,$table) {
    $parts=busan_grade_parts($row['mb_id']??'', $row['wr_name']??'', $table);
    return $parts===null ? null : implode(' ',array_filter($parts,'strlen'));
}
if (function_exists('add_replace')) add_replace('member_sideview_items','busan_grade_sideview',99,2);
