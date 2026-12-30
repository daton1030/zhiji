"""Finite Chinese turn grammars. Only fixed labels and source handles leave this module."""
import re
from collections import defaultdict
from datetime import datetime
from clean_wechat import digest, encode
import turn_patterns as patterns
import clarify_turn

# Separate means of delivery. A noun without a verb is a selector, never a task.
N = r'(?:路线图|示意图|座位图|地图|流程图|平面图|样册|画册|手册|宣传册|目录|文档|课件|会议室|场地|酒店|车票|机票|餐厅|房间|雨衣|外套|水杯|充电宝|耳机|背包|口罩|手电筒|证件|工牌|伞|咖啡|充电器|雨伞|快递单号|电子门票|电子票|门票|合同|资料|文件|方案|链接|照片|展册|样品|钥匙|相机|灯架|灯|报表|清单|报价单|发票|清样|票据|图纸|包裹|书|地址|定位|报告|表格|门卡|材料|快递|海报|样稿|图|票|钱|款)'
V = r'(?:预订|预约|订|租|发|寄|送|带|交|取|拿|还|付|转|签|打印|提交|上传|买)'
DAY = r'(?:今天|今日|今晚|明天|明早|明晚|后天|大后天|这周末|周末|下周末|(?:下|这)?(?:周|星期)[一二三四五六日天]|下周|下月)'
CLOCK = r'(?:散会后?|开完会后?|会后|会议结束后?|放学后?|课后|下课后?|下班以后|忙完后?|吃完饭后?|午饭后|晚饭后|到家后|上午|中午|下午|晚上|早上|晚点|稍后|一会儿?|待会儿?|回头|等会儿?|马上|等下|稍等|一早|晚些时候|下班后|下班|到时候|现在|这就|稍晚)'
TIME = DAY + '?' + CLOCK + r'?(?:[零一二三四五六七八九十两0-9]{1,3}点半?[前后]?)?'
SLOT = r'(?:' + DAY + CLOCK + '?|' + CLOCK + r'|[0-9月日号点时分: ]{1,16}|再定)(?:[零一二三四五六七八九十两0-9]{1,3}点半?[前后]?)?'
WHO = r'(?:我(?:负责|会|来|保证|答应你|答应|一定|肯定|帮你|给你|这边|替你|包了|负责给你)?|由我(?:来|负责)?|交给我)'
MOD = r'(?:也会|还会|就|一定|会|来|给你|帮你|替你|负责|顺便|顺手|再|先|准时|直接|去|过来|过去|给你把)'
QUANTITY = r'(?:一杯|杯|一份|两张|一张|个|一下|份|一下子|一本|一套|一把|一个)?'
DO = (r'(?:(?P<v>'+V+r')(?:过来|过去|给你|出来|出|给我|来|去|上|回|到|好)?'
      + QUANTITY+r'(?P<n>'+N+r')(?:给你|给我|你|过去|过来|去|来|上|到楼下)?'
      +r'|(?:把)?'+QUANTITY+r'(?P<obj>'+N+r')(?P<w>'+V+r')(?:给你|给我|你|过去|过来|出去|来|去|上|出|好|到楼下)?'
      +r'|(?P<single>(?:来|去)?接(?:你|我|人)(?:去看展)?|转账|付钱|付款|见面|碰面|回电话|给你回电话|打电话|取件|寄件|订票|还钱))')
INTENT = r'想|打算|考虑|愿意|尽量|争取|试[试看]|看看|试一试|希望|计划|也许|大概|可能|有意|可以|应该|看情况|看能不能|准备[去给发带寄]|有机会|再说|不一定|再看|想办法|试着'
COND = r'如果|假如|假设|要是|(?<!纪)要不|除非|万一|只要|有空|方便的话|的话|到时再|等.+再|前提|看时间|才会|取决于|条件|有时间|有机会|有需要|等我确认|等通知'
REPORT = r'(?:(?:我|你|他|她)(?:刚刚|以前|刚才|曾经|之前|已经)?(?:让|告诉|通知|转告|要求|提醒|回复|跟|对|向)(?:他|她|别人|对方|同事|朋友|[小老][\u4e00-\u9fff])们?(?:说|讲|过|了)?[，,：:]|(?:他|她|别人|对方)(?:告诉|要求|提醒|让|通知)我[，,：:])|(?:^|[，,]).{0,8}(?:反问|转达|复述|提醒|问道|说过|问过|问)[：:,，]|举例|例子|做个假设|举个栗子|例如|比如|假设|示范|打比方|照着说|原话|转述|转发|转告|听说|据说|假装|开玩笑|(?:^|[，,]).{0,10}说[：:,，]|[他她你]说|对方说|[“「”」"‘’『』]|^.{1,8}说我|引用'
UNCLEAR = r'[?？]|是否|是不是|能否|要不要|能不能|或许|[吗嘛](?:$|[，,])|没说过我|我没说|[或还]是|失败|被拒|驳回|未成功|别取消|不取消|不要取消|没取消|没有取消|取消不了'
ANSWER = r'行|好|好的|没问题|行啊|包在我身上|交给我吧?|我来吧?|我来处理|我来办|我负责|我来搞定|好嘞|成'
ARRIVAL = r'(?:我)?(?:人)?(?:已经|已)?(?:到(?:楼下|门口|现场|公司|家|了|地方|车站|机场|小区)|在楼下|到站|到了楼下)了?[啊哈啦]?'
PROGRESS = r'准备好|整理好|打包好?|装好|拿到|取到|取好|买好|打印好|写好|做好|签好|在路上|出发|正在整理|快到|弄好|收拾好|发了一半|发了部分|只发了一部分|发了第一份|先发一半|已发一半'
PLACE = r'(?:火车站|高铁站|汽车站|车站|机场|地铁站|站台|出口|东门|西门|南门|北门|大门口|门口|前台|服务台|门卫|门店|店里|柜台|楼下|公司|办公室|学校|酒店|会场|小区|家里|楼门口|停车场|宿舍|展厅|大厅|公园|码头|路口|校门口)(?:门口|出口|楼下|大厅)?'
AT = r'(?:(?:去|到|在|来)?'+PLACE+r')'
HOUR = r'(?:[零一二三四五六七八九十两0-9]{1,3}点半?[前后]?|(?:[01]?\d|2[0-3])[:：][0-5]\d)'
WHEN = r'(?:(?:'+DAY+CLOCK+r'?|'+CLOCK+r')'+HOUR+r'?|'+HOUR+r')'
HELP = r'(?:替我|给我|帮我|帮忙|帮个忙|麻烦你|劳驾你|替我去|代我)'
RESOLVE = r'(?:我来(?:处理|负责|安排|办|搞定)?|我负责|我去办|我来吧|我来做|包在我身上|交给我吧?|由我来|我来弄|我包了|我接了)'
CUE = patterns.CANDIDATE+r'|我'+TIME+r'(?:把|向|给你|帮你|替你|带|送|拿|取|寄|发|问|订|交|打听|确认|去|来|负责|安排|搞定|处理)|(?:带|送|寄|拿|交|发)到|这件事我|接你|接人|接我|寄到|送到|送去|送来|带来|带去|过去|过来|问问|问下|打听|帮忙|帮你|替你|托你|交给我|包在我身上|谁来|谁去|我来|我会|我去|我负责|我给你|我把|我包了|帮我|替我|代我|能发|能拿|能带|能送|能寄|谁负责|我问|我订|我送|我带|我发|给你送|给你带|我搞定|麻烦你|预订|预约'
VIEW = r'远程办公|居家办公|提前预约|提前确认|提前沟通|线下见面|先做样品|先试后买|线上会议|早起|加班|提前订票|线上开会|分步交付|周末加班|异地恋|先付款|先交付'
WILL = r'见面|碰面|约会|恋爱|交往|在一起|继续接触|再见面|更进一步|认识一下|合作|试试|约饭|吃饭|旅行|结婚'
BOUND = r'(?:请|我们|咱们|我)?(?:先)?(?:别联系|只想做朋友|不想再见面|不要再见面|暂时别联系|不要再联系(?:我)?了?|别再联系(?:我)?了?|不再联系了?|别再找我了?|不要再找我了?|别联系(?:我)?了?|不想见面|只做朋友|不想谈恋爱|不想再联系|不想联系了?|先别联系了?|不要联系(?:我)?了?|不约了)'
# Only an unqualified direct refusal establishes a channel constraint.
LOCAL = {
    '电话边界': r'(?:给我)?(?:打电话|回电话|打来电话|来电|致电|电话联系)(?:给我|我)?',
    '到访边界': r'(?:来找我|过来找我|过来|上门(?:找我|拜访)?|来访|到访)',
    '消息边界': r'(?:(?:给我)?发消息|发消息给我)',
}
LOCAL_NO = {k: re.compile(r'(?:(?:我)?(?:不希望|不想让|不希望再让)你|(?:请你?|你)?(?:也|以后|暂时|先)?(?:别|不要|不用))再?'+v+r'了?')
            for k,v in LOCAL.items()}
POSSIBLE_LIMIT = re.compile(r'(?:别|不要|不想|不便|不方便|不接|不用|不许|拒绝|避免|谢绝|不再|不欢迎|不接受|不允许|暂不|不希望|不可以|不能).{0,16}(?:电话|打来|来电|致电|上门|到访|来访|来我家|过来|来.{0,8}找我|消息|短信|邮件|微信)|(?:电话|上门|来访|消息|短信|邮件|微信).{0,8}(?:不接|别打|别来|别发|不方便)|只(?:用|走|接收|接受|通过)(?:邮件|短信|微信)')
LIMIT_CHECK = '渠道或到访范围待核'
SHORT = r'取消|不用|别接|不要|没|否认|已发|发了|已办|改期|改到|推迟|不去|不约|不接|不发|搁置|暂缓|联系|朋友|算了|完成|撤回|不是|不了|停|收到|办了|已付|答应|负责|决定'
REFUSAL = r'(?:我)?(?:目前|暂时|现在)?(?:不愿意|不想|拒绝)(?:再)?(?:(?:和|跟)你)?(?:见面|碰面|联系|来往|约会)了?'
THIRD = r'(?:^|[，,])(?:你|[他她]们?|对方|有人|朋友)(?:也|还|不|可能|应该|其实|好像)*(?:想|打算|愿意|可以|希望|考虑)'
QUALIFIER = r'不太确定|不能确定|不敢保证|保证不了|未必|说不定|不见得|不一定能|我应该|我愿意|试着|我希望|我计划|才怪|才不要|反话|我没答应|没有答应|我没承诺|没同意|并没答应|谁答应|谁同意|我不能保证|可以考虑|说笑|逗你|不一定|不保证|不确定|尽量|开玩笑|别当真|说不准|也许|可能|试试看|看情况|再说|想想|没决定|还没定|考虑一下|我想[，,]|我打算[，,]'
SAFE_NO = r'(?:我|我们|咱们)?(?:暂时|先|以后)?(?:别再找我|不要再找我|不要再联系我|别联系我|别再联系我|不要联系我)了?'
TOPIC_TYPES = ['分工','意愿','条件','行动','观点','修正','请求','短答','进展','抵达','收件','校订']


def canon(v, n):
    v = '订' if v=='预订' else v
    n = {'电子门票':'门票','电子票':'门票'}.get(n,n)
    return {'付钱':'付款','转钱':'付款','转款':'付款'}.get(v+n, v+n)


def verb_object(text):
    text = re.sub('(?:过去|过来|回去|回来)(?=给[你我]$)','',text)
    text = re.sub('(?:到|至|去)(?:'+PLACE+')$','',text)
    text = re.sub('(?<=拿)一下|(?<=取)一下|(?<=带)一下','',text)
    m = re.fullmatch(DO, text)
    if not m:
        return ''
    s = m['single']
    if s:
        return ('接人' if '接' in s else '付款' if s in ('转账','付钱','付款')
                else '见面' if s=='碰面' else s.removeprefix('给你'))
    return canon(m['v'] or m['w'], m['n'] or m['obj'])


def target(t):
    activity = patterns.activity(t)
    if activity:
        return activity
    found = re.findall(N,re.sub(r'书店|书城|书屋|书馆|书架|书桌|书包','',t))
    if len(found)>1:
        return ''
    if found:
        return canon('',found[0])
    if re.search(r'接[你我人]|接送',t):
        return '接人'
    m = re.search(WILL,t)
    return ('见面' if m[0]=='再见面' else m[0]) if m else ''


def request(t):
    """Only one concrete action. Never derive it from an unrelated noun."""
    if re.search(r'或|接你|给你|不方便|不用|别|有没有|有空|何必|难道|怎么|凭什么|不是|还要|不就|干嘛|谁说|倒是|莫非|还不|反正|不可能|并非', t):
        return ''
    t = re.sub(r'^(?:'+WHEN+r')[，, ]?', '', t)
    t = re.sub(r'^你(?:'+WHEN+r')(?=能|帮我|可以|给我)','你',t)
    # A single missing item may be supplied by the requester's own lead-in.
    missing = re.fullmatch(
        r'我(?:这边)?(?:还)?(?:没找到|找不到|没收到|没有|缺|没拿到)'
        r'(?:(?:[\u4e00-\u9fff]{1,8})的)?('+N+r')[，,]'
        r'(?:你)?(?:能不能|能|可不可以|可以|方便|麻烦你)(?:再|帮忙|给我)?'
        r'(发|寄|传|送|带)(?:一份|一下|一张|过来)?(?:给我|我)?(?:吗|嘛|行吗|好吗)[？?]?',t)
    if missing:
        lead=t.split('，')[0].split(',')[0]
        if len(re.findall(N,lead))==1 and not re.search(r'和|与|还有|以及|、|[他她]的|[他她]说',lead):
            return canon('发' if missing[2]=='传' else missing[2],missing[1])
        return ''
    if re.search(r'[，,、；;]|[？?].+',t):
        return ''
    t = re.sub(r'(?:可以吗|行吗|好不好|好吗|行不行|吗|嘛|吧)?[？?]?$','',t)
    assignment = re.fullmatch(r'谁(?:来|去|负责|愿意|能|可以)(?:帮忙|去|来)?(.+)',t)
    if assignment:
        return verb_object(assignment[1])
    m = re.fullmatch(r'(?:你)?(?:能不能|能否|可不可以|能|可以|方便|请你|请|麻烦你|麻烦|劳驾|帮我|帮忙|代我|替我|给我)'
                     +TIME+HELP+r'?(?:再|顺便|顺手)?'+AT+r'?(?:来|去)?(.+)',t)
    if not m:
        return ''
    return verb_object(m[1])


def elliptical_commitment(t):
    """No explicit subject: a definite time plus speaker-directed action."""
    m = re.fullmatch('(?:'+WHEN+r')'+AT+r'?(?:去|来|直接|准时)?(.+)',t)
    if not m:
        return ''
    act=m[1]
    if act=='接你':
        return '接人'
    if re.fullmatch(r'(?:给你|帮你|替你).+|.+给你',act):
        return verb_object(re.sub(r'^(?:给你|帮你|替你)','',act))
    return ''


# Scope the commitment to asking. The answer is not known and no purchase,
# booking, opening or delivery is inferred. Export only a category.
QUESTION_TOPICS = {
    '营业情况':r'(?:还|'+DAY+r'|现在|晚上)?(?:开不开(?:门)?|营不营业|开没开门|几点(?:开门|关门|打烊)|什么时候开门|营业时间|是否营业|还营业吗|开门时间|营业到几点)',
    '库存':r'(?:还)?(?:有没有货|有货没|有无库存|是否有货|库存情况|库存|到货时间)',
    '费用':r'多少钱|价格|怎么收费|费用|报价|票价',
    '时间':r'什么时候(?:出发|开始|结束|到)|几点(?:出发|开始|结束|到)|时间|时间安排|档期',
    '预订情况':r'(?:还)?(?:有没有房|有没有位|有没有位置|能不能预订|能否预订|有没有空位|有没有名额|有没有余位|有没有空档|有无余位)',
}


def inquiry(t):
    m=re.fullmatch(TIME+r'我(?:来|会|去|负责)?'+TIME+r'(?:帮你|替你|给你|代你)?(?:去|来|再)?'
                   r'(?:问问|问一下|问下|问一问|打听一下|打听下|咨询一下|确认一下|问)'
                   r'(?:门店|前台|店里|客服|老板|商家|店家|饭店|酒店|场馆|展馆|店铺|这家店|那边|工作人员)?(.+)',t)
    if m and re.search(r'我(?:来|会|去|负责)|帮你|替你|给你|代你|'+WHEN,t):
        for label,pat in QUESTION_TOPICS.items():
            if re.fullmatch(pat,m[1]):
                return '代问'+label
    return ''


def promise(t, inherited):
    direct=re.fullmatch(TIME+r'我'+TIME+r'(?:会|答应|保证|负责|一定会)'+TIME+
                        r'(给你发消息|发消息给你|上门(?:拜访)?|到访)',t)
    if direct:
        return '发消息' if '消息' in direct[1] else '上门'
    t = re.sub(r'(?:呀|啊|哈|啦|哦|的|吧|就行)$','',t)
    implicit = elliptical_commitment(t)
    if implicit:
        return implicit
    if '接我' in t or ('给我' in t and '交给我' not in t):
        return ''
    front = re.fullmatch(r'(?:这份|那个|这个)?('+N+r')(?:就)?'+TIME+WHO+r'(?:在)?'+TIME+MOD+r'{0,2}('+V+r')(?:给你|你|过去|过来|去|来|上|出)?', t)
    if front:
        return canon(front[2],front[1])
    # With a bare 我 require time or an overt responsibility marker.
    start = re.match(TIME+r'(?:就)?'+WHO+r'(?:在)?'+TIME+MOD+r'{0,3}', t)
    prefixes = []
    if start and (start[0] != '我' or t.startswith('我把') or re.match(AT+'接你$',t[1:]) or t.endswith(('过去','过来','给你')) or re.search(r'(?:到|至)'+PLACE+r'$',t)):
        prefixes.append(start[0])
    if inherited:
        rest = re.fullmatch('('+N+r')(?:也会|也由我|我也会|也要)('+V+r')(?:给你|过来|过去)?',t)
        if rest:
            return canon(rest[2],rest[1])
        m = re.match(r'(?:也会|还会|再|并且会|顺便|然后|再帮你)(?:在)?'+TIME,t)
        if m:
            prefixes.append(m[0])

    for prefix in prefixes:
        tail = re.sub('^'+AT,'',t[len(prefix):])
        action = verb_object(tail)
        if action:
            return action
    return ''


def change(t):
    """Return a state and a strict action, noun or verb selector."""
    t = re.sub(r'^(?:那就|那|这次|这回|还是|先不说了，)','',t)
    t = re.sub('^('+N+')我',r'我\1',t)
    m = re.fullmatch(r'(?:我)?(?:没有|没|从没|并未)(?:答应|承诺|说过)(?:要)?(.+)',t)
    if m and verb_object(m[1]):
        return ['否认',verb_object(m[1])]
    m = re.fullmatch(r'(?:我)?('+N+r')(?:不用了|不要了|不必了|先搁置|先放着|暂停|暂缓|搁置)',t)
    if m:
        return ['取消' if t.endswith('了') else '搁置',canon('',m[1])]
    m = re.fullmatch(r'(?:我)?(?:改到|改成|改为|推迟到|挪到)'+SLOT+r'(?:再)?(?:去|来)?接(?:你|人|我)',t)
    if m:
        return ['改期','接人']
    m = re.fullmatch(r'(?:我)?(.*?)(?:推迟到|改到|改成|改为|挪到|延到|改期到|改期|推迟|延后)('+SLOT+r')?了?',t)
    if m:
        obj = (m[1] or '').removesuffix('的时间')
        if not obj or re.fullmatch(N,obj):
            return ['改期',canon('',obj)]
        action = verb_object(obj) or verb_object(obj+(m[2] or ''))
        if action:
            return ['改期',action]
    m = re.fullmatch(r'(?:我)?('+N+r')?(?:改到|改成|改为|推迟到|挪到|改)'+SLOT+r'(?:再)?('+V+r')(?:给你)?('+N+r')?',t)
    if m and not (m[1] and m[3]):
        return ['改期',canon(m[2],m[1] or m[3] or '*')]
    m = re.fullmatch(r'(?:我)?(?:这次)?(?:取消|撤销|撤回)(.+?)(?:的安排|的事|的承诺|了)?',t)
    if m:
        obj = m[1]
        if re.fullmatch(N,obj) or verb_object(obj):
            return ['取消',verb_object(obj) or canon('',obj)]
    m = re.fullmatch(r'(.+?)(?:的安排|的事)?(?:取消|撤销|算了|作废|暂停|暂缓|先放放)了?',t)
    if m and (verb_object(m[1]) or re.fullmatch(N,m[1])):
        return ['搁置' if re.search('暂停|暂缓|先放放',t) else '取消',verb_object(m[1]) or canon('',m[1])]
    m = re.fullmatch(r'(?:我|你)?('+N+r')?(?:先)?(不用|不要|别|不必|不|暂时不|先别)(?:再|来|去|给我)?('+V+r'|接)(?:给我|给你)?('+N+r'|人|我|你)?了?',t)
    if m and not (m[1] and m[4]) and (m[2]!='不' or t.endswith('了')):
        selector = canon(m[3],m[1] or m[4] or '*')
        if m[3]=='接':
            selector = '接人'
        return ['搁置' if '先' in t or '暂时' in t else '取消',selector]
    m = re.fullmatch(r'(?:我)?(?:已经|已)?(?:把)?('+N+r')?(?:已经|已)?(?:交给你|给你|递给你|送到你手里|交到你手里)(了|啦)?',t)
    if m and ('已' in t or m[2]):
        return ['已办','交付'+(canon('',m[1]) if m[1] else '*')]
    if re.fullmatch(r'(?:我)?(?:(?:已经|已)接到(?:你|人)了?|接到(?:你|人)了)',t):
        return ['已办','接人']
    if re.fullmatch(r'(?:我)?(?:(?:已经|已)(?:付款|付清|转账|付钱)了?|(?:付款|付清|转账|付钱)了)', t):
        return ['已办','付款']
    m = re.fullmatch(r'(?:我)?(?:已经|已|刚)?(?:把)?('+N+r')?(?:已经|已|刚刚|刚)?('+V+r')(?:给你|你|出|出去|过去|好|到|完|到你手里|给你了|上|过来)?(了|啦|好了|完了)?'+QUANTITY+'('+N+r')?(?:给你)?了?',t)
    if m and not (m[1] and m[4]) and (re.search(r'已|刚|了|啦',t) or t.endswith(('完','好'))):
        # 买好/取到 are preparation for 带 or 送, not their completion.
        if ('到' in t and m[2] in ('送','带','拿') and '到你手里' not in t):
            return ['进展',target(t) or '到达待核']
        return ['已办',canon(m[2],m[1] or m[4] or '*')]
    m = re.fullmatch(r'(?:我)?('+N+r')?(?:还没|还没有|没|没有|未)('+V+r')(?:出|好|完)?('+N+r')?(?:呢)?',t)
    if m and not (m[1] and m[3]):
        return ['未办',canon(m[2],m[1] or m[3] or '*')]
    return None


def opinion(t):
    m = re.fullmatch(r'(?:我)?(以前|原来|之前|现在|后来|如今|这次)?(?:我)?(?:觉得|认为|以为|发现)('+VIEW+r')(更好|很好|好|有效|有用|没用|不好|不合适|效果差|不靠谱|靠谱)',t)
    if m:
        return ['观点',m[2],m[1] or '','支持' if m[3] in ('更好','很好','好','有效','有用','靠谱') else '反例']
    m = re.fullmatch(r'(?:我)?(以前|原来|之前|现在|后来|这次|如今)?(?:我)?(?:觉得|以为|认为)?(改为支持|改为反对|不再支持|不赞成|不支持|反对|支持|赞成)('+VIEW+r')',t)
    if not m:
        return None
    kind = '修正' if m[2].startswith(('改为','不再')) else '观点'
    return [kind,m[3],m[1] or '', '支持' if m[2] in ('支持','赞成','改为支持') else '反例']


# A question in the following clause can seek acknowledgement of a refusal.
# A question about the refusal itself, reported speech and conditions are different.
DIRECT_STOP = (r'(?:以后|今后|从现在起|从今以后)?(?:(?:我)?(?:真的|还是)?(?:不希望|不想让|不愿意让|不想|不愿意)你(?:以后|今后)?再?'
               r'|(?:我)?(?:希望|请|麻烦|拜托)(?:你|我们)?(?:以后|今后|从现在起|先)?(?:不要|别|不再|停止)再?'
               r'|(?:你)?(?:以后|今后|从现在起)?(?:请你?|麻烦你?)?(?:不要|别|停止)再?)'
               r'(?:主动|继续|来)?(?:联系我|和我联系|跟我联系|与我联系|打扰我|联系|联络我)了?')
LIMIT_ONCE = '单次例外范围待核'
SINGLE_REPLY = re.compile(r'(?:(?:这一次|这次|本次)(?:可以|允许|可|只|仅)|仅限|只准|只许|只允许|仅允许|只能|只可以|仅可|只可|就这一次).{0,15}(?:答复|回复|回一句|回一条|回个|回我|回答|联系|电话|邮件|消息|短信)')
LIMIT_DOUBT = '联系要求待核'


def boundaries(s, clauses):
    result = []
    conditional = re.search(r'说的是|我没说|我没让|并非|不是说|我没要求|你觉得|这句话|这几个字|怎么翻译|怎么写|什么意思',s)
    # Conditions govern following clauses. An explicit trailing proviso
    # about this restriction, unlike a separate hypothetical, needs review.
    conditional = conditional or re.search(r'[，,](?:除非|前提是|只限|仅限于)|[，,](?:如果|要是|假如)[^，,]+(?:的话|才算)$',s)
    if SINGLE_REPLY.search(s):
        result.append(['核对',LIMIT_ONCE])
    local = bool(POSSIBLE_LIMIT.search(s))
    restriction = ''
    for t in clauses:
        if not SINGLE_REPLY.search(t):
            restriction += t
        conditional = conditional or re.search(COND,t)
        conditional = conditional or re.search(r'也许|可能|难道|是不是|能不能|要不要|请问|说过|会不会|是否',t)
        # Full-match each clause, keeping question marks attached to its own words.
        channel = next((key for key,pat in LOCAL_NO.items() if pat.fullmatch(t)),None)
        local |= bool(channel)
        if conditional or re.search(r'[?？]|[吗嘛]$',t):
            if re.search(r'(?:不希望|别|不要|不想|拒绝).{0,10}(?:联系|联络|打扰)',t):
                result.append(['核对',LIMIT_DOUBT])
            continue
        if channel:
            if not re.search(r'晚上|早上|周末|工作时间|今天|明天|这次|除外|只限|非工作',restriction):
                result.append(['关系',channel])
        elif re.fullmatch(REFUSAL,t):
            result.append(['关系','联系边界' if re.search('联系|来往',t) else '见面边界'])
            result.append(['意愿',target(t) or '联系','','反例'])
        elif re.fullmatch(SAFE_NO,t) or re.fullmatch(DIRECT_STOP,t):
            result.append(['关系','联系边界'])
        elif re.fullmatch(BOUND,t):
            result.append(['关系','联系边界' if '联系' in t or '再找我' in t
                           else '关系边界' if '朋友' in t or '恋爱' in t else '见面边界'])
    if local:
        result.append(['核对',LIMIT_CHECK])
    return result


# Normalize time only for an independently recognizable action result. Never
# strip a person, condition, future tense, destination or a different object.
CURRENT = r'(?:现在|目前|眼下|此刻|刚才|刚刚|这会儿|这会|到现在|截至目前|刚确认|刚核实|实际上|其实|确实|最终|后来)'
FAILED = r'(?:没(?:有)?成功|未成功|失败|没(?:有)?办成|没(?:有)?完成|没(?:有)?弄成|没(?:有)?搞定|没(?:有)?办妥)(?:了|啊|呢)?'
HEDGE = r'好像|似乎|可能|貌似|也许|大概|应该|不确定|不太确定|记不清|说不准|不敢确定|无法确认|不能确定'
STATUS_REVIEW = ('否定结果','结果存疑')


def normalize_time(t):
    return re.sub(r'^((?:我)?(?:把)?(?:'+N+r')?)'+CURRENT,r'\1',t,count=1)


RETRY_PLAN = re.compile(r'(?:我)?(?:'+WHEN+r'|等会儿?|稍后|回头|一会儿?|待会儿?)?(?:我)?(?:会|打算|准备)?'
                        r'(?:再试|重试|重新试|再试试|(?:再|重新|重)发(?:送)?)(?:一下|一次|一遍|一回)?')
RETRIED = re.compile(r'^(?:我)?(?:重试|再试|再次尝试|重新提交|(?:重新|重|再)发(?:送)?)(?:了)?(?:一次|一遍)?(?:之后|以后|后)[，,]?')


def split_retry(text):
    parts=re.split('[，,；;。！!]',text.strip(' 。！!'))
    if len(parts)==2 and RETRY_PLAN.fullmatch(parts[1]) and len(parts[0])<=60:
        change_row=result_change(parts[0])
        if change_row and change_row[0]=='否定结果':
            return change_row


def result_change(t):
    # The bare form needs an immediate, same-speaker antecedent in connect().
    u=normalize_time(re.sub(r'^(?:但其实|但是|不过|结果|更正一下|更正|不对|但|还是|并|实际|最终)','',t))
    repeated=re.fullmatch(r'(?:我)?(?:把)?('+N+r')(?:已经|已|刚刚|刚)?(?:重新|再次|重)发(?:送)?(成功|失败)了?',u)
    if repeated:
        return ['已办' if repeated[2]=='成功' else '否定结果',canon('发',repeated[1])]
    retry=RETRIED.match(u)
    if retry:
        u=u[retry.end():]
        if not re.search('已|刚|了$',u):
            return
    u=re.sub(r'发送(?=错|给错|成功|失败|没|未|出|了|给你|完|$|'+N+r')','发',u)
    # A renewed attempt is not a result. Only remove the repeat marker
    # directly before a send verb; change() still requires a completion cue.
    u=re.sub(r'^((?:我)?(?:已经|已|刚刚|刚)?(?:把)?(?:'+N+
             r')?(?:已(?:经)?|刚刚|刚)?)(?:重新|再次|重)(?=发)',r'\1',u)
    # A class-level correction without a named item is local to the last
    # send only. It does not reverse submissions or unrelated transfers.
    if re.fullmatch(r'(?:我)?发(?:错了?(?:文件|附件|版本|内容)|给你的是(?:另(?:外)?|别的)(?:一|那)(?:份|版|个|张|套))了?',u):
        return ['结果存疑','发*']
    wrong=re.fullmatch(r'(?:我)?(?:把)?('+N+r')?(?:(发|寄|送)(?:错(?:了)?(?:人|收件人|对象|地址|群)|给错人|给(?:别人|其他人))|(?:收件人|接收人|收件地址)(?:弄|填|写|选|搞)?错)了?',u)
    if wrong:
        # No object or recipient alone cannot invalidate a payment.
        return ['结果存疑',canon(wrong[2] or '发',wrong[1] or '*')]
    u=re.sub('转账(?=没成功|未成功|失败)','付款',u)
    # An unfinished result can be located, but cannot close a task on its own.
    if re.search(r'(?:…+|\.{3,})$',u):
        incomplete=change(u.rstrip('….'))
        if incomplete and incomplete[0] in ('已办','未办') and incomplete[1] and not incomplete[1].endswith('*'):
            return ['结果存疑',incomplete[1]]
    if re.fullmatch(FAILED,u):
        return ['否定结果','']
    negative=re.fullmatch(r'(?:我)?(?:把)?('+N+r')?('+V+r')(?:出|出去|给你)?'
                          r'('+N+r')?(?:没(?:有)?成功|未成功|失败)(?:了)?',u)
    if not negative:
        negative=re.fullmatch(r'(?:我)?(?:把)?('+N+r')?(?:并|还)?(?:没(?:有)?|未)(?:能)?('+V+r')(?:成功|出去|成|出来|给你)('+N+r')?(?:呢)?',u)
    if negative and not (negative[1] and negative[3]):
        return ['否定结果',canon(negative[2],negative[1] or negative[3] or '*')]
    if re.search(HEDGE,u):
        if re.fullmatch('(?:'+HEDGE+r')'+FAILED,u):
            return ['结果存疑','']
        plain=normalize_time(re.sub(HEDGE,'',u).rstrip('呢吧'))
        guess=change(plain)
        if guess and guess[0] in ('已办','未办'):
            return ['结果存疑',guess[1]]
        mixed=re.fullmatch(r'(?:我)?('+N+r')?('+V+r')(?:没|没能|没有|未)\2(?:出去|出|成)?('+N+r')?(?:我)?',plain)
        if mixed and bool(mixed[1])!=bool(mixed[3]):
            return ['结果存疑',canon(mixed[2],mixed[1] or mixed[3])]
        mixed=re.fullmatch(r'(?:我)?('+N+r')?(?:有没有|是否|到底有没有|到底是否)(?:已|已经)?('+V+r')(?:出去|成功|出|成)?('+N+r')?',plain)
        if mixed and bool(mixed[1])!=bool(mixed[3]):
            return ['结果存疑',canon(mixed[2],mixed[1] or mixed[3])]
    if u!=t:
        revised=change(u)
        if revised and revised[0] in ('已办','未办','进展'):
            return revised
    return None


UNSET = r'(?:(?:还|暂时)?没(?:有)?(?:最终|完全)?(?:确定|敲定|说好|商定|定下来|定)|(?:还|暂时)?不(?:太|能|敢)?确定|未定|待定)'
UNDECIDED = '承担程度待核'
TIMING = '时间待核'


def qualification(tail, actions):
    # Qualify only an unambiguous pledge. A missing date is not a missing owner.
    promises = [a[1] for a in actions if a[0]=='承诺']
    if not promises or len(tail)>60:
        return
    tail=re.sub(r'^(?:但是?|不过|只是|可)?(?:我|这事)?','',tail.strip(' 。！!'))
    if re.fullmatch(r'(?:具体)?(?:时间|日期|几点|哪天|什么时候|时段)'+UNSET+r'(?:呢|呀|啊)?',tail):
        return TIMING
    if len(promises)!=1:
        return
    if re.fullmatch(UNSET+r'(?:呢|呀|啊)?',tail):
        return UNDECIDED
    m=re.fullmatch(UNSET+r'(?:是不是|是否|能否|能不能|要不要)?(?:由我|由谁|谁|我)?(?:来|负责)?'
                   r'('+V+r'|回|回电话|上门|到访|给你发消息)(?:给你)?('+N+r'|消息)?',tail)
    if m and promises[0].startswith({'给你发消息':'发消息','到访':'上门'}.get(m[1],m[1])) and (
            not m[2] or promises[0].endswith(m[2])):
        return UNDECIDED


def qualify(actions, scope):
    if scope==UNDECIDED:
        return [['核对',scope] if a[0]=='承诺' else a for a in actions]
    return actions+[['核对',scope]]


def classify(text):
    repeated=re.fullmatch(r'(?:我)?(?:把)?('+N+r')(?:已经|已)?(?:重发|重新发送|重新发)了[，,](?:但|可是)?(?:还是|仍然|仍)(?:没发出去|没成功|发不出去|发送失败)了?[。！!]?',text)
    if repeated:
        return [['否定结果',canon('发',repeated[1])]]
    retry=split_retry(text)
    if retry:
        return [retry,['意愿','重试','重试计划','事实']]
    # Do not let punctuation alone turn a retracted undertaking into a task.
    parts=re.split(r'[。！!；;，,]',text.rstrip(' 。！!'))
    if len(parts)==2 and len(parts[-1])<=60 and re.search(UNSET,parts[-1]):
        before=classify_base(parts[0])
        scope=qualification(parts[-1],before)
        if scope:
            return qualify(before,scope)
    return classify_base(text)


def classify_base(text):
    result = []
    for sentence in re.split(r'[。！!；;]',text):
        s = sentence.strip()
        if not s:
            continue
        division = patterns.division(s) if len(s)<=120 else None
        if division:
            result.extend(division)
            continue
        # Only the speaker explicitly restating their own direct boundary.
        restated=re.fullmatch(r'我(?:(?:之前|以前|早就|已经|刚才|先前|早|刚刚)?(?:(?:跟|向|对)你)?(?:说过|强调过|要求过|讲过|提醒过)了?|再(?:说|强调|重申)一遍|重申)[，,:：]\s*(.+)',s)
        if restated and not re.search(r'是不是|说过吗|问你|是否|还记得|对吗|对不对|说没说|[“”「」]',s):
            first=re.split('[，,]',restated[1])[0]
            if re.fullmatch(DIRECT_STOP,first) or any(x.fullmatch(first) for x in LOCAL_NO.values()):
                s=restated[1]
        if len(s)>512 or re.search(REPORT,s):
            result.append(['核对','过长或转述'])
            continue
        if patterns.role_parts(s):
            result.append(['核对','分工范围待核'])
            continue
        clauses = [x.strip() for x in re.split('[，,\n]',s) if x.strip()]
        limits=boundaries(s,clauses)
        result.extend(limits)
        if len(clauses)==1 and limits and any(a[0]=='关系' for a in limits):
            continue
        if not re.search(COND+r'|[?？]|[吗嘛]$|假装|难道|开玩笑|举例|才怪',s):
            correction=result_change(re.sub(r'^(?:不对|更正一下|更正|(?:我)?(?:刚才)?说错了)[，,]','',s))
            if correction:
                result.append(correction)
                continue
        ask_only = inquiry(s)
        if ask_only and not patterns.standing(s) and not re.search(r'[？?]|反问|如果|假如|可能|打算|考虑|大概|尽量|要是|不一定',s):
            result.append(['承诺',ask_only])
            continue
        ask = request(s)
        if ask and not re.search(COND,s):
            result.append(['请求',ask])
            continue
        if (re.search(UNCLEAR,s) or re.search(r'才怪|才不要|说着玩的|说笑的|开玩笑|反话|难道|怎么可能|^可以[，,]',s) or re.search(THIRD,s) or
                (len(clauses)>1 and re.search(QUALIFIER,s))):
            result.append(['核对','疑问、否定或结果存疑'])
            continue
        if re.search(COND,s):
            result.append(['条件',target(s) or '条件未核实'])
            if re.search(INTENT,s):
                result.append(['意愿',target(s) or '意愿待核','条件下表述',
                               '反例' if re.search('不愿|不想|不打算|没打算',s) else '事实'])
            continue
        recurring = False
        inherited = False
        for pos,t in enumerate(clauses):
            if patterns.standing(t):
                recurring=True
                inherited=False
                part=patterns.division(t) if len(t)<=120 else None
                if part and part[0][0]=='分工':
                    result.extend(part)
                    continue
                t=re.sub(r'^(我?)'+patterns.STANDING+r'(?:[一二三四五六日天])?',r'\1',t)
                if not t:
                    continue
            elif re.match(patterns.SPECIFIC,t):
                recurring=False
            if any(v.fullmatch(t) for v in LOCAL_NO.values()) or re.fullmatch(SAFE_NO,t) or re.fullmatch(BOUND,t) or re.fullmatch(REFUSAL,t) or re.fullmatch(DIRECT_STOP,t):
                continue
            correction=result_change(t)
            if correction:
                result.append(correction)
                continue
            if re.fullmatch(ANSWER,t):
                result.append(['短答','答复范围待核'])
                continue
            if re.search(INTENT,t) or t.endswith('吧'):
                result.append(['意愿',target(t) or '意向待核','',
                               '反例' if re.search('不愿|不想|不打算|没打算',t) else '事实'])
                continue
            if re.fullmatch(r'(?:我)?(?:已|已经)?(?:带着|拿着)'+N+r'(?:到楼下|到门口|到了|到现场)了?',t):
                result.append(['抵达',target(t)])
                continue
            if re.fullmatch(ARRIVAL,t):
                result.append(['抵达','抵达地点'])
                continue
            if re.fullmatch(r'(?:我)?(?:已经|已)?(?:收到|拿到手)(?:了)?(?:'+N+r')?了?[啊啦]?',t):
                result.append(['收件',target(t) or '未指明事项'])
                continue
            view = opinion(t)
            if view:
                result.append(view)
                continue
            if re.fullmatch(r'(?:以前|原来|之前|现在|后来|如今)?我(?:改为|改成|不再)?(?:支持|赞成|反对)[\u4e00-\u9fff]{2,16}',t):
                result.append(['核对','观点主题待核'])
                continue
            if re.fullmatch(r'(?:我)?(?:已经|已)?(?:取到|拿到|买好|打印好|签好)(?:了)?'+N+r'了?',t):
                verb = re.search('取|拿|买|打印|签',t)[0]
                result.append(['步骤',canon(verb,target(t))])
                continue
            if re.fullmatch(r'(?:我)?(?:把)?(?:'+N+r')?(?:已经|已)?(?:'+PROGRESS+r')(?:了)?(?:'+N+r')?了?',t):
                result.append(['进展',target(t) or '准备中'])
                continue
            if re.fullmatch(r'(?:我们|我)?(?:已经|已)?(?:见面|碰面|一起吃饭|吃饭|约会|提交申请|报了名|去过|参加活动)了?',t) and re.search('已|了|过',t):
                result.append(['行动',target(t) or '行动自述'])
                continue
            if recurring and re.search(r'取消|撤销|暂停|改期|不用|不再|不发|不去|不寄|搁置',t):
                result.append(['核对','分工变动与单次事项待核'])
                continue
            update = change(t)
            if update:
                result.append(update)
                continue
            if inherited and result[-1][0]=='承诺' and re.fullmatch(r'(?:然后|再|接着|再给你)(?:我)?(?:送|带|交|寄|还)(?:过去|过来|给你|来|去)',t):
                n = target(result[-1][1])
                if n and re.fullmatch(N,n):
                    result.append(['承诺',canon(re.search('送|带|交|寄|还',t)[0],n)])
                    continue
            act = promise(t,inherited)
            if act and pos and elliptical_commitment(t) and not inherited and not all(
                    re.fullmatch(ANSWER,lead) for lead in clauses[:pos]):
                result.append(['核对','省略主语，前文归属待核'])
                continue
            if act:
                result.append(['分工' if recurring else '承诺',act])
                inherited = not recurring
                continue
            if re.match(r'^(?:我)?(?:决定|确定要)',t):
                result.append(['决定','决定线索'])
            elif re.match(r'^我(?:以前以为|原来以为|现在认为|改变了看法|意识到|发现)',t):
                result.append(['认知','看法线索'])
            elif t in ('取消','取消了','改期','算了','不去了','不用了','撤销了','别了'):
                result.append(['改期' if t=='改期' else '取消',''])
            elif re.fullmatch(r'(?:不是我|我不负责|我没答应)(?:发|寄|带|付|接)?',t):
                result.append(['否认',''])
            elif re.fullmatch(r'(?:先)?(?:搁置|暂缓|暂停|放一放|先放着)了?',t):
                result.append(['搁置',''])
            elif re.fullmatch(r'(?:我)?(?:已经|已)?(?:办完了|已办|办好了|完成了|搞定了)',t):
                result.append(['已办',''])
            elif (target(t) or re.search(CUE,t) or re.search(SHORT+'|我来|我会|撤销|搞定|带来|同意|拒绝|改主意|改口|不确定|答复|送过去',t)
                  or (len(t)<=8 and t not in ('谢谢','请留意查收','嗯','收到啦'))):
                result.append(['核对','动作或对象待核'])
    return result


def seconds(a,b):
    return (datetime.fromisoformat(b['time']) - datetime.fromisoformat(a['time'])).total_seconds()


def matches(selector, name):
    if not selector or selector==name:
        return True
    if selector.startswith('交付'):
        return name.startswith(('送','带','交','还')) and (selector=='交付*' or name[1:]==selector[2:])
    if selector.endswith('*'):
        return name.startswith(selector[:-1])
    return bool(re.fullmatch(N,selector) and re.fullmatch(V+re.escape(selector),name))


def acceptance(b, action):
    # Strong first-person ownership can resolve a short request. Bare assent
    # alone must never be promoted on an unverified export.
    body=re.sub(r'^(?:好嘞|好的|好|可以|行啊|行|没问题|成|嗯)[，, ]+', '', b)
    body=re.sub('^(?:这个|这件事|这项)(?=我负责|我来办|交给我)','',body)
    echo=re.fullmatch('我(?:来|负责|去)('+patterns.ACT+')',body)
    if echo:
        # Match predicate boundaries as well as the verb. 发 is not 发消息.
        verb=patterns.ALIAS.get(echo[1],echo[1])
        return bool(re.fullmatch(re.escape(verb)+'(?:物件_[a-f0-9]{12}|'+N+'|'+patterns.PRODUCT+')',action))
    if re.fullmatch(RESOLVE,body):
        return True
    if re.fullmatch('我'+V,body):
        return False
    m=re.fullmatch(TIME+r'我'+TIME+r'(?:来|负责|就去|去|给你|帮你|会|就)?('+V+r'|提|接)(?:过去|过来|给你|你|去|来|一下)?',body)
    return bool(m and action.startswith('订' if m[1]=='预订' else patterns.ALIAS.get(m[1],m[1])))


def pair_actions(prev, row, before, text, good, strong_ok, states):
    """Recompute pronoun/answer binding on every replay, never cache it in a month."""
    if row['flags'] or row['annotated'] or not prev or prev['flags']:
        return
    delta = seconds(prev,row)
    if not 0 < delta <= 600:
        return
    a = before.strip('。！! ')
    b = text.strip('。！! ')
    same = prev['who']==row['who']
    if (same and len(prev['actions'])==len(row['actions'])==1
            and prev['actions'][0][0]=='结果存疑' and row['actions'][0][0] in ('已办','未办')
            and prev['actions'][0][1]==row['actions'][0][1] and not row['actions'][0][1].endswith('*')):
        # A complete statement of uncertainty ends its own scope.
        row['context_mid']=prev['mid']
        return
    if same and delta<=180 and not before.endswith(('。','！','!','？','?')) and (
            re.search(REPORT,before) or re.search(COND,before) or re.search(r'转述|如果|假如|他告诉我|她告诉我|说[：:]$',a)):
        row['actions']=[['核对',LIMIT_DOUBT] if x[0]=='关系' and x[1].endswith('边界') else x for x in row['actions']]
    # A complete conditional preference and a fresh, explicit first-person
    # retrospective are independent. A bare fragment or reported speech is not.
    if (same and good and not re.search(REPORT,before)
            and any(k[0]=='意愿' and len(k)>2 and k[2]=='条件下表述' for k in prev['actions'])
            and re.fullmatch(r'(?:如果|要是|只要|假如).{1,12}?[，,]?我(?:就|才)?(?:想|愿意|不愿意|打算|计划)(?:'+WILL+')',a)
            and re.fullmatch(r'(?:我|我们)(?:这次|已经|后来|确实)?(?:'+WILL+r')了',b)
            and len(row['actions'])==1 and row['actions'][0][0]=='行动'):
        return
    if same and delta<=180 and len(a)<=512 and not before.endswith(('。','！','!','？','?')):
        if (re.search(COND+'|'+REPORT+'|'+QUALIFIER,before) or re.search('(?:他|她|对方|有人)(?:问|说|提到)[：:]?$',a) or re.search(r'我没说过|没答应|没说|如果|要是|不保证|只是说|他说|她说|转述|尽量|试试|不一定|我想|打算|可能|我说的是|据说|举个例子|说(?:的)?[:：]?$|我没说过要',a)):
            row['actions'] = [['核对','上文条件或转述未解除'] if k[0] in states or k[0] in STATUS_REVIEW or k[0] in ('请求','修正','观点','行动') else k for k in row['actions']]
            row['context_mid'] = prev['mid']
            return
    if not strong_ok or prev.get('annotated') or len(prev['actions'])!=1:
        return
    if re.search(r'[。！!；;\n]',a+b):
        return
    k, obj, *_ = prev['actions'][0]
    # Repeated action/object can be a reply, but only the same destination
    # (when both given) supplies evidence for binding it to this request.
    if good and not same and k=='请求' and row['actions']==[['承诺',obj]]:
        ask=patterns.directed(a,WHEN)
        own=patterns.responsibility(b,WHEN)
        if ask and own and ask[:2]==own[:2] and (not own[2] or ask[2]==own[2]):
            row.update(context_mid=prev['mid'],basis='答句重述同一动作和物件')
        return
    ownership = acceptance(b,obj)
    volunteer = '谁' in a
    linked = patterns.linked_reply(b,obj,WHEN) if k=='请求' and not same and good else None
    if linked:
        row.update(actions=linked,basis='单项请求，分步承接',context_mid=prev['mid'],bundle=row['mid'])
        return
    addressed=(good and not same and delta<=120 and k=='请求' and prev.get('open_request')
               and (b in ('成','没问题','好嘞') or (b in ('好','行') and re.fullmatch(V+N,obj)))
               and patterns.single_item_request(a))
    if prev.get('open_request') and not (good and (ownership or addressed)):
        return
    if (not same and k=='请求' and obj not in ('见面','碰面')
            and (ownership or (good and not volunteer and re.fullmatch(ANSWER,b)))):
        row['basis'] = '明确承担' if ownership else '指明接手人的单项应答' if addressed else '已对账的单项应答'
        row['actions'] = [['承诺',obj]]
        row['context_mid'] = prev['mid']
    elif good and same and delta<=120 and k=='核对' and re.fullmatch(TIME+r'我'+TIME+r'(?:负责|一定|会|来|给你|帮你)'+TIME,a):
        act = verb_object(b.removeprefix('给你'))
        if act and '给我' not in b and '接我' not in b:
            row['actions'] = [['承诺',act]]
            row['context_mid'] = prev['mid']
            prev['actions'] = [['事件','下一条补全动作']]


def neighbours(rows,index):
    row=rows[index]
    return [x for x in rows[max(index-1,0):index+2]
            if not x['flags'] and abs(seconds(row,x))<=600]


def eligible(row):
    return not row['flags'] and not row['annotated'] and any(
        x[0] in STATUS_REVIEW or x[0] in ('核对','条件','意愿','短答','抵达','进展','请求','收件') or
        (x[0]=='承诺' and '物件_' in x[1]) or not x[1] or x[1].endswith('*') for x in row['actions'])


PAST = r'(?:原来|原先|原本|本来|当初|当时|那时|那时候|之前|过去|曾经|以前|起初|最初)'
ERA = '(?:'+PAST+'|现在|后来|如今|一直|目前|而今|这次)'
FIRST = '(?:('+ERA+')我|我('+ERA+')?)'
SUBJECT = r'[\u4e00-\u9fff]{2,16}'
SCOPE = r'(?:周末|平日|工作日|节假日|白天|晚上|上午|下午|小组内|试行期|临时|短期|必要时|特殊情况)'


def opaque(chat,topic,labels=None):
    key='主题_'+digest(encode([chat,topic]))[:12]
    if labels is not None:
        labels[key]=topic
    return key


def open_stance(text,chat,labels=None):
    # No double negation, implied consent or unconstrained fuzzy topic merges.
    s=text.rstrip('。！!')
    lead=FIRST+r'(?:觉得|以为|认为|发现|感觉|主张|看好)?'
    m=re.fullmatch(lead+r'(改为|改成|改口|转而|不再)?(支持|赞成|赞同|反对|不支持|不赞成|不赞同)('+SUBJECT+r')',s)
    if m:
        era=m[1] or m[2] or ''
        if m[3]=='不再' and m[4] not in ('支持','赞成','赞同'):
            return
        topic=m[5]
        against=m[3]=='不再' or m[4] not in ('支持','赞成','赞同')
        kind='修正' if m[3] else '观点'
    else:
        m=re.fullmatch(FIRST+r'(?:觉得|以为|认为|发现|感觉)('+SUBJECT+r'?)(?:很|更|比较|挺|确实)?'
                       r'(有效|有用|可行|靠谱|适合|合适|好|不错|无效|没用|不可行|不靠谱|不合适|不好|效果差|不适合|没有用)',s)
        if not m:
            return
        topic=m[3]
        era=m[1] or m[2] or ''
        against=m[4] not in ('有效','有用','可行','靠谱','适合','合适','好','不错')
        kind='观点'
    if re.search(r'他|她|你|我|谁|不|没|想|可能|未|只|仅|条件|除非|说|希望|是否|应该|有时|如果|才|要是|吗|呢|吧|那|这|或者|以及|支持|反对|赞成|的话|开玩笑|或许|大概|也许|好像|似乎|并非|还是|难道|觉得|认为|一定|可以|并且|更好|并$',topic):
        return
    return [kind,topic if re.fullmatch(VIEW,topic) else opaque(chat,topic,labels),era,'反例' if against else '支持']


def narrowing(text,chat,labels=None):
    m=re.fullmatch(FIRST+r'(?:(?:只|仅)(?:支持|赞成|赞同)('+SCOPE+r')|(?:只|仅)(?:在|限于)?('+SCOPE+r')(?:才)?(?:支持|赞成|赞同))('+SUBJECT+r')[。！!]?',text)
    if m:
        topic=m[5]
        return (topic if re.fullmatch(VIEW,topic) else opaque(chat,topic,labels)),m[3] or m[4]


def intent_evidence(text,chat,labels=None):
    s=text.rstrip('。！!')
    past=re.fullmatch(r'(?:'+PAST+r'我|我'+PAST+r')(?:只是|只|也)?(不想|不愿意|没打算|想|想要|打算|计划|愿意|考虑)(?:先)?('+SUBJECT+')',s)
    conditional=re.fullmatch(r'(?:如果|要是|假如|只要)([\u4e00-\u9fff]{2,10})[，,]我(?:才|就)?(想|愿意|打算|计划|不愿意|不想)('+SUBJECT+')',s)
    m=past or conditional
    if not m or re.search(r'他|她|咱们|他们|问我|别人|听说|比如|我说|你说|开玩笑|举例|可能|如果有空再|还是|难道|只有|其实没|嘛$|吗$|么$|吧$|呢$',s):
        return
    predicate,subject=m.groups()[-2:]
    if re.search(r'如果|并且|要是|说|联系|不再|别|反悔|取消|不要|希望|是否|才怪|还没|不愿|不想|没打算|能否|是不是|或者|试试看',subject):
        return
    subject=re.sub(r'^(?:和你|跟你|与你|一起|再|先去|去)(?=..)', '',subject)
    label=target(subject) if re.fullmatch(WILL,subject) else verb_object(subject) or opaque(chat,subject,labels)
    return ([['条件',label]] if conditional else [])+[
        ['意愿',label,'当时意向' if past else '条件下表述','反例' if predicate.startswith(('不','没')) else '事实']]


def reply_scope(text):
    # The utterance describes a possible exception. It is never a send instruction.
    dated=re.fullmatch('(?:仅限|只限|只准|仅允许|只允许|只能)('+WHEN+r')(前|之前|以内)?(?:你)?(?:回复?|答复|回答)(?:我)?(一句|一次|一条)((?:是否|有没有|是不是)?(?:已经|已)?(?:完成|办好|办完|办妥|收到|送达|发出|寄出))',text)
    if dated:
        content=('收件情况' if '收到' in dated[4] else '送达情况' if '送达' in dated[4] else
                 '发出情况' if re.search('发出|寄出',dated[4]) else '办理结果')
        return '原句限'+dated[1]+(dated[2] or '')+'，'+dated[3]+'，内容限'+content+'。不外推其他时段。'
    m=re.fullmatch(r'(?:仅|就)?(?:本次|这次|这一次)(?:只允许|仅允许|仅可|只准|只许|只可|可以|允许|只能)'
                   r'(?:你)?(?:回复?|答复|回答)(?:我)?(一句|一次|一条)?'
                   r'((?:是否|有没有|是不是)?(?:已|已经)?(?:办好|办妥|办完|完成|处理完|收到|送达|寄出|发出)(?:了)?(?:没有|与否)?)[。！!]?',text)
    if not m or not (m[1] or re.search('是否|有没有|是不是|没有|与否',m[2])):
        return
    content=('收件情况' if '收到' in m[2] else '送达情况' if '送达' in m[2] else
             '发出情况' if re.search('寄出|发出',m[2]) else '办理结果')
    return '仅本次，'+(m[1] or '次数待核')+'，内容限'+content+'。具体事项、收件人及截止时间未明。'


def review_hint(rows,index,texts):
    """Keep handles only. Ordinary acknowledgments without an ask are not a queue."""
    row=rows[index]
    if not eligible(row) or row.get('prompt_only'):
        return
    if row.get('reply_only'):
        return dict(reason=clarify_turn.REPLY_LIMIT,window=[x['mid'] for x in neighbours(rows,index)],
                    prompt_mid=row['context_mid'],reply_only=True)
    if row.get('role_reply'):
        return dict(reason=patterns.LIMIT,window=[x['mid'] for x in neighbours(rows,index)],
                    prompt_mid=row['context_mid'],step_count=row['role_reply'])
    kinds={a[0] for a in row['actions']}
    if '承诺' in kinds and row.get('check_item'):
        return dict(reason='已有动作，核脱敏物件、同义词与去向，不重复计入任务。',window=[x['mid'] for x in neighbours(rows,index)])
    if not kinds.intersection(('核对','短答','意愿','条件')+STATUS_REVIEW):
        return
    window=neighbours(rows,index)
    text=texts[row['sources'][0][0]]
    prev=rows[index-1] if index else None
    reply=(prev and prev in window and prev['who']!=row['who']
           and any(a[0]=='请求' for a in prev['actions']))
    if kinds.intersection(STATUS_REVIEW):
        reason='后续更正或结果冲突，核对原说法及新证据，不能据此确认收件。'
    elif any(a[1] in (UNDECIDED,TIMING) for a in row['actions']):
        reason='核接手人及原动作。仅时间待定不否定已明确承担的动作。'
    elif any(a[1]==LIMIT_ONCE for a in row['actions']):
        parts=[s.strip() for s in re.split('[。！!；;，,]',text) if s.strip()]
        details=[reply_scope(s) for s in parts if SINGLE_REPLY.search(s)]
        scope=details[0] if len(details)==1 and all(SINGLE_REPLY.search(t) or
              any(p.fullmatch(t) for p in LOCAL_NO.values()) or re.fullmatch(DIRECT_STOP,t) for t in parts) else None
        reason=(scope or '')+'只核本次例外的对象、内容和期限，既有限制保留，未获代发授权。'
    elif any(a[1]=='询问自行办理' for a in row['actions']):
        reason='发问人说自己办理，核实实际执行情况。短答不能证明答复人接手、授权或已办。'
    elif any(a[1]==LIMIT_DOUBT for a in row['actions']):
        reason='联系要求的语气或条件待核，不据此放行。'
    elif any(a[1]==LIMIT_CHECK for a in row['actions']):
        local = [a[1] for a in row['actions'] if a[0]=='关系' and a[1] in LOCAL]
        reason=('、'.join(local) if local else LIMIT_CHECK)+'。核原句的对象、时间和适用事项，不能推断其他联系许可。'
    elif any(a[1]=='观点主题待核' for a in row['actions']):
        reason='回查观点原句，核同人、同一主题及前后适用范围。'
    elif any(a[1]=='观点范围变化待核' for a in row['actions']):
        reason=row.get('basis','')+'。核前后适用条件和例外，未认定观点反转。' if row.get('basis') else '核前后适用条件和例外，未认定观点反转。'
    elif any(a[1]=='工具指代待核' for a in row['actions']):
        reason='上文工具或任务分工不明'
    elif reply and '短答' in kinds and prev.get('open_request'):
        reason='单项请求，先核短答是否承担及对应物件。'
    elif reply and re.search(r'我尽量|我试试|不一定|想办法|我争取|看情况',text):
        reason='只见尝试意向，核是否接手上句的具体动作，不确认结果。'
    elif '意愿' in kinds and any(a[0]=='意愿' and len(a)>2 and a[2] in ('当时意向','条件下表述') for a in row['actions']):
        reason='只见当时或条件下的意向，核适用时间、前提、后续行动与反例，不能视为承诺或许可。'
    elif reply and ('短答' in kinds or re.search(r'我来|帮你|我去|可以|我会|没问题|尽量|包了|交给我|别算我|没定|顾不上|不保证',text)):
        reason=('单项请求，核短答是否承担该动作及对应物件。'
                if prev.get('open_request') else '答复范围或承担程度待核')
    elif ('短答' in kinds and prev and prev in window and prev['who']!=row['who']
          and re.fullmatch(r'(?:你)?(?:能不能|能否|可以|能|方便)(?:帮我|替我|给我)(?:去|来)?'
                           +patterns.VERB+patterns.NP+r'(?:吗|嘛|行吗|好吗)?[？?]?',
                           texts[prev['sources'][0][0]])):
        reason='上句有单项请求，先核短答是否承担、具体物件和动作。'
    elif '短答' in kinds and re.search(RESOLVE,text):
        reason='尚未找到唯一对应请求'
    elif '核对' in kinds and (re.search(CUE,text) or target(text) or
                               re.search(r'改期|撤销|取消|答应|保证|搞定|已交|已办|发了|未解除|代问',text)):
        reason='动作、对象或前提待核'
    elif ('条件' in kinds or '意愿' in kinds) and (re.search(CUE,text) or target(text)):
        reason='只见条件或意向，核后续'
    else:
        return
    return dict(reason=reason,window=[x['mid'] for x in window])


def packet(rows,index,texts,token,scope,read_only=False):
    """Return only the target and immediate eligible neighbours within ten minutes."""
    row = rows[index]
    if row['flags'] or token not in texts or (not read_only and not eligible(row)):
        raise ValueError('not eligible')
    window = []
    # A resolved source can be reread alone. Only an uncertain turn
    # needs neighbouring text. Never expand past blocked or missing rows.
    for x in ([row] if read_only and not row.get('review_hint') else neighbours(rows,index)):
        key = token if x is row else x['sources'][0][0]
        s = texts[key]
        window.append(dict(mid=x['mid'],token=key,who=x['who'],time=x['time'],
                           excerpt=s[:120], clipped=len(s)>120,
                           fingerprint=digest(encode(s))))
    core = dict(scope=scope,chat=row['chat'],target=token,window=window,
                complete=row.get('complete',False),queued=bool(row.get('review_hint')))
    if row.get('reply_only'):
        core.update(prompt_mid=row['context_mid'],reply_only=True,limit=clarify_turn.REPLY_LIMIT)
    if row.get('role_reply'):
        core.update(prompt_mid=row['context_mid'],step_count=row['role_reply'],limit=patterns.LIMIT)
    core['proof']=digest(encode(core))
    if core['queued']:
        core.update(clarify_turn.sheet(core))
    return core


def practice(text,chat,topics):
    # Match a previously expressed topic literally. A practice is not a
    # belief change and has no effect on any task or consent flag.
    m=re.fullmatch(r'(?:这次|后来|最终|最后|实际|实际上)?我(?:这次|后来|最终|最后|实际|实际上)?'
                   r'(?:还是|却|并)?(采用了|用了|实行了|选择了|执行了|没有采用|没采用|没有用|没用|未执行|没有执行|没执行)'
                   r'('+SUBJECT+r')[。！!]?',text)
    if not m:
        return
    topic=m[2] if re.fullmatch(VIEW,m[2]) else opaque(chat,m[2])
    if topic in topics:
        return ['行动',topic,'执行自述','事实' if m[1].endswith('了') else '反例']


def followup_clues(text):
    """Return bounded evidence selectors, never a new obligation or a raw quotation."""
    s=text.strip().rstrip('。！! ')
    if (not s or len(s)>120 or re.search(REPORT+'|'+HEDGE,s) or
            re.search(r'[?？]|如果|要是|假如|除非|的话|能否|是否|例句|只是说|也许|不一定|开玩笑|还是算了|听他|他说|转达|并非|并不是|才怪|本来|以前|当时|我说|他说|没说|打算',s)):
        return []
    # One explicit conditional hold, never a new assignment or a cancellation.
    hold=re.fullmatch(r'(?:先)?等我(?:确定|确认|通知|定下来)(?:以后|后)?再(?:去)?(?:取|拿)('+N+
                      r')?[，,](?:你)?先(?:别|不要|不用)(?:去|跑|去取|去拿)了?',s)
    if hold:
        return [('等确认再取',hold[1] or '')]
    if re.search(COND,s):
        return []
    assignment=r'我(?:刚刚|刚|已经|已)?(?:让|安排|叫|请)(?:别人|同事|朋友|其他人)(?:去)?(?:拿|取|领取)'
    handoff=re.fullmatch(r'(?:('+N+r')'+assignment+r'|'+assignment+'('+N+r'))了?[，,](?:你)?(?:就)?(?:不用|不必|别)(?:再)?(?:跑|去|过来)(?:这?一趟)?了?',s)
    if handoff:
        return [('另有人接手',canon('',handoff[1] or handoff[2]))]
    if re.fullmatch(r'(?:我)?收到[啊啦哈]?',s):
        return []
    rx=r'(?:我)?(?:这次|这回)?(?:还|仍然|目前|刚才|刚刚|刚|已经|已)?(未|没(?:有)?)?收到(?:了)?('+N+r')?了?[啊啦呢]?'
    receipt=re.fullmatch(rx,s)
    if receipt:
        return [('未收件' if receipt[1] else '收件',canon('',receipt[2] or ''))]
    receipt=re.fullmatch(r'('+N+r')(?:我)?(?:还|仍然|已经|已)?(未|没(?:有)?)?收到(?:了|呢)?',s)
    if receipt:
        return [('未收件' if receipt[2] else '收件',canon('',receipt[1]))]
    # Only an actual version correction. An intentional request for an old
    # version, a third party's mistake, and a mere mention of a draft differ.
    version=re.fullmatch(r'(?:(?:我)?(?:才看到|刚看到|才发现|刚发现|发错了|传错了|更正一下)[，,])?'
        r'(我|你)?(?:刚刚|刚才|刚|之前)?(?:发|传|发送)(?:过来|过去|给你|给我|来|出|去|了)?'
        r'(?:的是|的是个|的|成|的是那份|错成)(?:附件里的)?(?:旧版的?|旧的?|老版的?|老的?)('+N+r'|稿子?|版本?)'
        r'(?:了)?(?:[，,](?:新版|新的|新版本)(?:我)?(?:还|仍)?(?:未|没(?:有)?)收到(?:呢)?)?',s)
    if version:
        actor=version[1]
        if ('给我' in s and actor!='你') or ('给你' in s and actor=='你'):
            return []
        reason='旧版未收新版' if actor=='你' and s.endswith(('收到','收到呢')) else '旧版存疑'
        return [(reason,canon('',version[2]) if re.fullmatch(N,version[2]) else '',actor or '')]
    # A single, directed clause governs only this callback. A different
    # clause can still maintain a separate obligation.
    parts=re.split(r'[，,。；;]',s)
    # Allow two independent, fully parsed clauses. Never split a condition,
    # a quote, a vague subject or two contradictory versions of one action.
    if len(parts)==2 and all(parts):
        pair=[followup_clues(t) for t in parts]
        if all(len(items)==1 for items in pair):
            clues=[items[0] for items in pair]
            if (any(c[0] in ('免回本次电话','暂缓回电','仍提回电') for c in clues)
                    and any(c[0] in ('收件','未收件') or (c[0].startswith('旧版') and c[2]=='你')
                            for c in clues)):
                return clues
    if (len(parts)>3 or any(re.search(r'说|撤回|取消刚才|忘掉|别当真|那句话|不算|不对|才怪|只要|转述|提过|提到|举例|让你|告诉|改口|改成|要求你|叫你|问|别人|同事|第三方|他|她|还是要打|照打|仍要打',x) for x in parts)):
        return []
    for t in parts:
        m=re.fullmatch(r'(?:你)?(?:这次|这个)?(?:回电|电话)(?:就)?(先|暂时)?(?:不用|别|不要|不必)(?:再)?(?:给我)?(?:打|回|回拨)(?:过来)?了?',t)
        short=re.fullmatch(r'(?:你)?(暂时|先)(?:别|不用|不要)(?:再)?给我(?:回|打)(?:电话)?了?',t)
        if m or (short and ('电话' in t or re.search('不方便接电话|不能接电话',s))):
            if any(re.search(r'电话|回电|来电|打过来|再打|再回|照常回|仍然要回|算了|照旧回',q) and
                   not re.fullmatch(r'我(?:现在)?(?:不方便|不能)接电话',q) for q in parts if q!=t):
                return []
            return [('暂缓回电' if short or m[1] or re.search('开会|暂时|不方便|现在|今天',s) else '免回本次电话','')]
    # Repeating a request is supporting evidence, never consent or a new task.
    if any(re.fullmatch(r'电话(?:还是|仍然)?(?:要|得)回的?|(?:你)?(?:只|就)?回个电话(?:就行|就好)|你按原计划打过来',t) for t in parts):
        return [('仍提回电','')]
    return []


def connect(monthly, texts, p, scope, unplaced, focus=None,labels=None):
    streams = defaultdict(list)
    coverage,usable = {},{}
    for month,batch in monthly.items():
        c = batch['coverage']
        usable[month] = c['status'] in ('已对账','未知') and not (unplaced or c['errors'])
        coverage[month] = c['status']=='已对账' and usable[month]
        for row in batch['rows']:
            streams[row['chat']].append(row)
    scope = digest(encode([scope,p['period'],p.get('coverage',{})]))
    overrides = p.get('corrections',{})
    if not isinstance(overrides,dict):
        raise ValueError('corrections')
    used = set()
    requested = None
    for rows in streams.values():
        seen=defaultdict(set)
        prev = None
        before = ''
        for i,row in enumerate(rows):
            text = texts.get(row['sources'][0][0],'')
            if not row['annotated'] and not row['flags']:
                if len(text)<=100 and not re.search(REPORT,text) and not any(a[0] not in ('核对','条件','意愿') for a in row['actions']):
                    intent=intent_evidence(text,row['chat'],labels)
                    if intent:
                        row['actions']=intent
                    stance=open_stance(text,row['chat'],labels)
                    if stance:
                        row['actions']=[stance,['核对','观点主题待核']]
                if re.fullmatch(r'我自己(?:去|来)?'+patterns.VERB+patterns.NP+r'(?:行吗|好吗|可以吗)[？?]?',text):
                    row['actions']=[['核对','询问自行办理']]
                parsed = patterns.recognize(text,row['chat'],N,WHEN,PLACE,labels) if len(text)<=100 and not re.search(REPORT,text) else None
                if parsed and parsed[0][0]=='承诺' and patterns.standing(text):
                    parsed=[['分工',parsed[0][1]]]
                if parsed and not any(x[1] in (LIMIT_CHECK,LIMIT_ONCE,LIMIT_DOUBT,UNDECIDED,TIMING,'询问自行办理','观点主题待核') or x[0] in STATUS_REVIEW or x[0] in ('关系','承诺','已办','取消','改期','行动') for x in row['actions']):
                    row['actions'] = parsed
                    if len(parsed)>1 and all(item[0]=='承诺' for item in parsed):
                        row.update(bundle=row['mid'],basis='同一物件，分别核对步骤')
                    elif parsed[0][0]=='承诺' and '物件_' in parsed[0][1]:
                        row['basis']='明确承担，按原句核对物件'
                        row['check_item']=True
                    if parsed[0][0]=='请求':
                        row['open_request']=True
                if len(text)<=64 and not re.search(REPORT,text) and all(a[0] in ('核对','事件') for a in row['actions']):
                    fact=practice(text,row['chat'],seen[row['who']])
                    if fact:
                        row['actions']=[fact]
            good = coverage[row['time'][:7]] and (not prev or coverage[prev['time'][:7]])
            previous_ask = (i>=2 and rows[i-2]['who']==prev['who'] and seconds(rows[i-2],prev)<=600
                            and (any(a[0]=='请求' for a in rows[i-2]['actions']) or
                                 re.search(r'能帮我|帮忙|麻烦你|可否|能否|替我|谁来|请你|能不能|方便帮',
                                           texts.get(rows[i-2]['sources'][0][0],''))))
            ambiguous = (previous_ask or (i>=2 and seconds(rows[i-2],prev)==0) or
                         (i+1<len(rows) and seconds(row,rows[i+1])==0))
            strong_ok = (not ambiguous and prev and usable[row['time'][:7]]
                         and usable[prev['time'][:7]] and
                         (good or seconds(prev,row)<=120))
            if ('它' in text and not row['annotated'] and any(
                    a[:2]==['修正','整稿交给工具'] for a in row['actions'])):
                if not (prev and good and not ambiguous and prev['who']==row['who']
                        and not prev['flags'] and 0<seconds(prev,row)<=45*86400
                        and any(a[:2]==['观点','整稿交给工具'] for a in prev['actions'])):
                    row['actions']=[['核对','工具指代待核'] if a[0]=='修正' else a for a in row['actions']]
                else:
                    row['context_mid']=prev['mid']
            pair_actions(prev,row,before,text,good and not ambiguous,strong_ok,('承诺','已办','取消','改期','否认','搁置','未办'))
            if (prev and not row['annotated'] and not row['flags'] and not prev['flags'] and
                    prev['who']!=row['who'] and 0<seconds(prev,row)<=600 and
                    patterns.standing(before) and (patterns.role_prompt(before) or
                    any(a[0]=='请求' for a in prev['actions'])) and not re.match(patterns.SPECIFIC,text)):
                row['actions']=[['分工',a[1]] if a[0]=='承诺' else a for a in row['actions']]
            if not row['annotated'] and not row['flags']:
                if (prev and not prev['flags'] and not prev['annotated'] and not ambiguous and
                        prev['who']!=row['who'] and 0<seconds(prev,row)<=600 and
                        clarify_turn.response_to_check(before,text) and
                        all(a[0] in ('短答','核对','意愿','承诺') for a in row['actions'])):
                    prev['prompt_only']=True
                    row.update(context_mid=prev['mid'],reply_only=True,actions=[['核对','答应回话，核查结果未知']])
                    row.pop('basis',None)
                if (prev and good and not ambiguous and not prev['flags'] and prev['who']==row['who']
                        and 0<seconds(prev,row)<=600 and not re.search(REPORT,text)
                        and any(a[0]=='观点' for a in prev['actions'])
                        and re.search(r'只(?:有|限|赞同|接受|考虑|在|让)|仅限|除了',text)
                        and not any(a[0] in ('观点','修正','关系') for a in row['actions'])):
                    row['actions']=row['actions']+[['核对','观点范围变化待核']]
                    row['context_mid']=prev['mid']
                narrow=narrowing(text,row['chat'],labels) if len(text)<=80 else None
                if narrow and not any(a[0] in ('关系','承诺') for a in row['actions']):
                    row['actions']=[['核对','观点范围变化待核']]
                    if (prev and good and not ambiguous and not prev['flags'] and not prev['annotated']
                            and prev['who']==row['who'] and 0<seconds(prev,row)<=45*86400 and
                            any(a[:2]==['观点',narrow[0]] and a[-1]=='支持' for a in prev['actions'])):
                        row['actions'].insert(0,['修正',narrow[0],'限定范围','事实'])
                        row['basis']='适用范围收窄至'+narrow[1]+'，未见全面否定'
                        row['context_mid']=prev['mid']
                parts=patterns.role_parts(text)
                if (parts and prev and not prev['flags'] and not prev['annotated'] and
                        not ambiguous and prev['who']!=row['who'] and 0<seconds(prev,row)<=600 and
                        patterns.role_prompt(before) and eligible(row) and
                        not any(a[0] in ('承诺','关系','取消','改期') for a in prev['actions'])):
                    prev['prompt_only']=True
                    row.update(context_mid=prev['mid'],role_reply=len(parts))
                if len(row['actions'])==1 and row['actions'][0][0] in ('承诺','改期','请求'):
                    slots = re.findall(WHEN,text)
                    if len(slots)==1:
                        row['slot'] = slots[0]
                    elif not slots and row.get('context_mid') and prev.get('slot'):
                        row['slot'] = prev['slot']
                row['owner_only'] = bool(re.search(r'(?:^|[，,。])(?:我(?!们)|'+N+r'我)(?:这次|先)?(?:不|改|取消|撤销|暂缓|推迟|挪到)',text))
                row['recipient_only'] = bool(re.search('(?:^|[，,。])你(?:不|别|先别)',text))
                if prev and not prev['flags'] and 0<seconds(prev,row)<=86400:
                    row['adjacent_mid'] = prev['mid']
                row['short_safe'] = bool(good and not ambiguous and prev and not prev['flags'] and 0<seconds(prev,row)<=600
                                         and any(a[0] in ('承诺','进展','抵达','改期','未办','步骤') for a in prev['actions']))
            if (prev and prev['who']==row['who'] and not prev['flags'] and not row['flags']
                    and not prev['annotated'] and not row['annotated'] and 0<seconds(prev,row)<=120
                    and good and not ambiguous and len(prev['actions'])==1):
                scope_change=qualification(text,prev['actions'])
                if scope_change:
                    prev['actions']=qualify(prev['actions'],scope_change)
                    prev['qualifier_mid']=row['mid']
                    row['actions']=[['核对',scope_change]]
                    row['context_mid']=prev['mid']
            if (len(row['actions'])==2 and row['actions'][0][0] in ('已办','未办')
                    and row['actions'][1][0] in STATUS_REVIEW
                    and len(re.split('[。！!；;，,]',text.strip(' 。！!')))==2):
                row['correction_mid']=row['mid']
            # Keep both claims. Bind an elliptical failure to the actual result
            # row, never to whichever older task happens to be open.
            if (prev and not prev['flags'] and not row['flags'] and not row['annotated']
                    and row['who']==prev['who'] and good and not ambiguous
                    and 0<seconds(prev,row)<=120 and len(prev['actions'])==1
                    and prev['actions'][0][0] in ('已办','步骤','未办','结果存疑')
                    and any(a[0] in STATUS_REVIEW+('未办',) and (not a[1] or a[1].endswith('*')) for a in row['actions'])
                    and not re.search(r'[。！!；;，,].+',before.strip('。！! '))
                    and (split_retry(text) or not re.search(r'[。！!；;，,].+',re.sub(r'^(?:不对|更正一下|更正|(?:我)?(?:刚才)?说错了)[，,。]','',text.strip('。！! '))))):
                row['actions']=[['否定结果',a[1]] if a[0]=='未办' and a[1].endswith('*') else a
                                for a in row['actions']]
                row['correction_mid']=row['context_mid']=prev['mid']
            if (prev and row['who']==prev['who'] and not prev['annotated'] and
                    not any(a[0] in STATUS_REVIEW for a in row['actions'])
                    and not row['flags'] and 0<seconds(prev,row)<=120 and
                    not before.endswith(('。','！','!','？','?')) and
                    re.fullmatch(r'(?:但|不过|只是)?(?:才怪呢?|举例而已|说笑的|不一定|我尽量|看情况|如果有空|如果可以|有空的话|不保证|开玩笑的|说着玩的|还没确定|没成功|撤销失败|被驳回)[。！!]?',text)):
                prev['actions'] = [['核对','下一句限定或否定'] if a[0] in ('承诺','取消','已办','改期') else a for a in prev['actions']]
                prev['context_mid'] = row['mid']
                prev.pop('basis',None)
            if not row['flags']:
                seen[row['who']].update(a[1] for a in row['actions'] if a[0] in ('观点','修正','意愿'))
            if not row['flags'] and not row['annotated'] and text:
                # A split quotation or condition cannot withdraw a real obligation.
                qualified=(prev and prev['who']==row['who'] and 0<=seconds(prev,row)<=180
                           and not before.endswith(('。','！','!','？','?'))
                           and re.search(REPORT+'|'+COND+r'|说[：:]?$',before))
                checks=[] if qualified else followup_clues(text)
                if checks:
                    row['checks']=[list(x) for x in checks]
                    if checks[0][0] in ('免回本次电话','暂缓回电'):
                        request=re.search(r'[，,。；;](?:只)?(?:请|麻烦)(?:你)?(?:补发|再发|补)(?:一下)?('+N+r')新版[。！!]?$',text)
                        if request:
                            row['requested_version']=canon('发',request[1])
                    row['ordered']=not ((prev and prev['time']==row['time']) or
                                         (i+1<len(rows) and rows[i+1]['time']==row['time']))
                    if (good and row['ordered'] and prev and not prev['flags'] and not prev['annotated']
                            and 0<seconds(prev,row)<=600 and not (i>=2 and rows[i-2]['time']==prev['time'])):
                        row['reply_to']=prev['mid']
                        row['sole_result']=(sum(a[0]=='已办' for a in prev['actions'])==1 and
                                            not any(a[0] in ('承诺','未办','步骤','请求','核对','意愿') for a in prev['actions']))
            prev,before = row,text
        # Validate corrections only after following turns have qualified earlier claims.
        for i,row in enumerate(rows):
            hint=review_hint(rows,i,texts)
            if hint:
                row['review_hint']=hint
                nearby=rows[max(0,i-1):i+2]
                row['complete']=all(coverage[x['time'][:7]] and not x['flags']
                                    and (x is row or seconds(row,x)!=0) for x in nearby
                                    if abs(seconds(row,x))<=600)
            for token,_ in row['sources']:
                if token==focus or (labels is not None and row['mid']==focus and token==row['sources'][0][0]):
                    if requested is not None:
                        raise ValueError('nonunique source')
                    requested = packet(rows,i,texts,token,scope,read_only=labels is not None)
                if token not in overrides:
                    continue
                try:
                    if token in used or 'proposal' in row:
                        raise ValueError('duplicate')
                    used.add(token)
                    context = packet(rows,i,texts,token,scope)
                    patch = overrides[token]
                    if set(patch) not in ({'proof','refs','notes'},{'proof','refs','answers'}) or patch['proof']!=context['proof']:
                        raise ValueError('stale')
                    refs = patch['refs']
                    allowed = {x['token']:x for x in context['window'] if not x['clipped']}
                    if not isinstance(refs,list) or token not in refs or len(set(refs))!=len(refs) or not set(refs)<=set(allowed):
                        raise ValueError('source')
                    # Suggestions live alongside facts. They can never close a task,
                    # qualify a trend, create consent, or override a refusal.
                    if 'answers' in patch:
                        if not hint:
                            raise ValueError('not queued')
                        notes=clarify_turn.validate(context,patch['answers'],refs,coverage[row['time'][:7]])
                        row['assessment']=patch['answers']
                    else:
                        notes = patch['notes']
                        if (row.get('role_reply') or row.get('prompt_only')) and any(n[0]=='承诺' for n in notes):
                            raise ValueError('use scoped review')
                    if not isinstance(notes,list) or not 1<=len(notes)<=4:
                        raise ValueError('notes')
                    for kind,subject,event,side in notes:
                        if (kind not in ['承诺','取消','改期','搁置','否认','未办','已办','观点','修正','条件','行动','意愿','进展','待核']
                            or not re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9_-]{1,16}',subject)
                            or not re.fullmatch(r'[A-Za-z0-9_-]{1,16}',event)
                            or side not in ('事实','支持','反例')):
                            raise ValueError('label')
                    if any(a[1] in (LIMIT_CHECK,LIMIT_ONCE,LIMIT_DOUBT,UNDECIDED,'询问自行办理','观点主题待核') or a[0] in STATUS_REVIEW for a in row['actions']) and any(n[0]=='承诺' for n in notes):
                        raise ValueError('scope requires review')
                    if 'answers' not in patch:
                        clarify_turn.legacy(context,notes,refs,coverage[row['time'][:7]])
                    row['proposal'] = dict(notes=notes,refs=[allowed[t]['mid'] for t in refs])
                except (ValueError,TypeError,KeyError,IndexError) as exc:
                    if not isinstance(overrides[token],dict) or 'answers' not in overrides[token]:
                        raise
                    reason={'stale':'按当前范围重新取语境。','source':'核对相邻来源及截断。',
                            'not queued':'目标不在本次复核队列。','not eligible':'该消息无法复核。',
                            'duplicate':'同一消息不得重复作答。','scope requires review':'有限制或反证，保留待核。'}
                    raise clarify_turn.AnswerError(clarify_turn.ordinal(overrides,token),
                        reason.get(str(exc),'核对角色、引用、动作与物件、后文反证和步骤范围。')) from None
    for missing,answer in overrides.items():
        if missing not in used and isinstance(answer,dict) and 'answers' in answer:
            raise clarify_turn.AnswerError(clarify_turn.ordinal(overrides,missing),'来源超出本次范围。')
    if set(overrides)!=used or (focus and requested is None):
        raise ValueError('out of scope')
    return requested


def compare(timeline):
    """Contrast statements, not inferred beliefs, consent or intentions."""
    groups = defaultdict(list)
    for x in timeline:
        k = x['kind']
        if k in ('观点','修正','认知','意愿','条件','行动','关系'):
            axis = '看法' if k in ('观点','修正','认知') else '意愿与行动'
            groups[x['chat'],x['who'],axis,x['subject']].append(x)
    for (chat,who,axis,subject),items in groups.items():
        kinds = defaultdict(list)
        for x in items:
            kinds[x['kind']].append(x['mid'])
        against = [x['mid'] for x in items if x['side']=='反例']
        supports = [x['mid'] for x in items if x['side']=='支持']
        contrast = any(a!=b for a in supports for b in against)
        if axis=='意愿与行动':
            # Compare direct statements only. No inference of permission or a current intention.
            contrast |= any(x['kind']=='意愿' and x['side']=='事实' and not x.get('event')
                            and any(y!=x['mid'] for y in against) for x in items)
        if axis=='看法':
            if subject.startswith('主题_'):
                contrast=bool(supports and against and len({a['time'] for a in items})>1)
            status = ('前后有不同表述，核对条件和反例，实际变化待核' if contrast else
                      '保留修正自述，缺少独立对照' if kinds.get('修正') else '没有足够的独立对照')
        else:
            status = ('前后表述不同，保留拒绝，当前意愿未知，不推断同意' if contrast
                      else '只列各自表述，当前意愿及条件是否满足未知，不推断同意')
        yield dict(chat=chat,who=who,axis=axis,subject=subject,by_kind=dict(kinds),
                   against=against,supports=supports,contrast=contrast,status=status)
