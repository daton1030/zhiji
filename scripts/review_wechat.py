"""Private, offline review of a cumulative clean_wechat report. Python 3.9+."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from html import escape
import os
from pathlib import Path
import re
import sys

from clean_wechat import parse, digest, encode, FORMAT

NOTICE = ('先核授权。仅供本人使用的本机 Python 程序，读取所选清洗报告全文件、'
          '范围说明和获准的旧月档。仅分析指定账号、会话和期间。不联网，不读取媒体。'
          '默认只在内存预览。保存会在指定新目录写入未加密的报告、时间轴，'
          '另准许记忆才保存月档。终端只报计数。云端助手可能收到输入、日志和工具输出。'
          '未确认处理方、范围、去向和权限，或需要云端处理时，请勿输入。')
VERSION = 'zhiji.months.3'
TOPICS = ['认知', '关系', '决定', '事件', '反复问题', '成长']
STATES = ['承诺', '已办', '取消', '否认', '改期', '搁置', '未办']
NEXT = {'承诺':'先查交付凭据，未确认前别催。', '已办':'已自述办完，不重复提醒。收件结果另核。',
        '取消':'停下这一步，其他约定分开看。', '否认':'撤下原判断，核对当时说法。',
        '改期':'停用旧时间，核新日期。', '搁置':'先不催，等重启条件明确。',
        '未办':'核对剩余一步和期限。', '待核':'核对原句和对象，暂不提醒。'}


def require(ok):
    if not ok:
        raise ValueError('invalid input')


def code(obj):
    return digest(encode(obj))


def read(path, checked=False):
    require(not path.is_symlink() and path.is_file())
    data = parse(path.read_text(encoding='utf8'))
    if checked:
        require(data.pop('sha256') == code(data))
    return data


def span(period):
    if re.fullmatch(r'[0-9]{4}', period):
        lo, hi = period + '-01', period + '-12'
    elif re.fullmatch(r'[0-9]{4}-Q[1234]', period):
        q = int(period[-1])
        lo, hi = (period[:4] + '-%02d' % i for i in (3*q-2, 3*q))
    else:
        require(re.fullmatch(r'[0-9]{4}-[0-9]{2}(:[0-9]{4}-[0-9]{2})?', period))
        lo, hi = period[:7], period[-7:]
    a, b = [datetime.strptime(x, '%Y-%m') for x in (lo, hi)]
    count = (b.year-a.year)*12 + b.month-a.month+1
    require(1 <= count <= 120)
    return ['%04d-%02d' % (a.year+i//12, i%12+1) for i in range(a.month-1, a.month-1+count)]


def label(s):
    require(isinstance(s, str) and 0 < len(s) <= 64 and s == s.strip()
            and s.isprintable() and not re.search(r'://|www\.|@', s))
    return s


def policy(p):
    keys = {'scope','account','self','offset','chats','period'}
    require(keys <= set(p) <= keys | {'coverage','notes','error_months','checked'})
    for name in ('scope','account','self'):
        label(p[name])
    require(re.fullmatch(r'[+-](?:[01]\d|2[0-3]):[0-5]\d', p['offset']))
    zone = datetime.fromisoformat('2000-01-01T00:00:00'+p['offset']).tzinfo
    months = span(p['period'])
    require(isinstance(p['chats'], dict) and p['chats'])
    for key, peer in p['chats'].items():
        kind, chat = key.split(':', 1)
        require(kind in ('private','group') and label(chat))
        require(label(peer) != p['self'] if kind == 'private' else peer is None)
    for m, info in p.get('coverage', {}).items():
        require(m in months and set(info) <= {'status','gap','resume'})
        require(info['status'] in ('已对账','缺段','截断','未知'))
        if info['status'] in ('缺段','截断'):
            label(info['gap'])
            label(info['resume'])
        else:
            require(set(info) == {'status'})
    require(set(p.get('error_months', {}).values()) <= set(months))
    require(isinstance(p.get('notes',{}),dict))
    require(isinstance(p.get('checked',[]),list))
    for topic in p.get('checked', []):
        require(topic in TOPICS)
    return zone, months, code([VERSION, {k:p[k] for k in keys - {'period'}}])


# Narrow, positive patterns. Unfamiliar language remains available for human review.
OBJECTS = {'接人': r'接你|接人|接我|接送|来接', '发门票':r'(?:电子)?门票|电子票',
           '发合同':r'合同', '发资料':r'资料', '发文件':r'文件', '发方案':r'方案',
           '发链接':r'链接', '发照片':r'照片', '付款':r'付款|付钱|转账', '见面':r'见面|碰面'}
BOUND = r'(?:请|我们|咱们|我)?(?:先)?(?:别联系|只想做朋友|不想再见面|不要再见面|暂时别联系|不要再联系(?:我)?了?|别再联系(?:我)?了?|不再联系了?|别再找我了?|不要再找我了?|别联系(?:我)?了?|不想见面|只做朋友|不想谈恋爱|不想再联系|别来找我|不想联系了?|先别联系了?|不要联系(?:我)?了?|不约了)'
CAUTION = r'要是|假设|转告|假如|如果|也许|要不要|需要吗|转发|有人说|能否|除非|万一|只要|的话|说了|可能|据说|转述|[他她你]说|听说|对方说|[“「”」"‘’]|[?？]|是否|是不是|能不能|可以吗|没说过.*会|不确定|考虑|打算|尽量|试试|不要取消|别取消|没有取消|取消失败|不取消|没取消|取消被拒|取消不了'
SHORT = r'取消|不用|别接|不要|没|否认|已发|发了|已办|改期|改到|推迟|不去|不约|不接|不发|搁置|暂缓|联系|朋友|算了|完成|撤回|不是|不了|停|收到|办了|已付|答应|负责|决定'


def automatic(text):
    """One candidate per action. Never use a noun alone as a commitment."""
    result = []
    for sentence in re.split(r'[。！!；;]', text):
        if not sentence:
            continue
        if re.search(CAUTION, sentence) or re.search(r'说[：:]|^.{1,8}说[^明]|[吗嘛](?:$|[，,])', sentence):
            result.append(['核对','条件、疑问或转述'])
            continue
        for clause in re.split(r'[,，\n]', sentence):
            t = clause.strip()
            if not t or re.match(r'https?://', t):
                continue
            if re.fullmatch(BOUND, t):
                result.append(['关系','联系边界' if '联系' in t or '再找我' in t else '关系边界' if '朋友' in t or '恋爱' in t else '见面边界'])
                continue
            if re.match(r'^(?:我)?(?:决定|确定要|决定要)', t):
                result.append(['决定','决定线索'])
                continue
            if re.match(r'^我(?:以前以为|原来以为|现在认为|改变了看法|意识到|发现)', t):
                result.append(['认知','看法线索'])
                continue
            objects = [obj for obj, pat in OBJECTS.items() if re.search(pat, t)]
            if re.fullmatch(r'(?:你)?(?:不用|别|不要)(?:来)?接(?:我|人)?了?', t):
                objects = ['接人']
            if len(objects) > 1:
                result.append(['核对','多个对象'])
                continue
            obj = objects[0] if objects else ''
            verb = {'接人':'接', '付款':'付|转账', '见面':'见|碰面'}.get(obj,'发|寄')
            noun = '(?:'+OBJECTS.get(obj, r'(?!)')+')'
            state = None
            if re.fullmatch(r'(?:我)?(?:没有|没|从没|并未)(?:答应|承诺|说过)(?:要)?(?:发|寄|接|付)?'+noun+r'?|(?:不是我|我不负责)(?:发|寄|接|付)?'+noun+r'?', t):
                state = '否认'
            elif re.fullmatch(noun+r'(?:不用|不要|别)(?:再)?(?:发|寄|付|接|转账|见面)?了?|(?:不用|不要|别)(?:再)?(?:发|寄|付|接|转账)了?', t):
                state = '取消'
            elif re.fullmatch(r'(?:你)?(?:不用|别|不要)(?:再)?(?:来)?(?:接|发|寄|付|转账|见面)?'+noun+r'?(?:给我|了)?|(?:'+noun+r')?(?:取消了?|不去了|算了|不约了)', t):
                state = '取消'
            elif re.fullmatch(noun+r'?(?:先)?(?:搁置|暂缓|暂停|放一放|先放着)了?', t):
                state = '搁置'
            elif re.fullmatch(noun+r'?(?:改期|改到|改成|推迟到)(?:下周|明天|后天|周[一二三四五六日天]|星期[一二三四五六日天]|[0-9月日号点时分: ]+|下月|再定|了)*', t):
                state = '改期'
            elif re.fullmatch(r'(?:我)?'+noun+r'?(?:还)?(?:没|未|没有)(?:发|办|做|付|寄|完成)'+noun+r'?(?:呢|出|完|好)?', t):
                state = '未办'
            elif re.fullmatch(r'(?:我)?(?:把)?'+noun+r'?(?:已经|已)(?:发出?|办[好完]?|完成|寄出?|付[款清]?|转账|接到|见面)'+noun+r'?(?:给你)?了?|(?:我)?'+noun+r'?(?:发|办好|寄出|付|接到)了'+noun+r'?', t):
                state = '已办'
            elif obj and re.match(r'^(?:我(?:负责|会|来|保证|答应|一定)|也会|我(?:明天|周[一二三四五六日天]))', t) and re.search(verb,t) and not re.search(r'不|没|暂|先别|否|拒|替|帮他|给他|给她|据|让|叫|别人|取消|再说|转给|转发|问问|问你|提醒|可能|估计|建议|恐怕|或者|考虑|试着|不一定|看情况',t):
                state = '承诺'
            if state == '承诺' and (('给' in t and '给你' not in t)
                                  or (obj=='接人' and '接你' not in t and '接人' not in t)
                                  or (obj.startswith('发') and not re.search(r'(?:发|寄)(?:一份|两张|一张|个|给你)?'+noun+'|'+noun+r'(?:发|寄)(?:给你|出|出去)?$',t))):
                state = None
            if state == '承诺' and not re.search('我',sentence):
                state = None
            if not obj and state:
                if '发' in t or '寄' in t:
                    obj = '发*'
                elif '接' in t:
                    obj = '接人'
                elif '付' in t:
                    obj = '付款'
            if state == '取消' and t in ('不要','别','不用','别了','不用了','不要了'):
                state = None
            if state == '已办' and obj and not re.search(verb,t):
                state = None
            if state == '取消' and re.search('发|寄',t) and obj and not obj.startswith('发'):
                state = None
            if state:
                result.append([state,obj])
            elif re.search(SHORT,t) or (len(t)<=8 and t not in ('请留意查收','好的','好','谢谢','嗯','收到啦')):
                result.append(['核对','短句或对象待核'])
    return result


def identify(row, p, chat):
    peer = p['chats'][chat]
    who = '本人' if row['sender_id'] == p['self'] else '对方' if row['sender_id'] == peer else '未核'
    flags = list(row['flags'])
    if who == '未核' or not peer:
        flags.append('group_or_identity')
    if set(flags) & {'id_conflict','recall_disputed','identity_unknown'}:
        who = '未核'
    events = []
    if not flags and row['route'] == 'text':
        events = automatic(row['clean'])
    return dict(who=who, flags=flags, actions=events)


def note_actions(items, who):
    # Optional reviewer-coded actions replace automatic suggestions on this row.
    require(type(items) is list and items and len({tuple(x) for x in items})==len(items))
    result = []
    for entry in items:
        kind, subject, event, side = entry
        label(subject)
        label(event)
        require(kind in TOPICS + STATES and side in ('事实','支持','反例'))
        require(side == '事实' or kind in TOPICS)
        require(kind not in ('成长','认知','反复问题') or who == '本人')
        require(subject not in ('发*', '*'))
        result.append([kind, subject, event, side])
    return result


def extract(doc, p, old=None):
    zone, months, scope = policy(p)
    require(doc['config']['format'] == FORMAT and doc['config']['platform'] == 'wechat'
            and doc['config']['scope'] == p['scope'])
    if old is not None:
        require(old['scope'] == scope and set(old['months']) <= set(months))
    prior = old['months'] if old else {}
    buckets = {m:[] for m in months}
    notes = p.get('notes', {})
    used = set()
    observed = set()
    errors = defaultdict(list)
    for err in doc['errors']:
        s = err['source']
        month = p.get('error_months',{}).get(s['token'],'unknown')
        errors[month].append([s['token'], s['position'], err['error']])
    require(set(p.get('error_months',{})) <= {e['source']['token'] for e in doc['errors']})
    for row in doc['messages']:
        dt = datetime.fromisoformat(row['time'].replace('Z','+00:00')).astimezone(zone)
        date = dt.isoformat()
        m = date[:7]
        key = row['chat_type']+':'+row['chat_id']
        origins = sorted((s for s in row['sources'] if s['account'] == p['account']),key=lambda s:s['token'])
        if m not in buckets or key not in p['chats'] or not origins:
            continue
        tokens = [s['token'] for s in origins]
        observed.update(tokens)
        marks = [t for t in tokens if t in notes]
        require(len(marks) <= 1 and all(notes[t] is not None for t in marks))
        used.update(marks)
        annotation = notes[marks[0]] if marks else None
        # Stable across added copies. New conflicts and withdrawals invalidate the cache.
        fingerprint = code([{k:v for k,v in row.items() if k!='sources'}, annotation])
        buckets[m].append((date,key,row,fingerprint,origins,annotation))
    require(used == set(notes))
    if old:
        require(set(old['observed']) <= observed)
    cache, monthly, changed = {}, {}, []
    for m, rows in buckets.items():
        prev = prior.get(m,{})
        memo = prev.get('memo',{})
        facts, saved = [], {}
        for date,key,row,fp,origins,annotation in rows:
            base = memo.get(fp)
            if base is None:
                base = identify(row, p, key)
                if not base['flags']:
                    base['actions'] = combine_actions(base, annotation)
            saved[fp] = base
            facts.append(dict(time=date, chat=code([scope,key])[:12], mid=code([scope,key,row['msg_id'],fp if row['msg_id'] else origins[0]['token']])[:16],
                              sources=[[s['token'],s['position']] for s in origins], **base))
        info = p.get('coverage',{}).get(m,{'status':'未知'})
        counts = Counter(f for x in facts for f in x['flags'])
        readable = [x for x in facts if not x['flags']]
        last = facts[-1] if facts else None
        status = info['status'] if facts or info['status']!='已对账' else '未知'
        meta = dict(status=status, gap=info.get('gap',''), resume=info.get('resume',''),
                    count=len(facts), text=len(readable), media=counts['media_unread'],
                    conflicts=counts['id_conflict'], flags=dict(counts), errors=errors[m],
                    start=facts[0]['time'] if facts else None, end=last['time'] if last else None,
                    last=last['mid'] if last else None, duplicates=sum(len(x['sources'])-1 for x in facts))
        monthly[m] = dict(coverage=meta, rows=facts)
        cache[m] = dict(memo=saved, coverage=info, errors=errors[m])
        if cache[m] != prev:
            changed.append(m)
    return monthly, dict(scope=scope, months=cache, observed=sorted(observed)), changed, errors['unknown']


def matches(subject, name):
    return not subject or subject == name or (subject == '发*' and name.startswith('发'))


# Only a contact ban covers all actions in a conversation.
BLOCKS = {'联系边界': None, '见面边界': {'接人','见面','约会'}, '关系边界': {'约会','恋爱邀约'}}


def combine_actions(base, annotation):
    # Deduplicate only repeated refusals on this message, never across sources.
    automatic_actions = base['actions']
    if annotation is None:
        actions = [a for a in automatic_actions if not (a[0]=='关系' and a[1] in BLOCKS)]
        covered = set()
    else:
        actions = note_actions(annotation,base['who'])
        covered = {subject for kind,subject,event,side in actions if kind=='关系' and side=='事实'}
    for kind,subject in automatic_actions:
        if kind=='关系' and subject in BLOCKS and subject not in covered:
            actions.append([kind,subject,'','事实'])
            covered.add(subject)
    return actions


def review(monthly, p, unplaced):
    tasks, timeline, topics, comparisons = [], [], defaultdict(list), []
    uncertain = bool(unplaced)
    by_chat = defaultdict(list)
    last_counts = {}
    limits = defaultdict(set)
    for month, batch in monthly.items():
        begin = len(timeline)
        meta = batch['coverage']
        if meta['status'] != '已对账' or not meta['text'] or meta['errors'] or meta['flags']:
            uncertain = True
        for r in batch['rows']:
            chat, who, date = r['chat'], r['who'], r['time']
            locator = dict(time=date, chat=chat, mid=r['mid'], who=who, sources=r['sources'])
            def add(kind, obj, **extra):
                item = dict(kind=kind, subject=obj, **locator, **extra)
                timeline.append(item)
                return item
            if r['flags']:
                add('待核', '、'.join(r['flags']))
                continue
            for kind, obj, *tag in r['actions']:
                event, side = tag or ('','事实')
                if kind in TOPICS:
                    item = add(kind,obj,event=event,side=side)
                    topics[(chat,who,kind,obj)].append(item)
                    if kind=='关系' and side=='事实' and obj in BLOCKS:
                        limits[chat].add(obj)
                    continue
                if kind == '核对':
                    add('待核',obj)
                    uncertain = True
                    continue
                if kind == '承诺':
                    entry = add(kind,obj,event=event)
                    task = dict(chat=chat, owner=who, subject=obj, event=event, state=kind,
                                history=[entry], key=code([r['mid'],obj,event])[:16])
                    previous = [x for x in by_chat[chat] if x['subject']==obj and x['owner']==who
                                and x['event']==event and x['state'] not in ('已办','取消','否认')]
                    if previous:
                        if event and len(previous)==1:
                            previous[0]['history'].append(entry)
                            continue
                        for other in previous:
                            other['state']='待核'
                        task['state']='待核'
                        uncertain = True
                    tasks.append(task)
                    by_chat[chat].append(task)
                    continue
                # A recipient can decline a service. They cannot attest that its sender acted.
                candidates = []
                for task in by_chat[chat]:
                    if task['event'] != event or not matches(obj,task['subject']):
                        continue
                    if who != task['owner'] and kind not in ('取消','改期','搁置'):
                        continue
                    prev = task['history'][-1]
                    elapsed = datetime.fromisoformat(date)-datetime.fromisoformat(prev['time'])
                    if not event and (elapsed.total_seconds() > (45*86400 if obj and obj!='发*' else 86400)):
                        continue
                    candidates.append(task)
                if len(candidates)!=1 or (not event and obj in ('','发*') and len(by_chat[chat])!=1):
                    add('待核', (obj or '未指明事项')+' · '+kind)
                    uncertain = True
                    continue
                task = candidates[0]
                before = task['state']
                if before == kind:
                    # Preserve separate sources without counting another transition.
                    task['history'].append(add('同一结果',task['subject'],result=kind,event=event))
                    continue
                if (date == task['history'][-1]['time'] or before in ('待核','取消','否认')
                        or (before=='已办' and kind not in ('否认','未办'))):
                    kind = '待核'
                    uncertain = True
                task['state'] = kind
                task['history'].append(add(kind,task['subject'],event=event))
        now = Counter(t['state'] for t in tasks if t['owner']=='本人')
        comparisons.append(dict(month=month, as_of=dict(now), previous=last_counts,
                                transitions=sum(x['kind'] in STATES for x in timeline[begin:])))
        last_counts = dict(now)
    for task in tasks:
        rules = limits.get(task['chat'], ())
        task['restricted'] = any(BLOCKS[k] is None or task['subject'] in BLOCKS[k] for k in rules)
        task['next'] = ('有明确边界，停止相关接触。仅核本人记录。' if task['restricted']
                        else '只核手头凭据，不建议联系。' if rules and task['state'] in ('承诺','未办','改期')
                        else NEXT[task['state']])
    trends = []
    for (chat, who, kind, obj), rows in sorted(topics.items()):
        positive = [x for x in rows if x['side']=='支持']
        opposing = [x for x in rows if x['side']=='反例']
        enough = (len({x['event'] for x in positive})>=2 and len({x['time'][:7] for x in positive})>=2
                  and len({x['mid'] for x in positive})>=2)
        why = ('存在反例，分别看适用条件' if opposing else '仅个案，独立事件不足' if not enough
               else '资料有缺口或待核' if uncertain else '未核反例' if kind not in p.get('checked',[])
               else '跨月重复出现，限本期已核事件')
        trends.append(dict(topic=kind, subject=obj, who=who, chat=chat,
                           facts=[x['mid'] for x in rows], against=[x['mid'] for x in opposing],
                           inference=why, qualified=why.startswith('跨月')))
    pending = [t for t in tasks if t['owner']=='本人' and not t['restricted'] and t['state'] in ('承诺','未办','改期')]
    return dict(period=p['period'],offset=p['offset'], months=monthly, unplaced=unplaced,
                timeline=timeline, tasks=tasks, pending=len(pending), comparison=comparisons,
                boundaries={k:sorted(v) for k,v in limits.items()},
                trends=trends, incomplete=uncertain, next_step=(
                    '只核手中的'+pending[0]['subject']+'凭据，遵守已明确的边界，不建议联系。'
                    if pending and pending[0]['chat'] in limits else
                    '先核'+pending[0]['subject']+'的最近结果，再决定是否还需处理。' if pending else
                    '只在列明的会话内遵守相应边界，暂停相关接触。' if limits else
                    '先补齐缺段、媒体或待核记录，再看结论。' if uncertain else
                    '挑一次有明确结果的做法，下次对照实际结果。'))


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f6f5ef;color:#17352f;font:16px/1.65 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:980px;padding:24px;margin:auto}header{padding:32px;border-radius:22px;background:#123e38;color:white}
h1,h2,h3,p{margin:0 0 .6em}h1{font:600 clamp(28px,5vw,44px)/1.3 Georgia,serif}
header small{color:#c4e5da;letter-spacing:.12em}nav{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0}
a{color:#146156;text-underline-offset:4px}nav a{border:1px solid #b5cec2;border-radius:24px;padding:4px 10px;text-decoration:none}
section{padding:22px;border-radius:16px;background:white;margin:18px 0}article{border-left:2px solid #b9d6cc;margin-left:5px;padding:0 0 20px 22px;position:relative}
article:before{content:"";position:absolute;top:8px;left:-7px;border:2px solid white;border-radius:50%;width:9px;height:9px;background:#146156}
small,time{color:#526a61;font-size:14px}summary{cursor:pointer}b{color:#95441b}details{margin:6px 0}code{font-size:.85em}li{margin:.4em 0}
@media(max-width:550px){main{padding:12px}section,header{padding:15px}article{padding-left:15px}}
"""


def render(d):
    def esc(v):
        return escape(str(v))
    def ref(x):
        return '<a href="#r%s">%s · 会话 %s · 消息 %s</a>' % (x['mid'],esc(x['time'][:16].replace('T',' ')),x['chat'],x['mid'])
    def view(state):
        return '、'.join(k+' '+str(v) for k,v in state.items()) or '未见可归属事项'
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>知己 · 私人回顾</title><style>'+STYLE+'</style><main id="top">',
             '<header><small>知己　/　仅本人 · 离线</small><h1>'+esc(d['period'])+'　回看与下一步</h1>',
             '<p>'+esc(d['next_step'])+'</p>本人待核行动 '+str(d['pending'])+' 件 · UTC'+esc(d['offset'])+
             ' · '+('资料或判断有缺口' if d['incomplete'] else '按提供的清单核对')+'</header>',
             '<nav><a href="#actions">承诺</a><a href="#review">复盘</a>'+
             ''.join('<a href="#m'+m+'">'+m+'</a>' for m in d['months'])+'</nav>',
             '<section id="actions"><h2>承诺与搁置</h2><p>以下是对话线索，已办只表示本人或对方的陈述。没有修改任何待办。</p>']
    out = parts.append
    for chat, rules in d['boundaries'].items():
        out('<p>仅会话 '+esc(chat)+' · '+esc('、'.join(rules))+
            (' · 停止联系' if '联系边界' in rules else ' · 暂停相关接触')+'</p>')
    if not d['tasks']:
        out('<p>未知 · 没有可单独核实的承诺。</p>')
    for task in d['tasks']:
        out('<details open><summary>'+task['owner']+' · '+esc(task['subject'])+' <b>'+task['state']+
            '</b></summary>'+task['next']+'<ol>')
        for x in task['history']:
            out('<li>'+ref(x)+'　'+x['kind']+'</li>')
        out('</ol></details>')
    out('</section><section id="review"><h2>事实、推断和未知</h2>')
    for title, items, suggestion in [('认知变化与反证',['认知'],'找一次改变想法的具体结果，再对照例外。'),
          ('关系阶段和关键事件',['关系','决定','事件'],'按最近明确边界行动，不能从沉默推断关系。'),
          ('反复问题与成长',['反复问题','成长'],'下次试一个具体做法，记录实际效果。')]:
        out('<h3>'+title+'</h3>')
        hits = [x for x in d['timeline'] if x['kind'] in items]
        if not hits:
            out('<p>未知 · 缺少可核事件。</p>')
        for x in hits:
            out('<p>事实线索 · '+x['who']+' '+esc(x['subject'])+' '+esc(x['event'])+' · '+x['side']+' '+ref(x)+'</p>')
        for t in d['trends']:
            if t['topic'] in items:
                out('<p>推断 · 会话 '+t['chat']+' · '+esc(t['subject'])+' · '+t['inference']+'。</p>')
        out('<p><small>'+suggestion+'</small></p>')
    out('</section><h2>时间轴与月末对照</h2><p>只列所选期间内能核实的变化。覆盖首尾不证明中间连续。点击消息查看定位。</p>')
    if d['unplaced']:
        out('<p>整份清洗报告有 '+str(len(d['unplaced']))+' 个错误无法归月，见报告 unplaced，不计入具体会话。</p>')
    grouped = defaultdict(list)
    for item in d['timeline']:
        grouped[item['time'][:7]].append(item)
    for cmp in d['comparison']:
        m = cmp['month']
        batch = d['months'][m]
        c = batch['coverage']
        out('<section id="m'+m+'"><h2>'+m+'</h2>')
        if c['count']:
            out('<p>'+esc(c['start'])+' 至 '+esc(c['end'])+'</p>')
        else:
            out('<p>本月无资料，不推断沉默。</p>')
        out('<p>文字 %d / %d　未读媒体 %d　解析失败 %d　冲突 %d　%s</p>' %
            (c['text'],c['count'],c['media'],len(c['errors']),c['conflicts'],c['status']))
        out('<p>缺段或截断 '+esc(c['gap'] or ('未报缺口' if c['status']=='已对账' else '未知'))+
            ' · 续读 '+esc(c['resume'] or c['last'] or '从月初补查')+'</p>')
        out('<p>本人事项 · 前期 '+view(cmp['previous'])+' → 本期 '+view(cmp['as_of'])+'</p>')
        for x in grouped[m]:
            out('<article><time>'+ref(x)+'</time><br>'+x['who']+' · <b>'+esc(x['kind'])+
                    '</b>　'+esc(x['subject'])+' '+esc(x.get('event',''))+'</article>')
        out('<details><summary>本月消息和错误定位</summary>')
        for row in batch['rows']:
            out('<p id="r'+row['mid']+'">'+esc(row['time'])+' · '+row['mid']+'<br>'+
                '<br>'.join('<code>'+esc(t)+'</code> '+esc(pos) for t,pos in row['sources'])+'</p>')
        for token,pos,reason in c['errors']:
            out('<p>'+esc(reason)+' · '+esc(pos)+' · '+esc(token)+'</p>')
        out('</details><a href="#top">回到开头</a></section>')
    out('</main></html>')
    return ''.join(parts).encode('utf8')


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(1, '请检查参数，使用 --help 查看格式。\n')


def main():
    parser = Parser(description=NOTICE, allow_abbrev=False)
    parser.add_argument('--local-only',action='store_true')
    parser.add_argument('--policy',type=Path)
    parser.add_argument('--report',type=Path)
    parser.add_argument('--save',type=Path)
    parser.add_argument('--remember',action='store_true')
    parser.add_argument('--reuse',type=Path)
    args = parser.parse_args()
    if not args.local_only or not args.policy or not args.report or (args.remember and not args.save) or (args.reuse and not args.remember):
        print(NOTICE)
        return 1
    p = read(args.policy)
    policy(p)
    old = read(args.reuse,True) if args.reuse else None
    if old:
        _, months, scope = policy(p)
        require(old['scope']==scope and set(old['months']) <= set(months))
    batch, memory, changes, unplaced = extract(read(args.report,True),p,old)
    d = review(batch,p,unplaced)
    conclusions = {x['key']:code([x['state'],x['next'],[r['mid'] for r in x['history']]]) for x in d['tasks']}
    findings = {code([t['topic'],t['who'],t['subject'],t['chat']]):code(t) for t in d['trends']}
    old_findings = old['findings'] if old else {}
    memory['findings'] = findings
    before = old['conclusions'] if old else {}
    memory['conclusions'] = conclusions
    if args.remember:
        d['changed_months'] = changes
        d['changed_findings'] = sorted(k for k in set(old_findings)|set(findings)
                                       if old_findings.get(k)!=findings.get(k))
        d['changed_tasks'] = sorted(k for k in set(before)|set(conclusions) if before.get(k)!=conclusions.get(k))
    if args.save:
        files = {'review.json':encode(d)+b'\n','timeline.html':render(d)}
        if args.remember:
            files['memory.json'] = encode(dict(memory,sha256=code(memory)))+b'\n'
        args.save.mkdir(mode=0o700)
        for name,payload in files.items():
            path = args.save/name
            with path.open('xb') as f:
                f.write(payload)
            require(path.read_bytes()==payload)
    print(encode(dict(months=len(batch), messages=sum(len(v['rows']) for v in batch.values()),
                      pending=d['pending'], incomplete=d['incomplete'])).decode())
    return 2 if d['incomplete'] else 0


if __name__=='__main__':
    os.umask(0o077)
    try:
        sys.exit(main())
    except Exception:
        sys.exit('未完成。请核对授权范围、清洗报告、月档和新输出目录，勿采用残件。')
