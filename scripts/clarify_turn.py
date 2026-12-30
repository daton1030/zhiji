"""A local question sheet and a fail-closed importer, with no inference service."""
import re
import turn_patterns as patterns

QUESTIONS = [
    ['speaker','谁实际说出目标句？核消息角色，不替转述中的人答应。',['本人','对方']],
    ['speech','逐字看语气。是在承担动作，还是在陈述、提问或保留条件？',
     ['直述','承接','代问','意愿','条件','否定','转述','疑问','进展','未知']],
    ['binding','能否唯一定位到同一会话的一个事项？如靠前一问，请同时引用。',['本句','上句','冲突','未知']],
    ['counter','复查相邻消息有无否认、改口、缺段、指代冲突或限制。',['未见','限代问','有反证','不全']],
    ['decision','把动作、结果和下一步分开，有歧义就保留未知。',['承诺候选','非承诺','待核']],
    ['steps','同一事项分步列脱敏动作，最多四步。未确认承担时留空。',[]]
]


def sheet(core):
    focus=next(x for x in core['window'] if x['token']==core['target'])
    values={name:None for name,_,_ in QUESTIONS}
    values.update(speaker=focus['who'],steps=[])
    questions=QUESTIONS
    if core.get('reply_only'):
        questions=QUESTIONS[:-1]+[['steps',core['limit']+'仅填“回复”等有依据的短标签。',[]]]
    elif core.get('step_count'):
        prompt=core['limit']+'按答句列出各项，可加“负责”“承担”或提问的双字动词。不能脱敏就选待核。'
        questions=QUESTIONS[:-1]+[['steps',prompt,[]]]
    return dict(questions=questions,form=dict(target=core['target'],proof=core['proof'],
                refs=[core['target']],**values))


def ensure(test):
    if not test:
        raise ValueError('invalid answer')


class AnswerError(ValueError):
    """Report a safe ordinal, never echo source text, answer fields or tokens."""
    def __init__(self,index,reason):
        self.reason=reason
        super().__init__('第%d条答卷未通过。%s 本批未写入。请更正或单独复核该条。'%(index,reason))


def ordinal(overrides,token):
    return list(t for t,v in overrides.items() if isinstance(v,dict) and 'answers' in v).index(token)+1


def patches(p,answers):
    """Candidate answers cannot edit scope, authorize saving memory or supply notes."""
    ensure(type(answers) is list and 1<=len(answers)<=50)
    overrides=dict(p.get('corrections',{}))
    for index,ans in enumerate(answers,1):
        if (type(ans) is not dict or set(ans)!={'target','proof','refs'}|{q[0] for q in QUESTIONS}
                or not isinstance(ans['target'],str) or ans['target'] in overrides):
            raise AnswerError(index,'核对字段、目标及是否重复。')
        overrides[ans['target']]={'proof':ans['proof'],'refs':ans['refs'],
                                  'answers':{k:ans[k] for k,_,_ in QUESTIONS}}
    return dict(p,corrections=overrides)


# Conservative equivalences for review labels only. Never create a task from these.
ALIASES = dict({k:v for k,v in patterns.ALIAS.items() if len(k)>1}, 领='取', 拿取='取', 拿='取', 代领='取', 代取='取',
               核查='检查', 查验='检查', 核实='检查', 核对='检查', 检验='检查',
               回复='答复', 回话='答复', 回信='答复', 回覆='答复', 回个话='答复',
               预订='订', 邮寄='寄', 发送='发', 捎带='带', 录制音频='录音',
               录制声音='录音', 座位='座', 接收作品='征稿', 收不收作品='征稿',
               收作品='征稿', 稿件征集='征稿', 征集作品='征稿')
ALTERNATES = re.compile('|'.join(sorted(ALIASES,key=len,reverse=True)))
INQUIRY = r'问问|问下|问一下|打听|咨询|代问|(?:我|帮你|替你|去)问'
REPLY_LIMIT = '只见答应就所问事项回话，未证明已经检查、检查通过或保证结果。'
POSITIVE = r'保证|确保|全程|整个|全场|全部|一定|成功|肯定|搞定|已办|办妥|已完成|通过|获批|批准|落实|入选|无误'
UNSURE = r'反问|转述|开玩笑|举例|比如|假设|如果|要是|[他她你]说|还没定|未定|也许|可能|看情况|不确定|不保证|再说|尽量|先别|不敢|别指望|没法|不方便|改主意|不去|不来|不负责|不答应|我不|没空|打算|不一定|有空|[“”「」]'
ADDRESS = r'请|帮|替|麻烦|能|谁|方便|可以|劳驾|[?？]'
MULTIPLE = r'还是|或者|然后|并且|还有|以及|顺带|再[帮发取寄送带交]|[、；;]|[?？].+'
# The target and its antecedent are separate evidence. Never pool vocabulary
# from neighbours or use a later message to supply a missing verb or object.
def canonical(text):
    return ALTERNATES.sub(lambda m:ALIASES[m[0]],text)


def response_to_check(request,reply):
    if len(request)>120 or len(reply)>120 or not re.search(r'请|帮|替|麻烦|能|方便|可以|劳驾',request):
        return False
    if re.search(UNSURE+'|'+MULTIPLE+'|已|过了|不用|不要|和|[，,]',request) or re.search(UNSURE,reply):
        return False
    ask=canonical(request)
    answer=canonical(reply.rstrip('。!！'))
    return (ask.count('检查')==1 and
            bool(re.fullmatch(r'(?:没问题|可以|好[的嘞]?|行啊?|交给我|我来)[，,]'
                              r'(?:我)?(?:[\u4e00-\u9fff0-9]{1,8}(?:前|后)|稍后|晚点|回头|马上)?'
                              r'(?:我)?(?:会|就|再)?(?:给你|向你|给你个)?答复(?:你)?',answer)))


def inquiry_scope(text,step):
    ensure(re.search(INQUIRY,text) and '我' in text and not re.search('不问|没问|没去问|不打听|不会|还没问|只是问|问过|问了',text))
    ensure(re.fullmatch(r'代问[\u4e00-\u9fff]{1,12}',step))
    topic=canonical(step[2:])
    # Do not borrow a topic from an aside or the outcome disclaimer.
    clauses=re.split(r'[，,。；;！!]',text)
    asks=[c for c in clauses if re.search(INQUIRY,c)]
    ensure(len(asks)==1 and '我' in asks[0])
    evidence=canonical(asks[0])
    if len(clauses)>1 and re.match(r'^(?:能不能|能否|可否|是否可以)',clauses[1]) and asks[0]==clauses[0]:
        evidence+='，'+canonical(clauses[1])
    # A modal question can mention an operation and its object in reverse.
    split=re.fullmatch(r'(换|改|调|退|补|订)(.{1,8})',topic)
    ensure(topic in ('事项','此事') or topic in evidence.split('，')[0] or
           (split and split[2] in evidence and re.search(r'(?:能不能|能否|可否|可以|能|是否可以)'+split[1],evidence)))


def task_phrase(text,step):
    """Require one sourced predicate and its own object, not a bag of shared characters."""
    src=canonical(text.strip().rstrip('吗嘛呢吧好？?。！! '))
    label=canonical(re.sub(r'^(?:代为|替人|帮忙|负责|承担)','',step))
    # Canonicalize the verb, never substitute any part of a noun or place.
    raw=text.strip().rstrip('吗嘛呢吧好？?。！! ')
    action=patterns.directed(text.strip().rstrip('。！! '))
    if not action:
        body=re.sub(r'^(?:今天|明天|明早|今晚|下午|早上)?我(?:明早|明天|今晚|今天|下午|早上)?(?:来负责|负责|会|来|帮你|替你)?','',raw)
        action=patterns.arguments(body)
    if action:
        verb,noun,dest=action
        value=re.sub(r'^(?:代为|替人|帮忙|负责|承担)','',step)
        match=re.fullmatch('('+patterns.ACT+')(.+)',value)
        if match and patterns.ALIAS.get(match[1],match[1])==verb:
            return (match[2]==noun or (dest and match[2] in (noun+'到'+dest,noun+'去'+dest))
                    or (match[2] in ('物件','物品','该物品') and verb in ('取','带','送','寄','搬','还','买')))
        if dest:
            return False
    src=re.sub(r'一下|一遍|起来|到那边|过去|过来|给你|给我|取下(?=.)|[ ]',
               lambda m:'取' if m[0]=='取下' else '',src)
    src=re.sub(r'^(?:你|我|谁|来|去|能不能|能否|可以|能|请|麻烦|帮忙|帮我|替我|替你|帮你|方便|会|负责|顺便|顺路|就|明早|明天|今天|今晚|早上|下午|[上下本]?周[一二三四五六日天])+','',src)
    src=re.sub(r'(?<=带)[来去]$','',src)
    src=re.sub(r'^(?:把|将)?(?:[^，。！？]{1,10}的(?=[^的]{2,8}(?:挂|取|寄|送|检查)$))?','',src)
    # A supplied place must be present verbatim. It may be omitted entirely.
    place=re.match(r'(.{1,8}?(?:台|处|点|站|室|柜|门口|大厅|中心|楼下|前厅))(?=取|带|送|交|寄|挂|搬|买|检查)',src)
    if place:
        src=src[place.end():]
        label=label.removeprefix(place[0])
    src=re.sub(r'^(?:这|那)?(?:一|两)?(?:份|件|张|本|个|盒|只|套)(?=..)','',src)
    if re.search('完成|又|额外|所有|顺便|顺带|再去',label):
        return False
    if len(label)<2 or re.search(MULTIPLE+'|和|[，,。]|不|别|没|取消|撤销',src):
        return False
    # Unknown words are accepted only as a complete, contiguous action phrase.
    if src==label:
        return True
    verb=r'(?:检查|整理|打印|提交|张贴|录制|安装|搬运|转交|取|提|挂|写|带|送|交|寄|还|订|贴|搬|买|发|补|换|修|签|做|录)'
    action=re.fullmatch('('+verb+r')(.{1,12})',src)
    reverse=re.fullmatch(r'(.{1,12})('+verb+')',src)
    pairs=[]
    if action:
        pairs.append((action[1],action[2]))
    if reverse:
        pairs.append((reverse[2],reverse[1]))
    for v,noun in pairs:
        noun=re.sub('^(?:这|那)?(?:一|两)?(?:份|件|张|本|个|盒|只|套)(?=..)','',noun)
        if label==v+noun:
            return True
        if len(noun)>=2 and label in (v+'物件',v+'物品',v+'该物品') and v in ('取','带','送','寄','搬','还','买'):
            return True
    return False


def grounded(ctx,s,prior,speech,steps):
    ensure(not any(re.search(POSITIVE,label) for label in steps))
    ensure(not re.search(UNSURE,s))
    if speech=='代问':
        ensure(not ctx.get('reply_only'))
        inquiry_scope(s,steps[0])
        return s
    if ctx.get('step_count'):
        return s
    if speech=='承接':
        ask=prior['excerpt']
        ensure(not re.search(UNSURE+'|'+MULTIPLE,ask))
        if ctx.get('reply_only'):
            ensure(prior['mid']==ctx['prompt_mid'] and response_to_check(ask,s))
            ensure(len(steps)==1 and canonical(steps[0]) in ('答复','检查后答复','检查并答复','答复检查情况','就检查事项答复'))
            return ask
        # A restatement must match both sides, even with a masked answer.
        reply=re.sub(r'^(?:行|好[的嘞]?|可以|成|没问题)[，,]','',s.rstrip('。！!'))
        own=re.fullmatch(r'我(?:来负责|来|负责|帮你|替你)(.+)',reply)
        if own and patterns.arguments(own[1]):
            verb,noun,place=patterns.arguments(own[1])
            request=patterns.directed(ask.rstrip('。！!'))
            if request:
                ensure(request[:2]==(verb,noun) and (not place or request[2]==place))
            else:
                ensure(not place and task_phrase(ask,verb+noun))
            ensure(len(steps)==1 and task_phrase(reply,steps[0]) and task_phrase(ask,steps[0]))
            return ask
        # Accept only a definite handoff, or explicit assent with movement.
        ensure(re.fullmatch(r'(?:(?:行|好[的嘞]?|可以|成|没问题)[，,])?'
                            r'(?:交给我吧?|我负责|我来吧?|我来处理|这事包在我身上|包在我身上|'
                            r'(?:我)?(?:散会|下班|忙完|吃完饭|开完会|会后|稍后|回头|明早|明天)?(?:后)?(?:我)?(?:就|会|再)?(?:过去|去取|去领|去拿))',s.rstrip('。！!')))
        if '过去' in s:
            ensure(re.match('(?:行|好[的嘞]?|可以|成|没问题)[，,]',s) and re.search('取|带|挂|搬|修|送|交|买',canonical(ask)))
        if re.search(r'去[取领拿]',s):
            ensure('取' in canonical(ask))
        source=ask
    else:
        ensure(re.search(r'^(?:今天|明天|明早|今晚|下午|早上)?我(?:来|负责|会|给你|帮你|去|把|将|明早|明天|今晚|今天|下午|早上)',s) and not ctx.get('reply_only'))
        source=s
    ensure(len(steps)==1 and task_phrase(source,steps[0]))
    return source


ACTION=r'检查|打印|提交|答复|录音|订|取|录|带|搬|寄|发|买|送|挂|写|签|交|还|问'
CANCEL=r'不用|不必|不要|取消|撤销|撤回|不再|别再|别|不'
RETRACT=(r'不用|不必|不要|别再|先别|别办|取消|撤销|撤回|作废|算了|暂缓|停下|改期|改到|推迟|'
         r'不再|不想|不打算|不准备|不做|不去|不来|不办|不.{1,10}了|别.{1,10}了|换人|作罢|放弃|'
         r'(?:不|别)(?:再)?(?:'+ACTION+r')')
CHANGE=r'没答应|改口|说笑|开玩笑|才怪|不一定|尽量|说着玩|改主意|主意变了|变卦|反悔|改变主意'


def contradicted(follow,source,steps):
    """An unresolved cancellation blocks a positive answer, not an unrelated task."""
    text=canonical(re.sub('扛(?=.)','搬',follow))
    context=canonical(re.sub('扛(?=.)','搬',source))
    verbs=set(re.findall(ACTION,context+''.join(canonical(s) for s in steps)))
    if '录音' in verbs:
        verbs.add('录')
    clauses=[c for c in re.split('[，,。！!；;]',text) if re.search(RETRACT,c)]
    if not clauses:
        return bool(re.search(CHANGE,text))
    for c in clauses:
        c=re.sub(r'^(?:那边|另外|这次|这回|今天|明天|我|你)?(?:先)?','',c)
        c=re.sub(r'(?:了啊|了|啦|吧)$','',c)
        m=re.fullmatch('(?:'+CANCEL+r')(?:再)?('+ACTION+r')([\u4e00-\u9fff]{2,10})',c)
        if m:
            verb,obj=m.groups()
        else:
            m=re.fullmatch(r'([\u4e00-\u9fff]{2,10}?)(?:先)?(?:'+CANCEL+r')(?:再)?('+ACTION+')',c)
            if not m:
                return True
            obj,verb=m.groups()
        if re.search('这个|那个|它|这件|那件|东西|了|一下|过去|回来|给你|给我|再|也|不|啦|物品|物件|事情|全场|其他|什么|任何|现场|全部',obj):
            return True
        # Different action or disjoint named object. Shortened/overlapping objects stay ambiguous.
        if verb in verbs and (verb=='录音' or any(v in context for v in obj)):
            return True
    return False


def legacy(ctx,notes,refs,good):
    """Route old positive notes through the same gates, including omitted counterevidence."""
    steps=[n[1] for n in notes if n[0]=='承诺']
    if not steps:
        # No new completion, progress or performed action can be asserted via free-form notes.
        for kind,label,_,_ in notes:
            if kind in ('已办','行动','进展'):
                focus=next(x['excerpt'] for x in ctx['window'] if x['token']==ctx['target'])
                ensure(not ctx.get('reply_only') and label in focus and
                       not re.search(UNSURE+'|未|没|不|取消|撤回|撤销|[？?]',focus))
                ensure(re.search(r'已经|已|办完|做好|完成|正在|了[。!！]?$',focus))
        return
    ensure(ctx['queued'] and len(steps)==len(notes))
    window=ctx['window']
    i=next(i for i,x in enumerate(window) if x['token']==ctx['target'])
    who=window[i]['who']
    inquiry=bool(re.search(INQUIRY,window[i]['excerpt']))
    relay=i and window[i-1]['who']!=who and re.search(ADDRESS,window[i-1]['excerpt'])
    if relay and not inquiry:
        ensure(window[i-1]['token'] in refs)
    answer=dict(speaker=who,speech='代问' if inquiry else '承接' if relay else '直述',
                binding='上句' if relay and not inquiry else '本句',counter='限代问' if inquiry else '未见',
                decision='承诺候选',steps=steps)
    validate(ctx,answer,refs,good,legacy_note=True)


def validate(ctx,answers,refs,good,legacy_note=False):
    ensure(set(answers)=={k for k,_,_ in QUESTIONS})
    for k,_,values in QUESTIONS:
        if values:
            ensure(answers[k] in values)
    window=ctx['window']
    idx=next(i for i,x in enumerate(window) if x['token']==ctx['target'])
    row=window[idx]
    ensure(row['who']==answers['speaker'])
    speech,binding,counter,decision,steps=[answers[k] for k,_,_ in QUESTIONS[1:]]
    ensure(type(steps) is list and len(steps)<=4 and len(set(steps))==len(steps))
    for s in steps:
        ensure(type(s) is str and re.fullmatch(r'[\u4e00-\u9fff]{2,16}',s))
    prior=window[idx-1] if idx else None
    if speech=='直述':
        ensure(binding=='本句')
    if binding=='上句':
        ensure(prior and prior['token'] in refs and prior['time']<row['time'])
    if speech=='承接':
        ensure(binding=='上句' and prior['who']!=row['who'])
    if decision=='承诺候选':
        ensure(good and ctx['complete'] and not any(x['clipped'] for x in window))
        ensure(steps and binding in ('本句','上句') and speech in ('直述','承接','代问'))
        # Include all nearby evidence in a positive recommendation, including a correction.
        if not legacy_note:
            ensure(set(refs)=={x['token'] for x in window})
        # A legacy note may cite only the evidence it relies on. We still check
        # the entire verified window, without claiming it cited other messages.
        s=row['excerpt']
        # A question is evidence of what was requested, not what was accepted.
        ensure(not patterns.role_prompt(s) and not patterns.standing(s))
        parts=patterns.role_parts(s)
        if parts or ctx.get('step_count'):
            ensure(speech=='承接' and binding=='上句' and prior and prior['mid']==ctx.get('prompt_mid'))
            verb=patterns.role_prompt(prior['excerpt'])
            ensure(verb and len(steps)==len(parts)==ctx['step_count'])
            prefixes=['','负责','承担']
            if len(verb)==2:
                prefixes.append(verb)
            labels={prefix+part:part for part in parts for prefix in prefixes}
            ensure({labels.get(step) for step in steps}==set(parts))
        ensure(not re.search(r'反问|开玩笑|谁说|才怪|我没|没答应|不一定|尽量|假如|如果|要是|可能|打算|考虑|再看|例句|例子|举例|[他她你]说|说过|说我|如何|怎样|吗|么$|可能|或许|别去|顾不上|没法|转述|别算我|别当真|[?？]|不去|不承诺|还没定',s))
        ensure(not re.fullmatch(r'(嗯|好|好的|行|可以|知道了|收到|好嘞|没问题)[。！!]*',s))
        if speech=='代问' or re.search(INQUIRY,s):
            ensure(speech=='代问' and counter=='限代问' and len(steps)==1
                   and re.fullmatch(r'代问[\u4e00-\u9fff]{1,12}',steps[0]))
            ensure(not re.search('成功|已办|已订|保证|必定|一定',steps[0]))
        else:
            ensure(counter=='未见' and not any(x.startswith('代问') for x in steps))
        if prior and prior['who']==row['who'] and re.search(r'他说|她说|转述|反问|举例|如果|假如|我没答应|不一定|尽量',prior['excerpt']):
            raise ValueError('scope')
        if speech=='承接':
            ensure(not patterns.standing(prior['excerpt']))
            ensure(not re.search('还是|或者|然后|再送|再发|别|不要|不用|转述|是说|让我想想|有空|如果|要是',prior['excerpt']))
            ensure(re.search('请|帮|替|麻烦|能|谁|方便|可以|劳驾|[?？]',prior['excerpt']))
        source=grounded(ctx,s,prior,speech,steps)
        if idx+1<len(window):
            ensure(not contradicted(window[idx+1]['excerpt'],source,steps))
    else:
        ensure(not steps)
        if decision=='非承诺':
            ensure(speech in ('意愿','条件','否定','转述','疑问','进展'))
    event='Q'+row['mid'][:12]
    notes=[['承诺',s,event,'事实'] for s in steps] or [['待核',decision,event,'事实']]
    return notes
