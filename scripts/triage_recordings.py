"""Screen a local transcript or an entire offline batch without writing real tasks."""
import argparse
import collections
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

TOPICS = {
    '经济利益': '借款|欠款|退款|扣款|到账|转账|结清|工资|借贷|还款|报销|账单|赔付|押金',
    '法律证据': '判决|仲裁|诉讼|起诉|立案|证据|合同|签收|录音|调解|报警|协议',
    '人物画像': '爱好|喜欢|偏好|习惯|擅长|职业|工作单位|负责的是',
    '人际关系': '见面|约饭|聚会|邀请|家人|照护|探望|帮忙|误会',
    '承诺约定': '答应|保证|约定|承诺|明天|下周|截止|回电|补发|我会|我来|取消|不用再',
    '决策依据': '原因|因为|考虑|选择|决定|风险|成本|方案|复盘',
    '商业机会': '合作|客户|报价|供货|分成|订单|采购|渠道|试用|培训',
    '生活事务': '快递|配送|维修|售后|取件|签收|破损|遗失|丢失|住院|预约|安装',
}
PROMO = '促销|免费领取|优惠活动|贷款额度|推销|低息贷款|营销|诚邀您'
UNCERTAIN = '不排除|是否|有空|看情况|可能|也许|争取|尽量|如果|要是|考虑|代接|转告|据说|对方说|客服说|假如|能否|可否|能不能|要不要|待确认|不确定|[?？]|[吗么呢]$'
NEGATIVE = '没承诺|没答应|不会|不承诺|没(?:有)?答应|未承诺|没有承诺|没说要|拒绝|不保证|不能|不打算|没同意|不愿意|不答应|不一定|不想|不发|不寄'
CANCEL = '不用(?:再)?(?:发|寄|去|来|办|安排|联系|了)|撤销|取消|作废|撤回|不需要(?:再)?(?:发|寄|去|办|联系|安排)|别再|算了'
OPEN = '已申请|已经申请|未曾|并未|未能|还没|尚未|没有|未到|未收|没到|没收|没发|未发|没寄|未寄|未办|没完成|未完成|未处理|未解决|未结|未付|失败|待处理|待核|还差|在途|申请了|处理中|正在|等通知|没取消|未取消'
DONE = '已经.{0,6}(发出|发了|寄出|寄了|收到|结清|退回|处理好|解决|完成|办好)|已(?:完成|到账|发出|发了|寄出|解决|结清|收妥|收到|支付|付款|签收|办好)|收到了|发好了|处理好了|到账了|结清了|寄出了|解决了|办完了'
PLEDGE = '我(?:们)?(?:今天|明天|下周|稍后|今晚|马上|一定|到时|周[一二三四五六日])?(?:答应|承诺|保证|会|来|负责|一定|明天|稍后|马上).{0,10}(?:发|寄|办|给|回|联系|转|还|付|送|交|补|安排|确认)'
SHORT = {'喂', '你好', '您好', '好的', '嗯嗯', '是的', '收到', '没有', '知道了', '合同', '快递', '退款', '明天', '取消', '不用', '不会'}


# Modifiers can be in a different ASR chunk from the action.
SCOPE = re.compile(
    r'如果|要是|假如|假设|除非|只要|一旦|倘若|若是|若能|条件是|前提是|看情况|有空|'
    r'代接|转告|据说|听说|转述|声称|(?:客服|对方|他|她|别人|客户|经理)(?:告诉我|称|表示|说)|'
    r'不保证|不一定|不确定|不承认|没(?:有)?(?:说|答应|承诺|确认|表示)|未(?:说|承诺|答应)|'
    r'从未|没说过|暂缓|先别|暂时不要|先不要|并非|不是说|并不是|可能|也许|尽量|考虑|争取'
)
INCOMPLETE = re.compile(r'(?:没(?:有)?|还没|未|不|别|不要|勿|不能|不会|暂不|尚未|并未|并不|不必|暂缓|稍后再)$')
REVOCATION = re.compile(r'撤销|取消|作废|撤回')
REJECTED = re.compile(
    r'失败|驳回|(?:被|遭|遭到|予以|已)拒|拒绝|退回|未获准|不予|不让|'
    r'不受理|无效|作罢|(?:没(?:有)?|未(?:能)?|不)(?:成功|通过|获批|生效|办成|完成|批准|同意|受理|成|允许|行)|'
    r'办不了|办不成|没能|无法|取消不了|撤销不了|审核中|待审核|待审批|尚在处理|未果|受阻|暂缓|被否决'
)
BLOCK_REVOCATION = re.compile(
    r'不|没|未|别|勿|无须|禁止|拒绝|暂缓|暂时先|先缓|等一等|等等|暂且|缓一缓|推迟|'
    r'稍后|以后再|再决定|先等|申请(?:中|了)?(?:取消|撤销|撤回|作废)|失败|尚在|待定|暂时搁置|'
    r'正在|中止|暂停|延后|暂搁|再说|待批|待审|审核中|申请中|处理中|还在处理|等待处理|等通知|办理中|审批中|未完成|考虑|能不能|打算|拟撤'
)


def classify(t):
    if re.search(UNCERTAIN, t):
        return '待核'
    if re.search('并非没有|不是不|没说不|不是没|并不是|不一定不|不能不|不得不|没说会|未必', t):
        return '待核'
    if REVOCATION.search(t) and (BLOCK_REVOCATION.search(t) or REJECTED.search(t)):
        return '待核'
    if re.search(NEGATIVE, t):
        return '否定或未承诺'
    if re.search(OPEN, t):
        return '未结线索'
    if re.search(CANCEL, t):
        return '撤销线索'
    if re.search('不|没|未|无须|别', t):
        return '待核'
    if re.search(DONE, t):
        return '结果线索'
    if re.search(PLEDGE, t):
        return '承诺线索'
    if re.search('回电|再联系|待办|还要|待定|补发|尽快|稍后|仍寄|照常寄|仍要', t):
        return '未结线索'
    return '待核'


def number(x):
    return type(x) in (float, int) and 0 <= x <= 2 ** 53 and math.isfinite(x)


def unpack(row):
    start = end = None
    quality = 'external'
    if isinstance(row, str):
        raw = row
        quality = 'untimed'
    elif isinstance(row, list) and len(row) in (2, 3, 5):
        if len(row) == 2:
            start, raw = row
            quality = 'end_unknown'
        else:
            start, end, raw = row[:3]
        if len(row) == 5:
            quality = row[3]
        if not number(start) or (len(row) != 2 and (not number(end) or start >= end)):
            raise ValueError('invalid_time')
    else:
        raise ValueError('bad_row')
    if not isinstance(raw, str) or not isinstance(quality, str):
        raise ValueError('invalid_text')
    return start, end, raw, quality


NEW_OBJECT = re.compile(r'另一(?:笔|个|件|项|份|单)|另外一|第二(?:笔|个|项|单)|下一笔|其他订单')
SEPARATE_RESULT = re.compile(r'(?:退款|货款|押金|款项)(?=(?:还|仍|尚|并)?(?:没|未|已|失败|到账))|'
                             r'(?:合同|包裹)(?=(?:还|仍|尚)?(?:没|未|已)(?:发|寄|签|收))')


def finish_sentence(sentence):
    """Resolve trailing failure evidence before returning any cancellation clue."""
    if not sentence:
        return
    pieces, spans = [], []
    offset = 0
    for clue in sentence:
        fragment = re.sub(r'\s+', '', clue['quote'])
        pieces.append(fragment)
        spans.append((offset, offset + len(fragment), clue))
        offset += len(fragment)
    text = ''.join(pieces)
    # An ASR overlap or a repeated verb ("没取消成功") refers back to
    # the open action. Scope by explicit object changes, not the next verb.
    stops = [0]
    last = 0
    for start, _, _clue in spans[1:]:
        # A following refund can be the direct object of 撤销, even
        # across chunks. Only split implicit objects after explicit success.
        if NEW_OBJECT.match(text, start) or (
                SEPARATE_RESULT.match(text, start)
                and re.search(r'成功(?:了)?$|已(?:经)?(?:取消|撤销|撤回|作废)(?:了)?$', text[last:start])):
            stops.append(start)
            last = start
    stops.append(len(text))
    cursor = 0
    for left, right in zip(stops, stops[1:]):
        action = REVOCATION.search(text, left, right)
        if not action:
            continue
        tail = text[action.end():right]
        if not (REJECTED.search(tail) or BLOCK_REVOCATION.search(tail)):
            continue
        while cursor < len(spans) and spans[cursor][1] <= action.start():
            cursor += 1
        for j in range(cursor, len(spans)):
            start, _, clue = spans[j]
            if start >= right:
                break
            if clue['state'] in ('撤销线索', '待核', '未结线索', '否定或未承诺'):
                clue['state'] = '待核'
                clue['review'] = '撤销未确认，核对同句后续说法'
    sentence.clear()


def screen(record):
    parts = record.get('parts')
    if not isinstance(parts, list):
        raise ValueError('invalid_parts')
    errors = record.get('errors', [])
    issues = list(errors) if isinstance(errors, list) else ['invalid_errors']
    valid = 0
    scoped, suffix = False, ''
    sentence = []
    segments, clues = [], []
    prev_end, prev_text, prev_start = None, '', None
    for line, row in enumerate(parts, 1):
        try:
            start, end, raw, quality = unpack(row)
        except (ValueError, TypeError, OverflowError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else 'invalid_time'
            issues.append([line, [reason]])
            # Keep the faulty row for tracing, never manufacture a time or a task.
            raw = next((v for v in reversed(row[:3]) if isinstance(v, str)), '') if isinstance(row, list) else ''
            segments.append(dict(line=line, start=None, end=None, raw=raw,
                                 clean='', shared='', flags=[reason]))
            continue
        valid += 1
        flags = []
        if quality not in ('external', 'text'):
            flags.append(quality)
        if start is not None:
            if (line == 1 and start > 0) or (prev_end is not None and start > prev_end):
                flags.append('gap')
            if prev_start is not None and start <= prev_start:
                flags.append('order')
        clean = re.sub(r'\s+', ' ', raw).strip()
        clean = re.sub(r'([，。！？、])\1+', r'\1', clean)
        clean = re.sub(r'^(?:[嗯呃啊]+[ ,，、。]+)+', '', clean)
        chars = re.sub(r'[\W_]', '', clean)
        if re.search(r'断音|听不清|无法识别|缺段|内容缺失|语音中断', raw):
            flags.append('unclear')
        if not chars or len(chars) < 2 or chars in SHORT or re.fullmatch(r'(.)\1+', chars):
            flags.append('fragment' if chars else 'empty')
        shared = ''
        overlap = prev_end is not None and start is not None and start < prev_end
        if overlap:
            if end is not None and end <= prev_end:
                flags.append('order')
            left = prev_text.rstrip('。，,、 ')
            for n in range(min(40, len(left), len(clean)), 2, -1):
                if left[-n:] == clean[:n]:
                    shared = clean[:n]
                    break
        # Never discard evidence at a boundary. Trim only the reading view.
        boundary = bool(suffix and not shared and not re.match(
            r'^(我|本人|我们|已经|已完成|已收到|不用再|确认)', clean))
        if boundary:
            flags.append('boundary')
        segments.append(dict(line=line, start=start, end=end, raw=raw,
                             clean=clean[len(shared):], shared=shared, flags=flags))
        if flags:
            issues.append([line, flags])
        unreliable = any(f not in ('untimed', 'end_unknown', 'boundary') for f in flags)
        # A comma or a new segment does not terminate an unfinished sentence.
        # Only a full stop or equivalent clears the inherited scope.
        for match in re.finditer(r'([^，,。；;！!？?\n]*)([，,。；;！!？?\n]|$)', clean):
            body, punctuation = match.groups()
            clause = body.strip() + (punctuation if punctuation in ('?', '？') else '')
            if clause:
                if NEW_OBJECT.match(clause):
                    boundary = False
                topics = [k for k, pattern in TOPICS.items() if re.search(pattern, clause)]
                state = classify(clause)
                phrase = suffix + clause
                scoped = scoped or bool(SCOPE.search(phrase))
                if (scoped or INCOMPLETE.search(suffix.rstrip('，,：: ')) or boundary or unreliable):
                    if state in ('结果线索', '承诺线索', '撤销线索'):
                        state = '待核'
                clues.append(dict(line=line, quote=clause, topics=topics, state=state,
                                  promotion=bool(re.search(PROMO, clause))))
                sentence.append(clues[-1])
                suffix = (phrase + punctuation)[-32:]
            if punctuation and punctuation in '。；;！!？?\n':
                finish_sentence(sentence)
                scoped, suffix, boundary = False, '', False
        prev_end, prev_text, prev_start = end, clean, start
    finish_sentence(sentence)
    if not valid:
        if parts:
            issues.insert(0, 'invalid_transcript')
        issues.append('no_text')
    elif 'duration' in record and (not number(record['duration']) or prev_end != record['duration']):
        issues.append('duration_mismatch')
    topics = sorted({t for c in clues for t in c['topics']})
    states = {c['state'] for c in clues}
    if set(topics) & {'经济利益', '法律证据'} or any(re.search('遗失|破损|丢失|拒收', c['quote']) for c in clues):
        group = '优先复核'
    elif states & {'未结线索', '承诺线索', '结果线索', '撤销线索'} or topics:
        group = '事项复核'
    elif any(c['promotion'] for c in clues):
        group = '疑似推广'
    else:
        group = '未提取明确事项'
    if issues and group in ('疑似推广', '未提取明确事项'):
        group = '文字或来源待核'
    return dict(group=group, issues=issues, topics=topics, segments=segments,
                clues=clues, reminder=False)


def convert(path):
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if path.suffix.lower() == '.txt':
        obj = data.decode('utf-8-sig').splitlines()
    else:
        obj = json.loads(data)
    if path.name.startswith('batch-') and not (isinstance(obj, dict) and obj.get('format') == 'zhiji.audio.1'):
        raise ValueError('batch_format')
    if isinstance(obj, dict) and obj.get('format') == 'zhiji.audio.1':
        if path.name != 'batch-' + sha + '.json':
            raise ValueError('batch_digest')
        sources, records = obj['sources'], obj['records']
        if {s['sha'] for s in sources if s['state'] == 'linked'} != set(records):
            raise ValueError('source_mismatch')
    else:
        sources = [dict(path=path.name, state='linked', sha=sha)]
        records = {sha: obj if isinstance(obj, dict) else dict(parts=obj)}
    report = {}
    for key, record in records.items():
        try:
            report[key] = screen(record)
        except (TypeError, ValueError, AttributeError, OverflowError):
            report[key] = screen(dict(errors=['invalid_transcript'], parts=[]))
    counts = collections.Counter(r['group'] for r in report.values())
    missing = sum(s['state'] != 'linked' for s in sources)
    return dict(format='zhiji.screen.1', input_sha=sha, sources=sources, records=report,
                counts=counts, unresolved_sources=missing,
                flagged_records=sum(bool(r['issues']) for r in report.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    opt = parser.parse_args()
    if opt.input.is_symlink() or not opt.input.is_file():
        parser.error('Expected one local batch, JSON transcript or TXT file.')
    os.umask(0o077)
    doc = convert(opt.input)
    data = json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False).encode()
    with opt.output.open('xb') as out:
        out.write(data)
    if opt.output.read_bytes() != data:
        raise OSError('verification')
    print(json.dumps(doc['counts'], ensure_ascii=False), 'flagged=', doc['flagged_records'],
          'unresolved=', doc['unresolved_sources'])
    return 2 if not doc['records'] or doc['unresolved_sources'] or doc['flagged_records'] else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        sys.exit('Check input format, hash and unused output path: ' + type(error).__name__)

