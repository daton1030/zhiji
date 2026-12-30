"""Only history() is a public summary. Rule hypotheses are private diagnostics."""
from collections import defaultdict, Counter
from datetime import datetime
import re
import semantic_turns as turns

STATE = {'承诺':'已接手，未见确定结果','未办':'有未完成的自述','待核':'前后有冲突或对象不唯一，暂停判断',
         '取消':'这一步已提出取消','搁置':'这一步暂缓','改期':'已提出改期，具体时间另核',
         '否认':'原先的承诺已被否认','已办':'承担者自述已完成'}
BOUND = {'联系边界':'明确拒绝联系','见面边界':'明确拒绝见面','关系边界':'已限定关系范围',
         '电话边界':'拒绝电话联系','消息边界':'拒绝消息联系','到访边界':'拒绝到访'}
MASK = re.compile(r'(?:物件|事项|主题)_[0-9a-f]{12}')


def _rule_cards(d,blocks,labels=None):
    # labels is an optional, transient dictionary from this exact parse. Never
    # use it to render an HTML report or as a key for joining two events.
    def name(text):
        return MASK.sub(lambda m:(labels or {}).get(m[0],m[0][:2]+'·'+m[0][-6:]),text)
    rows={x['mid']:x for b in d['months'].values() for x in b['rows']}
    cards=[]
    linked=set()
    conflicted={e['mid'] for t in d['tasks'] if t['state']=='待核' for e in t['history']}
    assigned={e['mid'] for t in d['tasks'] for e in t['history'] if e['kind']=='承诺'}
    def source(mid,meaning):
        r=rows[mid]
        return dict(mid=mid,time=r['time'],chat=r['chat'],who=r['who'],meaning=meaning,
                    locations=[dict(token=t,position=pos) for t,pos in r['sources']])
    def add(section,title,limit,evidence):
        if not evidence:
            return
        cards.append(dict(section=section,conclusion=title,limit=limit,evidence=evidence))
        linked.update(x['mid'] for x in evidence)

    boundaries=defaultdict(list)
    groups=defaultdict(list)
    for x in d['timeline']:
        k=x['kind']
        if k=='关系' and x['subject'] in BOUND and x.get('side')=='事实':
            boundaries[x['chat']].append(x)
            add('相处范围',x['who']+BOUND[x['subject']],
                '暂停对应接触，不能改用其他方式绕行，也不代发。',[source(x['mid'],'本人表述' if x['who']=='本人' else '对方表述')])
        elif k in ('观点','修正','认知','意愿','条件','行动'):
            groups[x['chat'],x['who'],x['subject']].append(x)
        elif k in ('抵达','进展','收件','未收件') and x.get('unlinked'):
            add('单独线索',x['who']+'提到'+k+'，尚未对应到具体约定',
                '不据此推定其他步骤完成。',[source(x['mid'],name(x['subject']))])
        elif k=='分工':
            add('分工',x['who']+'负责'+name(x['subject']),'分工未必是一次性承诺。',[source(x['mid'],'分工表述')])

    for t in d['tasks']:
        evidence=[]
        for x in t['history']:
            mid=x.get('context_mid')
            if mid and mid!=x['mid'] and mid not in {e['mid'] for e in evidence}:
                evidence.append(source(mid,'上文依据'))
            k=x.get('result',x['kind'])
            meaning={'承诺':'承担','已办':'自述完成','抵达':'到达，未证明交付','收件':'自述收到','未收件':'自述未收到',
                     '进展':'有进展，未证明交付'}.get(k,k)
            if x.get('inferred'):
                meaning+='（按紧邻上句推定对象）'
            if x.get('correction'):
                meaning+='（'+x['correction']+'）'
            if x.get('slot'):
                meaning+=' · '+x['slot']
            evidence.append(source(x['mid'],meaning))
        initial=t['history'][0]
        qualifier=rows[initial['mid']].get('qualifier_mid')
        if qualifier:
            evidence.append(source(qualifier,'后句限定'))
        limit=t.get('scope','')
        if limit:
            limit+='。'
        if t['restricted']:
            evidence.extend(source(b['mid'],BOUND[b['subject']]) for b in boundaries[t['chat']]
                            if (blocks[b['subject']] is None or t['subject'] in blocks[b['subject']])
                            and (b['subject'] not in turns.LOCAL or b['who']!=t['owner']))
            limit+='暂停相关接触，保留原事项，不建议绕行。'
        elif t['state']=='已办':
            limit+='仅据自述，不推断收件或验收，不改实际待办。'
        elif t['state']=='待核':
            limit+='对照两处记录，暂不销项或催促。'
        elif t['state']=='承诺' and any(e['meaning'].startswith(('到达','有进展')) for e in evidence):
            limit+='只核余下的交付，准备好或抵达还不足以证明交到对方手中。'
        else:
            limit+=t['next']
        title=t['owner']+' · '+name(t['subject'])+'，'+STATE[t['state']]
        last=t['history'][-1]
        correction=last.get('correction')
        pred=t['owner']+' · '+name(t['subject'])+'，'
        if t.get('version_issue'):
            title=pred+'曾自述发出，后有旧版更正'
            if any(x.get('correction')=='旧版未收新版' for x in t['history']):
                title+='，收件方称未收到新版'
            if correction=='请求补新版':
                title+='，对方请求补新版，未见新的承接'
            if t['state']=='搁置':
                title+='，目前暂缓发送'
            limit='正确版本是否交付仍待核。不据此自行补发或销账。'
        elif last['kind']=='请求' and t['state']=='承诺':
            title=pred+last['who']+'仍提及回电，未见履行结果'
            limit='仅保留请求，不当成新增约定或联系许可。'
        elif correction=='另有人接手':
            title=pred+'对方表示已另请人取，本次不用再跑'
            limit='不推断接手人已取到或已经交付。'
        elif correction=='等确认再取':
            title=pred+'对方要求等确认，先不去取'
            limit='只暂停本次取件，未见确认不出发。'
        elif correction in ('暂缓回电','免回本次电话'):
            title=pred+('对方要求暂缓本次电话' if correction=='暂缓回电' else '对方表示本次不用回电')
            limit='只停这次电话，其他事项另核，不换渠道绕行。'
        elif last['kind'] in ('未收件','收件'):
            title=pred+('自述已发出' if t['state']=='已办' and t['subject'].startswith(('发','寄')) else STATE[t['state']])
            title+='，'+last['who']+('称未收到' if last['kind']=='未收件' else '称已收到')
            limit=('收件对象由紧邻上句推定。' if last.get('inferred') else '')+'分开保留双方说法，不推定验收、补发或销账。'
        elif t['subject'].startswith(('取','拿')) and not t['restricted']:
            if last['kind']=='抵达' and t['state']=='承诺':
                title=pred+'自述已到场，尚不清楚是否取到'
                limit='到场不证明取件或交付。'
            elif t['state']=='已办':
                title=pred+'自述已取到，未证明交付'
        if t['restricted']:
            title+='，受联系限制'
            if '暂停相关接触' not in limit:
                limit+='暂停相关接触，不绕行。'
        add('逐件进展',title,limit,evidence)

    for (_,who,subject),items in groups.items():
        if subject in ('意向待核','意愿待核','条件未核实','看法线索','未指明事项','行动自述'):
            continue
        evidence=[]
        views=[]
        acts=[]
        for x in items:
            k=x['kind']
            against=x.get('side')=='反例'
            if k in ('观点','修正','认知'):
                meaning='持相反或保留意见' if against else '支持' if x.get('side')=='支持' else '陈述看法'
                if x.get('event')=='限定范围':
                    meaning=x.get('basis','仅限特定范围')
                if x.get('event')=='本人核数，工具撰文':
                    meaning='本人核数，撰文交给工具'
                views.append((meaning,x['time'],x.get('side')))
            elif k=='行动':
                meaning='自述未做' if against else '行动自述'
                acts.append((meaning,against))
            elif k=='条件':
                meaning='有前提'
            else:
                meaning=('明确不愿' if against else '表达意向')
                if x.get('event') in ('当时意向','条件下表述','重试计划'):
                    meaning=x['event']+' · '+meaning
            evidence.append(source(x['mid'],meaning))
        label=who+' · '+name(subject)+'，'
        if views:
            opposites={v[2] for v in views}>={'支持','反例'} and len({v[1] for v in views})>=2
            title=label+('前后说法不同，后一次' if opposites else '')+views[-1][0]
            if acts:
                title+='，另有'+acts[-1][0]
            add('观点与行动',title,'看法和实际做法分开核对，单次行动不能证明长期改观。',evidence)
            if labels is not None:
                cards[-1]['topic']=subject
        else:
            facts=[e for e in evidence if e['meaning']!='有前提']
            ordered=all(a['time']<b['time'] for a,b in zip(facts,facts[1:]))
            title=label+(('，随后' if ordered else '、').join(e['meaning'] for e in facts) or '前提是否满足未知')
            if any(e['meaning']=='有前提' for e in evidence):
                title+='（有条件）'
            add('意愿与行动',title,'意向不等于承诺，发生过也不能推断目前愿意或允许联系。',evidence)

    todo=[]
    for q in d['review_queue']:
        mid=q['mid']
        a=q.get('assessment')
        subjects={x[1] for x in rows[mid]['actions']}
        if turns.LIMIT_ONCE in subjects or turns.LIMIT_DOUBT in subjects:
            add('相处范围',q['who']+('提到一次性例外' if turns.LIMIT_ONCE in subjects else '的联系要求有条件或语气不明'),
                q['reason']+'不据此解除限制。',[source(mid,'限制原句')])
        if q.get('reply_only'):
            add('逐件进展',q['who']+'答应回话，核查结果未知','仅限答复，不代表已经核实或承诺结果。',
                [source(q['prompt_mid'],'请求'),source(mid,'答复')])
        if a:
            cited=rows[mid]['proposal']['refs']
            choice={'承诺候选':'有接手依据，仅限'+'、'.join(a['steps']),
                    '非承诺':'只见'+a['speech']+'，未确认承诺','待核':'证据不足，暂不据此行动'}[a['decision']]
            if mid in assigned:
                choice+='，与上列同一出处合看，不另计事项'
            if q.get('step_count') and a['decision']=='承诺候选':
                choice+='，没有承接全程的依据'
            add('助手判断',a['speaker']+' · '+choice,
                '仅据所列语境，未改变原记录、任务或联系权限。'+('只答应代问。' if a['speech']=='代问' else ''),
                [source(m,a['speech'] if m==mid else '上下文') for m in cited])
        elif (mid not in linked or q.get('step_count') or turns.LIMIT_DOUBT in subjects
              or mid in conflicted or turns.UNDECIDED in subjects):
            todo.append(dict(mid=mid,who=q['who'],chat=q['chat'],time=q['time'],reason=q['reason']))
    # A collision can lack a queue entry, but both source rows are still
    # available for the host to reread separately. No new correction authority.
    indexed={x['mid'] for x in d['review_queue']}
    for mid in sorted(conflicted-indexed,key=lambda m:(rows[m]['time'],m)):
        r=rows[mid]
        todo.append(dict(mid=mid,who=r['who'],chat=r['chat'],time=r['time'],
                         reason='对照该事项前后原句，区分同名动作和结果冲突。',read_only=True))
    return cards,todo


# These are retrieval cues, never annotations or task transitions. The same
# record can contain several independent claims, including a quotation.
CUES = (
    ('适用条件',re.compile(turns.SCOPE+r'|仅限|只限|才适用|只在|只对|只说的是|指的是|限于|原时间|照旧|照常')),
    ('责任范围',re.compile(r'排版|校对|只负责|只接|只管|归我|由我|换人|改由|接手|分工|不用你|不用去|是你还是|还是|二选一')),
    ('更正或限制',re.compile(r'旧稿|旧版|新版|传的是旧|发的是旧|暂缓|先别|先不|还没|暂不|尚未|不再|不用|不要|没收到|不对|有误|搞错|错了|发错|版本|另一个|改了|改成|取消|拒绝|仅此|这一次')),
    ('行动与结果',re.compile(r'已经|完成|问过|问了|拿到|取到|到了|收到|办完|排好|好了|好啦|完了|按原|按往常|按平时|没.{1,3}完|重发|重寄|发出|已发|未发|处理过|没做|未做|照办|[过好完]了')),
    ('观点或意向',re.compile(r'认为|支持|赞成|反对|主张|觉得|打算|意愿|愿意|本来想|想过|以前想|希望|改口'))
)


def accessible(r,texts):
    return (not r['flags'] and r['who'] in ('本人','对方') and
            r['sources'][0][0] in texts)


def locator(r,texts):
    ok=accessible(r,texts)
    entry=dict(mid=r['mid'],chat=r['chat'],who=r['who'],time=r['time'],readable=ok,
               locations=[dict(token=t,position=pos) for t,pos in r['sources']])
    if not ok:
        entry['missing']=r['flags'] or ['无可用原文']
    else:
        text=texts[r['sources'][0][0]]
        entry['signals']=[name for name,rx in CUES if rx.search(text)]
    return entry


def locate(months,texts,unplaced,anchor=None,span=None):
    """Read one allowed source. Related results are pointers, never excerpts or answer forms."""
    rows=[r for b in months.values() for r in b['rows']]
    freqs=Counter(r['mid'] for r in rows)
    gaps={m:dict(status=b['coverage']['status'],parse_errors=len(b['coverage']['errors'])) for m,b in months.items()
          if b['coverage']['status']!='已对账' or b['coverage']['errors']}
    result=dict(read_only=True,gaps=gaps,unplaced=len(unplaced))
    if anchor is None:
        result['positions']=[locator(r,texts) for r in rows]
        return result
    if freqs[anchor]!=1:
        return dict(result,missing='该定位在本次范围不可用或不唯一，不能确认这一步。')
    r=next(r for r in rows if r['mid']==anchor)
    result['anchor']=locator(r,texts)
    if not accessible(r,texts):
        return dict(result,missing='该条身份、状态或原文不可用，不能用它确认范围、履行或许可。')
    s=texts[r['sources'][0][0]]
    result.update(excerpt=s[:120],clipped=len(s)>120)
    if span is not None:
        a,b=span
        if not 0<=a<b<=min(len(s),120) or not re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9]{2,16}',s[a:b]):
            raise ValueError('span')
        result['related']=[locator(t,texts) for t in rows if (
            t['mid']!=anchor and t['chat']==r['chat'] and t['who']==r['who']
            and freqs[t['mid']]==1 and accessible(t,texts) and s[a:b] in texts[t['sources'][0][0]])]
        result['limit']='仅同一会话、同一发言人出现相同字词的定位。先核是否同一事项，省略和同义表达可能漏掉。'
    return result


def scope_examples(cards,readable):
    """Match an explicit timing rule with an exact same-actor practice, never with another opinion."""
    rules={}
    for r,pos,s in readable:
        claim=re.fullmatch(turns.FIRST+r'(?:只|仅)(?:在)?('+turns.SCOPE+
                           r')(?:才)?(?:支持|赞成|赞同)(提前|推迟|延后)([\u4e00-\u9fff]{2,8})',s)
        if claim and not re.search('你|他|她|不|没|但是|如果|或|也许|例子|吗|吧|应该|的话|说',claim[5]):
            rules[r['chat'],r['who'],claim[5]]=(pos,claim[3],claim[4])
            continue
        fact=re.fullmatch(r'(?:我(?:这次|上次)?(?:在)?('+turns.SCOPE+r')|(?:这次|上次)?('+turns.SCOPE+
                          r')我)(?:还是|仍然|仍|却|也)?(?:按|照)(?:原定时间|原来的时间|原时间|原计划|原来时间)([\u4e00-\u9fff]{2,8})了?',s)
        if not fact:
            continue
        action=fact[3].rstrip('了')
        latest=rules.get((r['chat'],r['who'],action))
        if latest and latest[0]['time']<r['time']:
            prior,condition,change=latest
            actual=fact[1] or fact[2]
            if condition==actual:
                comparison='本次做法与这条主张有出入'
            elif {condition,actual}=={'工作日','节假日'} or {condition,actual}=={'上午','下午'}:
                comparison='这次描述的时段不同，不能据此认定改口'
            else:
                comparison='两个范围是否重叠还需核对'
            cards.append(dict(section='主张与个案',
                conclusion=r['who']+'只支持'+condition+change+action+'，'+actual+'自述按原时间'+action+'。'+comparison,
                limit='仅对照这两句话。一次做法不证明观点改变，不推断其他日子也适用。',
                evidence=[dict(prior,meaning='主张的适用条件'),dict(pos,meaning='一次做法的自述')]))


STEPS=r'排版|校对|核数|审核|整理|复核|剪辑|翻译|配音|录音|装订'


def _rule_supplement(cards,months,texts,unplaced,labels):
    """Transient only. Point the host to scope and execution outside the review queue."""
    views={}
    for card in cards:
        topic=card.pop('topic',None)
        if topic:
            head=card['evidence'][0]
            views[head['chat'],head['who'],topic]=card
    markers=[]
    readable=[]
    uncertain={m for m,b in months.items() if b['coverage']['status']!='已对账' or b['coverage']['errors']}
    unavailable=defaultdict(list)
    choices={}
    for month,b in months.items():
        for r in b['rows']:
            choice=choices.pop(r['chat'],None)
            if not accessible(r,texts):
                if set(r['flags'])-{'system'}:
                    unavailable[r['chat']].append(r['time'])
                continue
            pos=locator(r,texts)
            if pos['signals']:
                markers.append(pos)
            if r['annotated']:
                continue
            s=texts[r['sources'][0][0]].strip().rstrip('。！!')
            if len(s)>80 or re.search(turns.REPORT,s):
                continue
            # Stand-alone, unambiguous limits only. No assertion of earlier
            # universal support, and no inference that an action took place.
            readable.append((r,pos,s))
            pair=re.fullmatch(r'(?:那|这次)?你(?:来|负责|选|是做|做)?([\u4e00-\u9fff]{2,8})还是(?:来|负责|做)?([\u4e00-\u9fff]{2,8})[？?]',s)
            if pair and pair[1]!=pair[2] and not re.search('不|没|如果|说|举例|假如|别人|他|她|你觉得',s):
                choices[r['chat']]=(pos,pair[1],pair[2])
            elif (choice and choice[0]['who']!=r['who'] and s in ('好','成','可以','没问题','行','好的','行啊')
                  and not unplaced and month not in uncertain and choice[0]['time'][:10]==r['time'][:10]
                  and 0<(datetime.fromisoformat(r['time'])-datetime.fromisoformat(choice[0]['time'])).total_seconds()<=600):
                prompt,a,b=choice
                cards.append(dict(section='两项未分清',conclusion=r['who']+'的短答没有指明是「'+a+'」还是「'+b+'」',
                                  limit='先查同一事项后续。仍影响决定时只确认所指选项，不自行选定。',
                                  evidence=[dict(prompt,meaning='前句选项'),dict(pos,meaning='未指明选项')]))
            narrow=turns.narrowing(s,r['chat'],labels)
            k=re.fullmatch(r'(?:我(?:现在)?|现在我)?(?:只|仅)(?:是)?(?:指|说的是|限于|限|在)('+turns.SCOPE+r')(?:才)?(?:适用|有效|这样|这么做)?',s)
            step=re.fullmatch(r'(?:这次|这份|本次)?我(?:这次)?(?:只|仅)(?:(?:接手|负责|管)([\u4e00-\u9fff]{2,8})|接('+STEPS+r'))',s)
            role=re.fullmatch(r'(?:这次|本次)?('+STEPS+r')(?:归我|我负责|由我负责|交给我了)',s)
            work=re.fullmatch(r'(?:我(?:负责的|这边)?)('+STEPS+r')(?:已经|已|还|尚)?(没做完|没完成|没弄好|没做好|没完|未完成|没好|完成了|做完了|弄好了|做好了|好了|完了)',s)
            split=re.fullmatch(r'我(?:这边)?(?:已经|已|还|尚)?(没|未)?([排校核剪整翻装])(好|完)([版对数辑理译订])了?',s)
            piece=split[2]+split[4] if split else None
            if piece not in ('排版','校对','核数','剪辑','整理','翻译','装订') or (not split[1] and not s.endswith('了')):
                piece=None
            stop=re.fullmatch(r'(?:请你?|你)?(?:这份|这个|稿子|文件)?(?:暂时|先)(?:别|不要|不用|不)(?:发|发送|发出|发出去|寄出|提交)(?:了)?',s)
            if narrow and any(a[0]=='修正' and a[2]=='限定范围' for a in r['actions'] if len(a)>2):
                continue
            if narrow and not re.search(r'不|没|他|她|别人|如果|据说|也许|可能|或|但是|吗|吧|否|例子',s):
                message='仅在'+narrow[1]+'范围内表达支持'
                limit='核原句所指主题和后续实践。未证明此前支持所有情形。'
                subject=labels.get(narrow[0],narrow[0])
                card=views.get((r['chat'],r['who'],narrow[0]))
                if card and max(e['time'] for e in card['evidence'])<r['time']:
                    card.update(conclusion=r['who']+' · '+subject+'，后一次'+message,limit=limit)
                    card['evidence'].append(dict(pos,meaning=message))
                    continue
                message=' · '+subject+'，'+message
            elif k:
                message='将适用范围限定为'+k[1]
                limit='先回查所指的具体主张，再比较行动。不能当成全面改口。'
            elif work or piece:
                incomplete=bool(split[1]) if piece else work[2].startswith(('没','未'))
                message='自述'+(piece or work[1])+('未完成' if incomplete else '已完成')
                limit='仅这一环节。核对象和版本，不推断整件交付或对方收到。'
            elif stop:
                message='提到暂缓发送或提交'
                limit='先停相关步骤，核对象和执行人，不扩大为全面禁联。'
            elif role and not any(a[0] in ('承诺','分工') for a in r['actions']):
                message='自述负责'+role[1]
                limit='只说明分工，不证明已办、交付或有发送权限。'
            elif step and not re.search(r'不|没|想|能|也许|但|或者|如果|而已|吗|吧|说|谁|你|他们|人在|以外|之外|除外|之外的|以后的',step[1] or step[2]):
                message='自述只负责'+(step[1] or step[2])
                limit='仅此分工，不推断其他环节、交付结果或发送权限。'
            else:
                continue
            cards.append(dict(section='分步自述' if work or piece or stop or role else '适用范围',conclusion=r['who']+message,limit=limit,
                         evidence=[dict(pos,meaning=message)]))
    scope_examples(cards,readable)
    for c in cards:
        evidence=c['evidence']
        scope={e['chat'] for e in evidence}
        start=min(e['time'] for e in evidence)
        missing=[]
        if unplaced or any(m>=start[:7] for m in uncertain):
            missing.append('所选期间有缺段、覆盖不明或解析失败')
        if any(times and times[-1]>=start for chat in scope for times in [unavailable[chat]]):
            missing.append('同会话此后有不可读记录，关联未知')
        if missing:
            c['gap']='；'.join(missing)+'。这项只核到列出的依据，后续变化不能排除。'
    return markers


# Public views are built from a whitelist of source fields. Never serialize
# the rule graph (including intermediate states and its language templates).
HISTORY_NOTICE = ('历史线索，未经上下文核实，不得据此行动。对象是检索词，发言人未必是承办人。'
                  '对方请求、本人承担和助手授权须分别核对。联系限制、履行与反证须按原话复核。')
HISTORY_FORMAT = 'zhiji.history.1'


def questions(kinds, topics, flags, hint, cues):
    checks=[]
    if flags:
        return ['此位置的正文、身份或有效性未核，可能影响前后表述。']
    if hint.get('step_count'):
        checks.append('逐项核对分工，不能从部分环节推及全程。')
    if hint.get('reply_only'):
        checks.append('区分回话、代问与实际办理，核查结果未知。')
    if kinds & {'承诺','请求','短答','分工','改期','取消','搁置','否认','核对'} or '责任范围' in cues:
        checks.append('核谁请求、谁接手哪一步，是否换人、改期或取消。')
    if kinds & {'已办','进展','未办','步骤','抵达','收件','未收件','否定结果','结果存疑'} or '行动与结果' in cues:
        checks.append('核动作、成败、版本与接收人，分开发出、收件和验收。')
    if kinds & {'关系','意愿'} or any(any(k in t for k in ('联系','电话','到访','消息','见面','渠道','例外')) for t in topics):
        checks.append('核拒绝、方向、期限与一次性例外，其他渠道另核。')
    if kinds & {'认知','观点','修正','意愿','行动','成长','条件'} or '观点或意向' in cues:
        checks.append('核当时条件、后来的说法、行动和反例。')
    if kinds & {'另有人接手','等确认再取'}:
        checks.append('核涉及的物件、交接人和取件条件。')
    if '更正或限制' in cues:
        checks.append('核改口影响哪件事、哪一版、哪次接触。')
    return checks or ['核此句涉及的对象、前提及对前后文的影响。']


def history(months,period,offset,unplaced,labels=None,texts=None):
    """The only projection for daily hints, exports, the timeline and assistant pointers."""
    result={}
    queue=[]
    previous={}
    for month,b in months.items():
        c=b['coverage']
        coverage={k:c[k] for k in ('status','gap','resume','count','text','media','conflicts','flags',
                                    'errors','start','end','last','duplicates')}
        rows=[]
        for r in b['rows']:
            line={k:r[k] for k in ('mid','time','chat','who','sources','flags')}
            hint=r.get('review_hint',{})
            topics=[]
            kinds=set()
            facets=[]
            for kind,subject,*extra in r['actions']+list(r.get('checks',[])):
                kinds.add(kind)
                if subject and subject not in topics:
                    topics.append(subject)
                if extra and extra[-1] in ('支持','反例'):
                    facets.append('可能的'+extra[-1])
            cues=locator(r,texts)['signals'] if texts is not None and accessible(r,texts) else []
            if labels:
                topics=[MASK.sub(lambda m:labels.get(m[0],m[0]),t) for t in topics]
            if not r['flags'] and not topics:
                topics=['对象待查']
            if '分工' in kinds:
                facets.append('分工线索，不计作单次待办')
            if r.get('proposal') or r.get('assessment') or r.get('annotated'):
                facets.append('校订待核')
            if r.get('slot'):
                line['mentioned_time']=r['slot']
            if r.get('bundle'):
                line['bundle']=r['bundle']
            line.update(topics=topics,signals=list(dict.fromkeys(cues+facets)),
                        verify=questions(kinds,topics,r['flags'],hint,cues))
            prior=previous.get(r['chat'])
            if prior and prior['time']<r['time'] and not prior['flags'] and not r['flags']:
                line['previous_mid']=prior['mid']
                if topics==['对象待查'] and prior['topics']!=['对象待查']:
                    line['verify'].append('核是否涉及前句的检索对象，有无更正或限制。')
            previous[r['chat']]=line
            if hint:
                line['window']=hint['window']
                queue.append({k:line[k] for k in ('mid','time','chat','who','sources','topics','window','verify')})
            rows.append(line)
        result[month]=dict(coverage=coverage,rows=rows)
    gaps=bool(unplaced or any(c['status']!='已对账' or c['flags'] or c['errors'] or not c['text']
                             for c in (b['coverage'] for b in result.values())))
    return dict(format=HISTORY_FORMAT,notice=HISTORY_NOTICE,period=period,offset=offset,
                months=result,unplaced=unplaced,gaps=gaps,review_queue=queue)


def context_only(packet):
    # Keep the original proof, which is checked again against the source window.
    out=dict(packet,notice=HISTORY_NOTICE)
    out['window_coverage']=out.pop('complete')
    if out.get('reply_only') or out.get('step_count'):
        out['limit']=('核是否只涉及回话，核查结果未知。' if out.get('reply_only')
                      else '核具体分工与未涉及的环节，不推及全程。')
        if 'questions' in out:
            out['questions']=out['questions'][:-1]+[['steps',out['limit']+'只填有依据的脱敏动作。',[]]]
    return out
