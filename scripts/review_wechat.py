"""Private, offline review of a cumulative clean_wechat report. Python 3.9+."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from html import escape
import os
from pathlib import Path
import re
import sys

import semantic_turns as turns
import clarify_turn
import daily_review
import primary_read
from clean_wechat import parse, digest, encode, FORMAT

NOTICE = ('先核授权。仅供本人使用的本机 Python 程序，读取所选清洗报告全文件、'
          '范围说明和获准的旧月档。仅分析指定账号、会话和期间。不联网，不读取媒体。'
          '默认只在内存预览。保存会在指定新目录写入未加密的报告、时间轴，'
          '另准许记忆才保存月档。默认终端只报资料计数。--daily 只在终端显示历史线索、未核范围和物件短名。另准许 --context 时读取最多三行原文，和 --daily 合用时只输出到终端。--locate 只列定位，--trace 单独只读一条，均限日常模式。云端助手可能收到输入、日志和工具输出。'
          '未确认处理方、范围、去向和权限时，请勿输入。')
VERSION = 'zhiji.months.16'
TOPICS = ['认知', '关系', '决定', '事件', '反复问题', '成长'] + turns.TOPIC_TYPES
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
    require(keys <= set(p) <= keys | {'coverage','notes','error_months','checked','corrections'})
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


automatic = turns.classify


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
        require(not subject.endswith('*'))
        result.append([kind, subject, event, side])
    return result


def extract(doc, p, old=None, focus=None, labels=None, daily_texts=None):
    texts = {}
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
        require(not observed.intersection(tokens) and len(tokens)==len(set(tokens)))
        observed.update(tokens)
        if not row['flags'] and row['route']=='text':
            texts.update(dict.fromkeys(tokens,row['clean']))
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
            facts.append(dict(annotated=annotation is not None,time=date, chat=code([scope,key])[:12], mid=code([scope,key,row['msg_id'],fp if row['msg_id'] else origins[0]['token']])[:16],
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

    request = turns.connect(monthly,texts,p,scope,errors['unknown'],focus,labels)
    if daily_texts is not None:
        require(old is None and focus is None)
        daily_texts.update(texts)
    if focus is not None:
        require(request is not None)
        return request
    for m,section in monthly.items():
        # Neighbouring months can change the interpretation of a short reply.
        cache[m]['links'] = code([{k:v for k,v in row.items() if k!='sources'} for row in section['rows']])
        if cache[m] != prior.get(m):
            changed.append(m)
    return monthly, dict(scope=scope, months=cache, observed=sorted(observed)), changed, errors['unknown']


def matches(subject, name):
    return turns.matches(subject,name)


# Only a contact ban covers all actions in a conversation.
BLOCKS = {
    '联系边界': None, '见面边界': {'接人','见面','约会'}, '关系边界': {'约会','恋爱邀约'},
    '电话边界': {'打电话','回电话','给你打电话','给你回电话','致电'},
    '到访边界': {'上门','到访','登门','去你家','去找你','上门拜访'},
    '消息边界': {'发消息','给你发消息'},
}


def local_only(rules):
    return bool(rules) and all(k in turns.LOCAL for k in rules)


def combine_actions(base, annotation):
    # Deduplicate only repeated refusals on this message, never across sources.
    automatic_actions = base['actions']
    if annotation is None:
        actions = [a for a in automatic_actions if not (a[0]=='关系' and a[1] in BLOCKS)]
        covered = set()
    else:
        actions = note_actions(annotation,base['who'])
        covered = {subject for kind,subject,event,side in actions if kind=='关系' and side=='事实'}
    for kind,subject,*_ in automatic_actions:
        if kind=='关系' and subject in BLOCKS and subject not in covered:
            actions.append([kind,subject,'','事实'])
            covered.add(subject)
    return actions


def attach_followup(tasks,r,add):
    """Attribute evidence by role and action. A receipt is independent of sender status."""
    for reason,noun,*speaker in r.get('checks',[]):
        return_call=reason in ('暂缓回电','免回本次电话','仍提回电')
        pickup=reason in ('另有人接手','等确认再取')
        receipt=reason in ('未收件','收件')
        version=reason.startswith('旧版')
        candidates=[]
        if not r['ordered']:
            return
        for task in tasks:
            name=task['subject']
            last=task['history'][-1]
            same=task['owner']==r['who']
            if (task['event'] or task['state'] in ('取消','否认') or
                    not 0<turns.seconds(last,r)<=86400):
                continue
            if return_call:
                if same or name not in BLOCKS['电话边界'] or task['state'] not in ('承诺','改期','未办'):
                    continue
            elif pickup:
                if (same or not name.startswith(('取','拿')) or (noun and name[1:]!=noun)
                        or task['state'] not in ('承诺','改期','未办')):
                    continue
                if not noun and r.get('reply_to')!=last['mid']:
                    continue
            else:
                if (not name.startswith(('发','寄','送','交','带')) or name in BLOCKS['消息边界']
                    or (noun and name[1:]!=noun) or task['state']!='已办'):
                    continue
                if version:
                    if not name.startswith('发') or (speaker[0]=='你')==same:
                        continue
                elif same:
                    continue
                if not noun:
                    if (last['mid']!=r.get('reply_to') or last.get('result',last['kind'])!='已办'
                            or not r.get('sole_result')):
                        continue
            candidates.append(task)
        if len(candidates)!=1:
            return
        t=candidates[0]
        if reason=='仍提回电':
            entry=add('请求',t['subject'],event='',side='事实',unconfirmed=True)
        elif receipt:
            entry=add(reason,noun or turns.target(t['subject']) or '未指明事项',event='',side='事实',
                      inferred=not noun)
        else:
            if version:
                t['outcome_conflict']=True
                t['version_issue']=True
                t['state']='待核'
            else:
                t['state']='搁置' if reason in ('暂缓回电','等确认再取') else '取消'
            entry=add(t['state'],t['subject'],event='',correction=reason)
        t['history'].append(entry)
        return reason


def review(monthly,p,unplaced,*,labels=None,texts=None):
    """Return the same historical view as the CLI to callers that import this module."""
    return daily_review.history(monthly,p['period'],p['offset'],unplaced,labels,texts)


def _rule_hypotheses(monthly, p, unplaced):
    """Internal rule hypotheses only. Never pass these to a reader or storage."""
    queue = []
    tasks, timeline, topics, comparisons = [], [], defaultdict(list), []
    uncertain = bool(unplaced)
    by_chat = defaultdict(list)
    last_counts = {}
    limits = defaultdict(set)
    refused_by = defaultdict(set)
    for month, batch in monthly.items():
        begin = len(timeline)
        meta = batch['coverage']
        if meta['status'] != '已对账' or not meta['text'] or meta['errors'] or meta['flags']:
            uncertain = True
        for r in batch['rows']:
            chat, who, date = r['chat'], r['who'], r['time']
            locator = dict(time=date, chat=chat, mid=r['mid'], who=who, sources=r['sources'])
            if 'review_hint' in r:
                queue.append(dict(**locator,**r['review_hint'],assessment=r.get('assessment')))
            if 'bundle' in r:
                locator['bundle']=r['bundle']
            if 'basis' in r:
                locator['basis']=r['basis']
            if 'slot' in r:
                locator['slot'] = r['slot']
            if 'context_mid' in r:
                locator['context_mid'] = r['context_mid']
            def add(kind, obj, **extra):
                item = dict(kind=kind, subject=obj, **locator, **extra)
                timeline.append(item)
                return item
            if r['flags']:
                add('待核', '、'.join(r['flags']))
                continue
            if 'proposal' in r:
                uncertain = True
                for k,sub,e,side in r['proposal']['notes']:
                    add('校订待核',k+' · '+sub,event=e,side=side,refs=r['proposal']['refs'])
            linked=set()
            for hint in r.get('checks',[]):
                reason=attach_followup(by_chat[chat],dict(r,checks=[hint]),add)
                if reason:
                    linked.add(reason)
                    if reason.startswith('旧版'):
                        uncertain=True
                elif hint[0] not in ('收件','未收件'):
                    add('待核',hint[0],unlinked=True)
                    uncertain=True
                elif not any(a[0]=='收件' for a in r['actions']):
                    add(hint[0],hint[1] or '未指明事项',unlinked=True)
                    uncertain=True
            if r.get('requested_version'):
                request=add('请求',r['requested_version'],event='',side='事实',unconfirmed=True,
                            correction='请求补新版')
                targets=[t for t in by_chat[chat] if t['subject']==r['requested_version'] and
                         t.get('version_issue') and t['owner']!=who and not t['event']
                         and 0<turns.seconds(t['history'][-1],r)<=86400]
                if len(targets)==1:
                    targets[0]['history'].append(request)
                else:
                    request['unlinked']=True
            for kind, obj, *tag in r['actions']:
                if (linked & {'收件','未收件'} and kind=='收件') or (
                        any(x.startswith('旧版') for x in linked) and kind in turns.STATUS_REVIEW):
                    continue
                event, side = tag or ('','事实')
                if kind=='步骤':
                    # Completing a collection step is only progress on a handoff.
                    if any(t['subject']==obj and t['owner']==who and not t['event'] for t in by_chat[chat]):
                        kind='已办'
                    else:
                        kind,obj='进展',turns.target(obj)
                if kind in TOPICS:
                    item = add(kind,obj,event=event,side=side)
                    if kind in ('进展','抵达','收件'):
                        # Supporting evidence never counts as completion.
                        related = [t for t in by_chat[chat] if
                                   (t['owner']!=who)==(kind=='收件') and t['event']==event
                                   and t['state'] not in ('取消','否认','待核')
                                   and (kind!='收件' or event or (t['subject'].startswith(('送','带','交','寄','发','还')) and
                                        r.get('ordered',True) and t['subject'] not in BLOCKS['消息边界']))
                                   and (kind=='收件' or t['state']!='已办')
                                   and 0<turns.seconds(t['history'][-1],r)<=86400
                                   and (matches(obj,t['subject']) or
                                        (obj in ('准备中','抵达地点') and r.get('adjacent_mid')==t['history'][-1]['mid']
                                         and t['subject'].startswith(('接','带','送','交','取','拿','见面'))))]
                        if len(related)==1:
                            related[0]['history'].append(item)
                        else:
                            uncertain=True
                            item['unlinked']=True
                    if kind in ('短答','条件','意愿','请求'):
                        item['unconfirmed']=True
                    if kind not in turns.TOPIC_TYPES or kind in ('观点','修正','意愿','条件','行动'):
                        topics[(chat,who,kind,obj)].append(item)
                    if kind=='关系' and side=='事实' and obj in BLOCKS:
                        limits[chat].add(obj)
                        if obj in turns.LOCAL:
                            refused_by[chat,obj].add(who)
                    continue
                if kind in turns.STATUS_REVIEW:
                    # For an elliptical correction, follow the evidence link to a
                    # unique earlier result rather than picking the last open task.
                    shortened = not obj or obj.endswith('*')
                    prior_mid = r.get('correction_mid')
                    matching = []
                    for task in by_chat[chat]:
                        if task['owner']!=who or task['event']!=event or task['state'] in ('取消','否认'):
                            continue
                        last = task['history'][-1]
                        if not matches(obj,task['subject']) or turns.seconds(last,r)>45*86400:
                            continue
                        if shortened and (last['mid']!=prior_mid or (
                                last.get('result',last['kind']) not in ('已办','未办')
                                and last.get('correction')!='结果存疑')):
                            continue
                        matching.append(task)
                    if len(matching)!=1:
                        add('待核',(obj or '未指明事项')+' · '+kind,unlinked=True)
                        uncertain=True
                        continue
                    task=matching[0]
                    last=task['history'][-1]
                    conflict=(kind=='结果存疑' or task['state']=='待核'
                              or (last['time']==date and last['mid']!=r['mid']))
                    if conflict:
                        if task['state']!='待核':
                            task['outcome_conflict']=True
                        uncertain=True
                    task['state']='待核' if conflict else '未办'
                    task['history'].append(add(task['state'],task['subject'],event=event,correction=kind))
                    continue
                if kind == '核对':
                    add('待核',obj)
                    uncertain = True
                    continue
                if kind == '承诺':
                    entry = add(kind,obj,event=event)
                    task = dict(chat=chat, owner=who, subject=obj, event=event, state=kind,
                                history=[entry], key=code([r['mid'],obj,event])[:16])
                    if obj.startswith('代问'):
                        task['scope']='只承诺询问，办理结果未知'
                    if 'bundle' in r:
                        task['bundle']=r['bundle']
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
                    if task['event'] != event or (obj!=task['subject'] if event else not matches(obj,task['subject'])):
                        continue
                    if r.get('recipient_only') and who==task['owner']:
                        continue
                    if who != task['owner'] and (r.get('owner_only') or kind not in ('取消','改期','搁置')):
                        continue
                    prev = task['history'][-1]
                    elapsed = datetime.fromisoformat(date)-datetime.fromisoformat(prev['time'])
                    if not event and (elapsed.total_seconds() > (45*86400 if obj and not obj.endswith('*') else 86400)):
                        continue
                    candidates.append(task)
                if len(candidates)!=1 or (not event and (not obj or obj.endswith('*')) and (len(by_chat[chat])!=1 or not r.get('short_safe'))):
                    if not candidates and kind=='已办' and obj and not obj.endswith('*'):
                        add('行动',obj,event=event,side='事实',unlinked=True)
                    else:
                        add('待核', (obj or '未指明事项')+' · '+kind)
                    uncertain = True
                    continue
                task = candidates[0]
                before = task['state']
                if before == kind and kind!='改期':
                    # Preserve separate sources without counting another transition.
                    task['history'].append(add('同一结果',task['subject'],result=kind,event=event))
                    continue
                if (task.get('outcome_conflict') and kind in ('已办','未办') and obj==task['subject']
                        and date>task['history'][-1]['time']):
                    task.pop('outcome_conflict')
                    task.pop('version_issue',None)
                elif task.get('version_issue') and kind=='搁置' and obj==task['subject'] and date>task['history'][-1]['time']:
                    # The current pause and the earlier version dispute both stand.
                    pass
                elif (date == task['history'][-1]['time'] or before in ('待核','取消','否认')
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
        task['restricted'] = any((BLOCKS[k] is None or task['subject'] in BLOCKS[k])
                                 and (k not in turns.LOCAL or refused_by[task['chat'],k]-{task['owner']}) for k in rules)
        task['next'] = ('有明确边界，停止相关接触。仅核本人记录。' if task['restricted']
                        else '单独核对这件事，不推断其他渠道已获许可。' if local_only(rules) and task['state'] in ('承诺','未办','改期')
                        else '只核手头凭据，不建议联系。' if rules and task['state'] in ('承诺','未办','改期')
                        else NEXT[task['state']])
        if task.get('version_issue') and not task['restricted']:
            task['next']=('先暂停发送。' if task['state']=='搁置' else '')+'旧版发出有自述，正确版本是否交付仍待核，不自行补发。'
        elif task['history'][-1]['kind'] in ('收件','未收件') and not task['restricted']:
            task['next']='单独保留收件方的说法，不代为验收或销账。'
    trends = []
    contrary = defaultdict(list)
    refusals = defaultdict(list)
    for x in timeline:
        if x.get('side')=='反例':
            contrary[x['chat'],x['who'],x['subject'],x['kind']].append(x)
        if x['kind']=='关系' and x['subject'] in BLOCKS and x['subject'] not in turns.LOCAL and x['side']=='事实':
            refusals[x['chat']].append(x)
    for (chat, who, kind, obj), rows in sorted(topics.items()):
        positive = [x for x in rows if x['side']=='支持']
        opposing = [x for x in rows if x['side']=='反例']
        if kind in ('意愿','关系','认知','观点','修正'):
            axis = ('观点','修正','认知') if kind in ('观点','修正','认知') else ('关系','意愿')
            others = [r for k in axis for r in contrary[chat,who,obj,k]]
            if kind in ('关系','意愿'):
                others.extend(refusals[chat])
            opposing = list({x['mid']:x for x in opposing+others}.values())
        enough = (len({x['event'] for x in positive if x['event']})>=2
                  and kind not in ('意愿','条件','观点','修正') and len({x['time'][:7] for x in positive})>=2
                  and len({x['mid'] for x in positive})>=2)
        why = ('存在反例，分别看适用条件' if opposing else '仅个案，独立事件不足' if not enough
               else '资料有缺口或待核' if uncertain else '未核反例' if kind not in p.get('checked',[])
               else '跨月重复出现，限本期已核事件')
        trends.append(dict(topic=kind, subject=obj, who=who, chat=chat,
                           facts=[x['mid'] for x in rows], against=[x['mid'] for x in opposing],
                           inference=why, qualified=why.startswith('跨月')))
    conflicts = [t for t in tasks if t.get('outcome_conflict') and not t['restricted']]
    unreceived=[t for t in tasks if not t['restricted'] and t['history'][-1]['kind']=='未收件']
    pending = [t for t in tasks if t['owner']=='本人' and not t['restricted'] and t['state'] in ('承诺','未办','改期')]
    result=dict(period=p['period'],offset=p['offset'], months=monthly, unplaced=unplaced,
                timeline=timeline, review_queue=queue, tasks=tasks, pending=len(pending), comparison=comparisons,
                boundaries={k:sorted(v) for k,v in limits.items()},
                contrasts=list(turns.compare(timeline)), trends=trends, incomplete=uncertain, next_step=(
                    '先核对'+conflicts[0]['subject']+'的前后结果，暂不销项或联系。' if conflicts else
                    '核对'+unreceived[0]['subject']+'的发送记录和收件反馈，不自动补发或销账。' if unreceived else
                    '遵守原句限定的范围。其余事项分开核实，不推断其他联系许可。'
                    if pending and local_only(limits.get(pending[0]['chat'])) else
                    '只核手中的'+pending[0]['subject']+'凭据，遵守已明确的边界，不建议联系。'
                    if pending and pending[0]['chat'] in limits else
                    '先核'+pending[0]['subject']+'的最近结果，再决定是否还需处理。' if pending else
                    '只在列明的会话内遵守相应边界，暂停相关接触。' if limits else
                    '先补齐缺段、媒体或待核记录，再看结论。' if uncertain else
                    '挑一次有明确结果的做法，下次对照实际结果。'))

    return result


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
    # Internal callers may pass a raw rule graph. Only ever draw a fresh history projection.
    if d.get('format')!=daily_review.HISTORY_FORMAT:
        d=daily_review.history(d['months'],d['period'],d['offset'],d['unplaced'])
    def esc(v):
        return escape(str(v))
    def ref(line):
        key=esc(line['mid'])
        return '<a href="#r%s">%s · 仅会话 %s · 消息 %s</a>' % (
            key,esc(line['time'].replace('T',' ')),esc(line['chat']),key)
    parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           '<title>知己 · 历史线索</title><style>'+STYLE+'</style><main id="top">',
           '<header><small>知己　/　仅本人 · 离线 · UTC'+esc(d['offset'])+'</small>',
           '<h1>'+esc(d['period'])+'　历史线索</h1><p>'+esc(daily_review.HISTORY_NOTICE)+'</p>',
           '<p>'+('覆盖有缺口，请核对下列月份和来源。' if d['gaps'] else '覆盖按材料登记，首尾时间不保证中间连续。')+'</p></header>',
           '<nav><a href="#queue">语境定位</a>'+''.join('<a href="#m'+esc(m)+'">'+esc(m)+'</a>' for m in d['months'])+'</nav>']
    out=parts.append
    if d['unplaced']:
        out('<section><h2>无法归月的解析错误</h2>')
        for token,pos,reason in d['unplaced']:
            out('<p>'+esc(reason)+' · '+esc(pos)+' · '+esc(token)+'</p>')
        out('</section>')
    out('<section id="queue"><h2>语境定位</h2><p>仅列部分邻句入口。其他月份的限定和相反证据仍需逐页看原话。</p>')
    for q in d['review_queue']:
        out('<p>'+ref(q)+' · '+esc(q['who'])+' · 检索线索　'+esc('、'.join(q['topics']) or '对象待查')+
            ' · 待核　'+esc(' '.join(q['verify']))+'</p>')
    out('</section>')
    for m,b in d['months'].items():
        c=b['coverage']
        out('<section id="m'+esc(m)+'"><h2>'+esc(m)+'</h2>')
        if c['count']:
            out('<p>'+esc(c['start'])+' 至 '+esc(c['end'])+'</p>')
        else:
            out('<p>本月无资料，不推断沉默。</p>')
        out('<p>文字 %d / %d　未读媒体 %d　解析失败 %d　冲突 %d　%s</p>' %
            (c['text'],c['count'],c['media'],len(c['errors']),c['conflicts'],esc(c['status'])))
        out('<p>缺段或截断 '+esc(c['gap'] or ('未报缺口' if c['status']=='已对账' else '未知'))+
            ' · 续读 '+esc(c['resume'] or c['last'] or '从月初补查')+'</p>')
        for r in b['rows']:
            tags=r['topics']+r['signals']+r['flags']
            out('<article><time>'+ref(r)+'</time><br>'+esc(r['who'])+' · 检索线索　<b>'+
                esc('、'.join(tags) or '对象与事项待查')+'</b>')
            for k,label in [('mentioned_time','提到的时间'),('bundle','同组定位')]:
                if k in r:
                    out(' · '+label+' '+esc(r[k]))
            out('<p>待核　'+esc(' '.join(r['verify']))+'</p>')
            if r.get('previous_mid') and r['previous_mid'] not in r.get('window',[]):
                out(' <a href="#r'+esc(r['previous_mid'])+'">同会话前句，未核是否同一事项</a>')
            for key in r.get('window',[]):
                if key!=r['mid']:
                    out(' <a href="#r'+esc(key)+'">邻句 '+esc(key)+'</a>')
            out('<details id="r'+esc(r['mid'])+'"><summary>原始出处 · '+esc(r['sources'][0][1])+'</summary>')
            for token,pos in r['sources']:
                out('<p>'+esc(pos)+' · <code>'+esc(token)+'</code></p>')
            out('</details></article>')
        for token,pos,reason in c['errors']:
            out('<p>'+esc(reason)+' · '+esc(pos)+' · '+esc(token)+'</p>')
        out('<a href="#top">回到开头</a></section>')
    out('</main></html>')
    return ''.join(parts).encode('utf8')


def ledger(view,memory):
    # Store change detection only, never rule decisions or raw text.
    require(set(memory['months'])==set(view['months']))
    return dict(format=daily_review.HISTORY_FORMAT,scope=memory['scope'],observed=memory['observed'],
                months={m:code([sorted(b['memo']),b['coverage'],b['errors'],b['links'],
                                [[r.get('previous_mid'),r['verify']] for r in view['months'][m]['rows']]])
                        for m,b in memory['months'].items()})


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(1, '请检查参数，使用 --help 查看格式。\n')


def main():
    parser = Parser(description=primary_read.NOTICE+' '+NOTICE, allow_abbrev=False)
    parser.add_argument('--local-only',action='store_true')
    parser.add_argument('--policy',type=Path)
    parser.add_argument('--report',type=Path)
    parser.add_argument('--save',type=Path)
    parser.add_argument('--remember',action='store_true')
    parser.add_argument('--reuse',type=Path)
    parser.add_argument('--primary',action='store_true',help='日常主读。当前助手按授权顺读原文。须专用范围说明，禁止保存或改权限。')
    parser.add_argument('--reader',choices=['local','hosted'],help='主读必填。核对当前助手实际运行环境与原文授权。')
    parser.add_argument('--after',help='仅主读。上页续读位置。')
    parser.add_argument('--reply',choices=['-'],help='仅主读。从标准输入核对本次自然语言答复的逐项出处。')
    parser.add_argument('--daily',action='store_true',help='仅在获准的私人终端查历史线索，未经上下文核实，不得据此行动。含短物件名和出处，不可与保存或记忆合用。')
    lookup=parser.add_mutually_exclusive_group()
    lookup.add_argument('--locate',action='store_true',help='仅与 --daily 合用。在已授权范围列定位、角色和检索线索，不含原文。')
    lookup.add_argument('--trace',metavar='MID',help='仅与 --daily 合用。按唯一定位回读单句，不提供校订入口。')
    parser.add_argument('--span',nargs=2,type=int,metavar=('START','END'),help='仅与 --trace 合用，按本句起止位置找同一人同一会话的相同词，只返回定位。')
    parser.add_argument('--context',help='指定来源 token。--daily 也可指定一条消息 mid，仅读必要片段。另准保存时单用 --save。')
    parser.add_argument('--answers',type=Path,help='辅助校订数组。--daily --answers - 从标准输入读取，只核格式和依据，不进入月档。')
    parser.add_argument('--answer-index',type=int,help='显式单独复核数组中第几条，从 1 起。其余答卷不导入。')
    args = parser.parse_args()
    try:
        return run_review(args)
    except clarify_turn.AnswerError as exc:
        if args.answer_index is not None:
            # The selected one-item list still belongs to the original array.
            raise clarify_turn.AnswerError(args.answer_index,exc.reason) from None
        raise


def run_review(args):
    if args.primary:
        return primary_read.run(args,read,policy)
    require(args.after is None and args.reply is None and args.reader is None)
    require(args.answer_index is None or args.answers is not None)
    if not args.local_only or not args.policy or not args.report or (args.remember and not args.save) or (args.reuse and not args.remember):
        print(NOTICE)
        return 1
    require(not args.daily or not (args.save or args.remember or args.reuse))
    lookup=args.locate or args.trace is not None
    require(not lookup or (args.daily and args.context is None and args.answers is None))
    require(args.span is None or args.trace is not None)
    labels={} if args.daily else None
    p = read(args.policy)
    policy(p)
    require(all('answers' not in x for x in p.get('corrections',{}).values()))
    if args.answers is not None:
        require(args.context is None and (args.save or args.daily) and not args.remember and not args.reuse)
        if args.answers==Path('-'):
            require(args.daily and not sys.stdin.isatty())
            raw=sys.stdin.read(262145)
            require(len(raw)<=262144)
            answers=parse(raw)
        else:
            answers=read(args.answers)
        if args.answer_index is not None:
            require(type(answers) is list and 1<=args.answer_index<=len(answers)<=50)
            answers=[answers[args.answer_index-1]]
            print('仅复核原数组第%d条，其他答卷未导入。'%args.answer_index,file=sys.stderr)
        p=clarify_turn.patches(p,answers)
    if args.context is not None:
        require(args.context and (args.save or args.daily) and not args.remember and not args.reuse)
        data = encode(daily_review.context_only(extract(read(args.report,True),p,focus=args.context,labels=labels)))+b'\n'
        if args.daily:
            sys.stdout.buffer.write(data)
            return 0
        args.save.mkdir(mode=0o700)
        dest = args.save/'context.json'
        with dest.open('xb') as out:
            out.write(data)
        require(dest.read_bytes()==data)
        return 0
    old = read(args.reuse,True) if args.reuse else None
    if args.reuse:
        _, months, scope = policy(p)
        require(set(old)=={'format','scope','months','observed'} and old['format']==daily_review.HISTORY_FORMAT
                and old['scope']==scope and set(old['months'])<=set(months)
                and all(re.fullmatch('[0-9a-f]{64}',v) for v in old['months'].values()))
    # Recompute against the cumulative report. No rule decision is read from a saved ledger.
    texts={}
    doc=read(args.report,True)
    batch,memory,_,unplaced=extract(doc,p,labels=labels,daily_texts=texts)
    if old:
        require(set(old['observed'])<=set(memory['observed']))
    if lookup:
        packet=daily_review.locate(batch,texts,unplaced,args.trace,args.span)
        packet['notice']=daily_review.HISTORY_NOTICE
        print(encode(packet).decode())
        return 2 if any(packet.get(x) for x in ('missing','gaps','unplaced','clipped')) else 0
    view=review(batch,p,unplaced,labels=labels,texts=texts)
    queue=view['review_queue']
    forms=sum(bool(r.get('assessment')) for b in batch.values() for r in b['rows'])
    needs_review=bool(view['gaps'] or queue or any(r.get('proposal') for b in batch.values() for r in b['rows']))
    if args.daily:
        print(encode(view).decode())
        return 2 if needs_review else 0
    if args.remember:
        index=ledger(view,memory)
        before=old['months'] if old else {}
        view['changed_months']=[m for m,v in index['months'].items() if before.get(m)!=v]
    if args.save:
        files = {'review.json':encode(view)+b'\n','timeline.html':render(view)}
        if args.remember:
            files['memory.json'] = encode(dict(index,sha256=code(index)))+b'\n'
        args.save.mkdir(mode=0o700)
        for name,payload in files.items():
            path = args.save/name
            with path.open('xb') as f:
                f.write(payload)
            require(path.read_bytes()==payload)
    print(encode(dict(months=len(batch), messages=sum(len(v['rows']) for v in batch.values()),
                      context_windows=len(queue),validated_forms=forms,gaps=view['gaps'],
                      notice=daily_review.HISTORY_NOTICE)).decode())
    return 2 if needs_review else 0


if __name__=='__main__':
    os.umask(0o077)
    try:
        sys.exit(main())
    except clarify_turn.AnswerError as error:
        sys.exit(str(error))
    except primary_read.Problem as error:
        sys.exit(str(error))
    except Exception:
        sys.exit('未完成。请核对授权范围、清洗报告、月档和新输出目录，勿采用残件。')
