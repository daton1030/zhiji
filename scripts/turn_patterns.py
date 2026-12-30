"""Bounded argument patterns. Unknown objects get scoped handles, never verbatim labels."""
import re
from clean_wechat import digest, encode

NP = r'[\u4e00-\u9fff]{1,10}'
COUNT = r'(?:这|那)?(?:[一二两三四五六七八九十]+|[1-9]\d?)?(?:个|份|本|件|辆|箱|台|套|张|袋|只|把|包|瓶|卷|盒|组|双)'
VERB = r'(?:领取|提取|归还|退还|张贴|打印|寄送|提交|整理|核对|取|提|贴|还|寄|送|带|捎|搬|买|交|退|换|补|修|签|发|写|记|做)'
PRODUCT = r'(?:会议|工作|培训|活动|讨论|项目|本次)?(?:纪要|记录|总结|草稿|清单|报告|方案|文稿|简报)'
ALIAS = {'悬挂':'挂','印制':'印','扛':'搬','搬运':'搬','运送':'送','递送':'送','邮寄':'寄','发送':'发','领取':'取','提取':'取','提':'取','归还':'还','张贴':'贴','捎':'带','寄送':'寄'}
VAGUE = r'如何|怎么|行吗|要不|好么|么$|可好|怎样|好不好|例子|例句|玩笑|打比方|是个|这句|那句|才行|可否|应当|算了|做梦|真是|假装|玩玩|给谁|以为|想象|东西|这个|那个|什么|啥|事情|其他|别的|那事|这事|它|那个|问题|情况|某|一下|一点|一些|这些|那些|别处|有人|人家|你|我|他|她|谁|自己|不|还得|未|没|也许|别|想|会不会|可以|应该|或者|然后|如果|假如|先|再|和|还有|跟|以及|的话|以后|可能|能否|要是|说|问|比如|例如|例句|开玩笑|吗|呢|吧|过了|已经|完成|了$'
LEAD = r'(?:这次|本次|今天|明天|下次|以后|到时候)?'
WRITER = r'(?:AI|模型|机器|程序|工具|系统|软件|助手)'
CANDIDATE = r'算我一个|都归我|交由我|由我负责|包在?我身上|我(?:来|负责|记|写|核|还|捎|取|去|处理|主笔|跟进)|谁.{0,3}(?:记|写|做|核|跟进)|(?:还|捎|带|寄|送|交|发)给你|我.{0,6}(?:还|取|捎|代办|跑一趟)|代问|这件事|由我|交给我|分工|核数|查数|核对|谁负责|能把|这事|帮忙|我.{0,3}管|以我为准'


def safe_object(noun):
    return bool(re.fullmatch(NP,noun) and not re.search(VAGUE,noun)
                and not re.search(r'^(?:过|来|去|到|下|起|上|掉|完|给|着|好|的|一下|一趟|一下子)$',noun))


# Check lexical boundaries before interpreting a leading syllable as a
# physical action. E.g. cancelling a reservation is not picking one up.
COMPOUND = re.compile(r'取(?:消|决|代|得|舍|缔|悦|暖|笑|名|向|经)|挂(?:号|失|念|断|靠|职|起|机|账|科)|'
                      r'印(?:象|证)|发(?:言|现|生|展|挥|动|觉|起|财|烧)|带动|送别|交(?:换|往|涉|谈)|'
                      r'还(?:是|有|能|没|要)|修(?:改|订|正)|贴(?:近|合)|签(?:到|收|字|名|署)')


def single_item_request(text):
    """Require an explicit addressee, one action and one bounded object."""
    match=re.fullmatch(r'你(?:能不能|能否|能|可以|方便|可不可以)(?:帮我|替我|给我)(?:去|来)?'
                       r'('+VERB+r')('+NP+r'?)(?:吗|嘛|好吗|行吗)?[？?]?',text)
    if not match:
        return
    verb,noun=match.groups()
    if (len(noun)<2 or not safe_object(noun) or COMPOUND.match(verb+noun) or
            re.search(VERB+r'|或|与|及|并|到|让|顺便|一趟|再|一起|转告|之后|要|才|会|应|好|得|行|的|能|回去|回来|给',noun)):
        return
    return verb,noun


# Parse arguments before masking. A destination is not the item or recipient.
DEST = r'[\u4e00-\u9fff]{0,5}(?:台|室|厅|站|处|柜|门口|中心|库房|仓库|楼下|前厅|办公室|教室|场馆)'
MOVE = r'(?:悬挂|挂|搬运|递送|运送|邮寄|搬|扛|寄|送|带|捎|交|还)'
ACT = '(?:'+MOVE+'|整理|打印|印制|印|张贴|领取|提交|归还|核对|发送|取|贴|修|买|签|发|写|补|换|订)'
RISK = r'别人|对方|请|叫|让|给|或|以及|跟|和|也|再|然后|并|到|去|来|往|在|只|帮|才|之前|之后|顺便|转告|愿意|试|了|的话|会|就|能|得|想|打算|安排|承担|可能|是|先|的|一趟|啊|过$|[吧呢嘛吗]$|负责|每|长期|有空|看情况|开玩笑|才怪|有事|明天|今天|昨天|暂时|完$|成功|失败|错人|联系|上门|消息|电话|短信|邮件|着$|已经|了$|一直|以前|原本|平时|通常|今后|固定|例如|举个|说笑|一定|试试|仅仅|顺带|包括|举例|[也或]许'


def concrete(noun):
    # A compound inside an object slot can contain what looks like a
    # second verb. Keep its original spelling for identity and evidence.
    if re.fullmatch(r'(?:[\u4e00-\u9fff]{0,4})签(?:到|收|字|名)(?:簿|册|单|表|本|记录|清单)',noun):
        return safe_object(noun) and not re.search(RISK+'|'+ACT,noun.split('签')[0])
    return bool(2<=len(noun)<=10 and safe_object(noun) and
                not re.search(RISK+'|'+ACT+r'(?=.)',noun) and not re.search(r'^(?:.+)(?:再|并|和|或|顺带)'+ACT+'$',noun) and not re.fullmatch(r'一次|一遍|一回|一切|全部|所有|大家|一箱|那边|这里|那里',noun))


def arguments(body):
    if COMPOUND.match(body):
        return
    m=re.fullmatch(r'(?:把|将)('+NP+'?)('+MOVE+')(?:去|到|至|往)('+DEST+')',body)
    if m:
        noun,v,loc=m.groups()
        # 把 + object + placement predicate + destination delimits the
        # object, including compounds starting with the same character.
        bounded=(noun.startswith(v) and safe_object(noun) and len(noun)>1 and
                 not re.search(RISK+'|'+ACT+'|或|且|再|一边',noun[len(v):]))
        if (concrete(noun) or bounded) and safe_object(loc) and not re.search(RISK,loc):
            return ALIAS.get(v,v),noun,loc
        return
    m=re.fullmatch(r'(?:把|将)('+NP+r'?)给你('+MOVE+r')(?:过去|过来|去|来)?',body)
    if m and concrete(m[1]):
        return ALIAS.get(m[2],m[2]),m[1],'给你'
    m=re.fullmatch(r'(?:把|将)('+NP+'?)('+ACT+r')(?:给你|过去|过来)?',body)
    if m:
        noun,v=m.groups()
    else:
        m=re.fullmatch('('+ACT+r')(?:一下)?('+NP+r'?)(?:给你|过去|过来|一下)?',body)
        if not m:
            return
        v,noun=m.groups()
    if concrete(noun):
        return ALIAS.get(v,v),noun,''


def responsibility(s,when):
    # Strip only a time or single-event prefix scoped to the speaker
    # or to an explicitly fronted object. Past and speculative forms stay out.
    lead='(?:'+when+r')?'
    s=re.sub(r'^(?:本次|这次|这回)(?=我(?:来|负责|答应|一定会))','',s)
    s=re.sub('^'+when+'的(?='+NP+'(?:由)?我(?:负责|来))','',s)
    m=re.fullmatch('(?:'+when+'我|我'+when+r')去(.+)',s)
    if m:
        trip=arguments(m[1])
        if trip and trip[0] in ('取','搬','买','送','寄','交','带','还','贴','挂','打印','印','修','换'):
            return trip
        return
    # Bare 会 can mean ability. Limit this additional form to a named deliverable.
    if re.fullmatch(r'我会发[\u4e00-\u9fff]{1,6}(?:图|表|清单|报告|草稿|简报|样册|文档|文件)',s):
        return arguments(s[2:])
    m=re.fullmatch(lead+r'我'+lead+r'(?:来负责|来|负责|答应|一定会|代你|帮你|替你|给你)'+lead+r'(.+)',s)
    if m:
        return arguments(m[1])
    m=re.fullmatch(r'(?:'+when+'我|我'+when+r')(?:会)?((?:把|将).+)',s)
    if m:
        parsed=arguments(m[1])
        if parsed and parsed[2]:
            return parsed
    m=re.fullmatch('('+NP+r'?)(?:由)?我(?:负责|来负责|来)('+ACT+')',s)
    if m and concrete(m[1]) and not re.search(r'^过去|先前|曾经|从前|当时|之前|前天|上周|上次',m[1]):
        return ALIAS.get(m[2],m[2]),m[1],''


def directed(s,when=None):
    if when:
        s=re.sub('^'+when+r'(?=你|谁|能|请你|麻烦你|劳驾你)','',s)
    # A second-person request with a location and an explicit question
    # ending. Do not treat first-person plans or generic questions as requests.
    loc=re.fullmatch(r'你(?:去|到)('+DEST+r')(.+?)(?:行吗|好吗|可以吗|好不好|行不行)[？?]?',s)
    if loc and safe_object(loc[1]) and not re.search(RISK,loc[1]):
        task=arguments(loc[2])
        if task and not task[2]:
            return task[0],task[1],loc[1]
        return
    m=re.fullmatch(r'(?:今天|这次|本次|明天)?谁(?:来|负责|去)?(.+?)[？?]?',s)
    if m and not re.search('还是|说|让|能|愿意|有空|想|谁能',s):
        return arguments(m[1])
    m=re.fullmatch(r'(?:麻烦你|劳驾你|请你|能请你|你能不能|你能否|你能|你方便|你可以|能不能|能否|能)'
                   r'(?:帮我|替我|给我)?(?:去)?(.+?)(?:行吗|好吗|吗|嘛)?[？?]?',s)
    if m and re.search('你|帮我|替我|给我',s):
        return arguments(m[1])


def recognize(text, chat, known, when, place, labels=None):
    """Only whole utterances. An explicit role and a single referent are required."""
    s=text.strip().rstrip('。！!')
    if re.search(r'(?:请你|麻烦你|替我|帮我|代我|给我)(?:去|来)?(?:'+COMPOUND.pattern+')',s):
        return
    if not s or len(s)>100 or re.search(r'[。；;！!\n“”"‘’「」]|例子|举例|比如|例如|转述|开玩笑|听说|例句|假设|如果|尽量|可能|看来|考虑|打算|反问|说过|要是|试试|才怪|难道|要不要|或者|、|不一定',s):
        return
    def obj(noun,verb):
        if not safe_object(noun):
            return
        if re.fullmatch(known,noun) or re.fullmatch(PRODUCT,noun):
            return ALIAS.get(verb,verb)+noun
        if re.search(r'接着|并且|或者|随后|再|一起|要|吗|就|去|出来|过来|过去|给|先|干嘛|还是|随便|才|是|会|或|并|另外|顺便|一下',noun):
            return
        # Avoid saving arbitrary strings or treating equal verbs as equal objects.
        key=('事项_' if verb=='代问' else '物件_')+digest(encode([chat,noun]))[:12]
        if labels is not None:
            labels[key]=noun
        return ALIAS.get(verb,verb)+key

    def one(noun,verb,kind='承诺'):
        label=obj(noun,verb)
        if label:
            return [[kind,label]]

    # Name the same object once for two explicit steps. Each step has
    # its own outcome. A deadline for the second cannot be inherited by the first.
    chain=re.fullmatch(r'我(?:来|负责)?先(整理|核对|打印|写)('+NP+r'?)'
                       r'[，,](?:然后|之后|接着)?(?:我)?再(发|交|寄|提交|送|递送)(?:给你|给大家|到群里)',s)
    if chain and (concrete(chain[2]) or re.fullmatch(PRODUCT,chain[2])):
        steps=[obj(chain[2],v) for v in (chain[1],chain[3])]
        if all(steps):
            return [['承诺',label] for label in steps]
    own=responsibility(s,when)
    if own:
        return one(own[1],own[0])
    request=directed(s,when)
    if request:
        return one(request[1],request[0],'请求')
    # Embedded questions describe what to ask, not what will happen.
    m=re.fullmatch(r'(?:'+when+r')?我(?:来|去|会)?(?:帮你|替你|代你)(?:去)?(?:问问|打听一下|问一下|咨询一下)'
                   r'(?:前台|客服|柜台|工作人员|店家|负责人)?(?:能不能|能否|可不可以|是否可以)'
                   r'([\u4e00-\u9fff]{2,9})(?:[，,](?:结果|能否办成|成不成)(?:我)?(?:不保证|说不准|还不确定))?',s)
    if m and safe_object(m[1]) and not re.search(RISK,m[1]):
        return one(m[1],'代问')
    m=re.fullmatch('(?:重试后|再试后|重新发送后|再次尝试后)?[，,]?('+NP+r'?)(?:已经|已)(发送|发|提交|整理|打印|寄)(?:出|好|完)?了?',s)
    if m and concrete(m[1]):
        return one(m[1],m[2],'已办')
    # A direct pledge to ask has an explicit scope. Do not infer a result.
    m=re.fullmatch('('+NP+r')我(?:帮你|替你|给你|代你)(?:去)?(?:问问|问一下|问下|问|打听一下|咨询一下)'
                   r'(?:[，,](?:成不成|能不能成|结果|能否办成|有没有|行不行|能否成功)(?:还)?(?:得|要)?(?:看|等|由)[\u4e00-\u9fff]{1,8})?',s)
    if m and safe_object(m[1]) and len(m[1])>=2 and not re.search(r'帮|想|我|不|说|问|你|得|看|让|请|代|替|会|要|可能|转告|要求|能|去|对方|希望|愿意|叫|有空|等',m[1]):
        return one(m[1],'代问')

    # Ownership formula, with optional time or explicit result-neutral process.
    m=re.fullmatch('('+VERB+')('+NP+r'?)(?:这件事|这事|的事|这一项)(?:就)?'
                   r'(?:包在?我身上|交给我|我来负责|我负责|我来办|由我负责)'
                   r'(?:[，,](?:我)?(?:'+when+r'|(?:早饭|午饭|晚饭|开会|下班|放学|周末)前)(?:就)?(?:处理|办|安排|去办))?',s)
    if m:
        return one(m[2],m[1])
    # Concrete delivery direction and object. Do not auto-promote generic plans.
    m=re.fullmatch('(?:'+when+r')?我(?:'+when+r')?(?:会|来|去)?(?:给你|帮你|替你)'
                   r'(?:顺路|顺便|顺手)?(带|捎|买|寄|送)'+COUNT+'('+NP+r')',s)
    if m:
        return one(m[2],m[1])
    m=re.fullmatch(r'(?:借来|借走|借|租|拿走|拿|借用)的'+COUNT+'('+NP+r')[，,]我(?:'+when+
                   r'|负责|来|会)(?:就)?(?:还|归还|送还|交还)给你',s)
    if m:
        return one(m[1],'还')

    # An object can precede a request. A question by itself never creates a task.
    direct=single_item_request(s)
    if direct:
        return one(direct[1],direct[0],'请求')
    q=re.sub(r'(?:可以吗|行吗|好吗|吗|吧)?[？?]?$','',s)
    m=re.fullmatch(r'(?:(?:'+when+'|'+place+r')的)?('+NP+r'?)(?:能不能|能否|能|可以|麻烦你|请你|能请你)'
                   r'(?:帮我|替我|给我|顺便|帮忙)?(?:去|来)?('+VERB+r')(?:一下|好|掉)?',q)
    if m and not re.search(r'的|能|请|帮|愿意|麻烦|谁|凭|要|怎么|有空|方便|何必|该|让|希望|等|有事|也|却|才|就|或|只|敢|得',m[1]):
        return one(m[1],m[2],'请求')
    m=re.fullmatch(r'(?:你)?(?:能否|能不能|能|可以|请你|麻烦你)(?:帮我|替我)?把'+COUNT+
                   '('+NP+r'?)(?:一起|一并|都)?('+VERB+r')(?:一下|好|掉|回来|过去)?',q)
    if m:
        return one(m[1],m[2],'请求')
    m=re.fullmatch(LEAD+r'谁(?:来|负责|愿意|去)?(记|写|做|整理|核对|打印)('+PRODUCT+')',q)
    if m:
        return one(m[2],m[1],'请求')

    m=re.fullmatch('('+NP+r'?)(?:先)?(?:不用|别|不要|不必)(?:再)?(整理|核对|打印|发|寄|交|提交|扛|搬|搬运|递送|送)了?',s)
    if m and concrete(m[1]):
        return one(m[1],m[2],'搁置' if '先' in s else '取消')
    m=re.fullmatch('('+NP+r'?)(?:改到|推迟到|挪到)(?:'+when+r')(?:再)?(整理|核对|打印|发|寄|交|提交|扛|搬|搬运|递送|送)',s)
    if m and concrete(m[1]):
        return one(m[1],m[2],'改期')
    # Explicit object and predicate, never a destination-only arrival.
    m=re.fullmatch(r'(?:我)?(?:把)?('+NP+r'?)(?:已(?:经)?)?(整理|核对|打印|印制|印|悬挂|挂|贴|搬运|搬|扛|取|发|寄|提交)(?:好|完|出|走|到手|给你)了',s)
    if m and concrete(m[1]):
        return one(m[1],m[2],'已办')
    m=re.fullmatch(r'(?:我)?(?:把)?('+NP+r'?)(?:已(?:经)?)?(送|带|交|递送|还)(?:到你手里|给你)了',s)
    if m and concrete(m[1]):
        return one(m[1],m[2],'已办')
    m=re.fullmatch(r'(?:我)?(?:把)?('+NP+r'?)(?:还没|没有|未能)(整理|核对|打印|印制|印|悬挂|挂|贴|搬运|搬|扛|取|发|寄|送|带|交|提交)(?:好|完|出|走|到手|给你|出去)?',s)
    if m and concrete(m[1]):
        return one(m[1],m[2],'未办')
    # The same concrete mention can update only its own action, in this chat.
    m=re.fullmatch('('+NP+r'?)(?:已经|已)(归还|还|取|搬|贴|捎|带|送|寄|退|买)(?:好|完|走|回|给你|到手)?了',s)
    if m and m[2] not in ('送','带','捎'):
        return one(m[1],m[2],'已办')
    m=re.fullmatch('('+NP+r'?)(?:不用|不必|别)(?:再)?(归还|还|取|搬|贴|捎|带|送|寄|退|买)了',s)
    if m:
        return one(m[1],m[2],'取消')
    # A typed work product has independently addressable actions and changes.
    m=re.fullmatch('('+PRODUCT+r')(先)?(?:不用|别|不要|不必)(?:再)?(记|写|做|整理|打印|发|交|寄|提交)了?',s)
    if m:
        return one(m[1],m[3],'搁置' if m[2] else '取消')
    m=re.fullmatch('('+PRODUCT+r')(?:改到|推迟到|挪到)(?:'+when+r')(?:再)?(记|写|做|整理|打印|发|交|寄|提交)',s)
    if m:
        return one(m[1],m[2],'改期')
    m=re.fullmatch(r'(?:我)?(?:把)?('+PRODUCT+r')(?:已经|已)?(记|写|做|整理|打印|发|交|寄|提交)(?:好|完|出|到群里)?了',s)
    if m:
        return one(m[1],m[2],'已办')


def linked_reply(text,action,when):
    """A volunteered first step and a statement of a second step about its output."""
    m=re.fullmatch(r'(?:好[的嘞]?，|行，)?我(?:来|负责)?(记|写|做|整理|核对|打印)[，,]'
                   r'(?:我)?(?:'+when+r'|然后|之后|再|接着)(?:再|就)?(发|提交|交|寄)(?:到|给)?(?:群里|群里去|你|大家|群内)',text)
    if m and re.fullmatch(m[1]+PRODUCT,action):
        return [['承诺',action],['承诺',m[2]+action[len(m[1]):]]]


STANDING = r'(?:从今往后|今后|以后|往后|下次起|从现在起|一直|长期|平时|通常|固定|例行|每(?:天|周|月|季度|年|次|期|回))'
SPECIFIC = r'(?:这次|本次|这期|本期|这份|这一份|本周的|今天|明天|今晚|明早|后天|(?<!每)(?:下|本)?周[一二三四五六日天])'
LIMIT = '只核答复逐项列出的分工，未见承担全程或其他环节的依据。'


def role_parts(text):
    """Extract coordinated phrases for local review only, never infer acceptance."""
    s=text.strip().rstrip('。！!')
    if len(s)>100 or re.search(r'没|不|别|说|如果|也许|打算|考虑|可能|想|试试|愿意|要是|例子|转述|举例|例如|开玩笑|先看|尽量|能否|是否|还是|或者|的话|[?？]',s):
        return []
    s=re.sub(r'^(?:算我一个|我来|可以|行|好的?|没问题|算上我)[，,]','',s)
    m=re.fullmatch(r'(.+?)(?:都|全|一起)?(?:归我|算我的|交给我|由我负责|我来负责|我负责|我来|由我来)',s)
    if not m:
        m=re.fullmatch(r'(?:我只负责|我负责|我来负责|我承担|我来)(.+)',s)
    parts=re.split('和|、|与|及|还有',m[1]) if m else []
    minimum=1 if s.startswith('我只负责') or s.endswith('归我') else 2
    if (minimum<=len(parts)<=4 and len(set(parts))==len(parts) and
            all(re.fullmatch(r'[\u4e00-\u9fff]{2,8}',v) and not re.search('你|他|她|我|谁|所有|整个|全程|全场',v) for v in parts)):
        return parts
    return []


def role_prompt(text):
    m=re.fullmatch(r'[^，,。？！?！；;]{0,32}?谁(?:来|负责|能|愿意|可以)?([\u4e00-\u9fff]{2,8})[？?]?',text.strip())
    if m and not re.search('说|听说|转述|假设|如果|谁说|谁让|难道|怎么|不是|或者|还是|[“”「」]',text):
        return m[1]
    return ''


def standing(text):
    return bool(re.match(r'^(?:我)?'+STANDING,text.strip()))


def division(s):
    """Contrast explicitly stated delegation boundaries, not inferred preferences."""
    topic='整稿交给工具'
    if re.fullmatch(r'(?:这份|以后|今后)?(?:周报|月报|简报|报告|总结|稿子|文稿)(?:全部|全|都|完全|直接)'
                    r'(?:让|交给|由|用)'+WRITER+r'(?:来)?(?:写|做|生成|处理)(?:就够了|就行了?|即可|就可以了?)?',s):
        return [['观点',topic,'全稿交给工具','支持']]
    periodic=re.fullmatch(STANDING+r'(?:[一二三四五六日天])?[，,]?(?:周报|月报|简报|报告)?的?'
                          r'(?:数据|数字|数值|统计|金额)(?:都)?(?:由)?我(?:来|负责)(?:核|核对|复核|检查|校对)',s)
    if periodic:
        return [['分工','核对数据']]
    one=re.fullmatch(SPECIFIC+r'(?:的)?(?:周报|月报|简报|报告|总结|稿子|文稿)?(?:的)?'
                     r'(?:数据|数字|数值|统计|金额)(?:由)?我(?:来|负责)(?:核|核对|复核|检查|校对)'
                     r'(?:[，,](?:正文|文字|文案|内容)(?:由|让|交给)?(?:它|'+WRITER+r')(?:来)?(?:写|生成|起草))?',s)
    if one:
        return [['承诺','核对数据']]
    m=re.fullmatch(r'(?:(?:上次|之前|这次)?(?:数字|数据|金额|统计|数值)(?:弄反了|错了|弄错了|算错了|有误|出错了)[，,])?'
                   r'(?:(?:'+STANDING+r'|改成|现在|以后改为)[，,]?)(?:每期|每周|每月)?(?:周报|月报|简报|报告)?的?'
                   r'(?:数据|数字|数值|统计|金额)(?:由)?我(?:来|负责)(?:核|核对|复核|检查|校对)[，,]'
                   r'(?:正文|文字|文案|内容)(?:由|让|交给)?(?:它|'+WRITER+r')(?:来)?(?:写|生成|起草)',s)
    if m:
        return [['修正',topic,'本人核数，工具撰文','反例'],['分工','核对数据']]


def activity(t):
    # Match the whole activity before trying a single-character object.
    m=re.search(r'逛(?:个|一下|一逛|一趟)?(书店|商场|展览|公园|市场|博物馆|超市|夜市)',t)
    if m:
        return '逛'+m[1]
