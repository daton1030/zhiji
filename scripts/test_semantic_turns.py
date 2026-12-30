"""Synthetic only. Run from skill root with python3 -B scripts/test_semantic_turns.py."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import re

from test_review_wechat import msg, clean, load, command, POLICY, USER, HERE
import review_wechat as rw

P = dict(POLICY,period='2026-01',coverage={'2026-01':dict(status='已对账')})
PEER = 'person-A'


def lines(*texts):
    return [msg('m'+str(i),s.lstrip('>'),PEER if s.startswith('>') else USER,
                when='01-07 11:%02d'%i) for i,s in enumerate(texts)]


def states(d):
    return [(t['subject'],t['state']) for t in d['tasks']]


def assess(doc,p=P,old=None):
    batch,cache,_,err=rw.extract(doc,p,old)
    return rw._rule_hypotheses(batch,p,err),cache


def token(doc,i):
    return doc['messages'][i]['sources'][0]['token']


class Turns(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.run_id=0

    def source(self,rows):
        self.run_id+=1
        self.path=clean(self.root,rows,'input'+str(self.run_id))
        return rw.read(self.path,True)

    def example(self,*texts):
        return assess(self.source(lines(*texts)))[0]

    def test_receipt_guards(self):
        prefix=('我会发清单。','清单已发。')
        for tail in [('没收到。',),('>报价单还没收到。',),('>收到。',),('>他说收到了。',),('>会场到了。','>收到了。'),
                     ('>我发的是旧清单。',),('>你发的是旧文件。',),('如果我发的是旧稿。',),('>你发的是旧稿吗？',)]:
            d=self.example(*prefix,*tail)
            self.assertEqual([x['kind'] for x in d['tasks'][0]['history']],['承诺','已办'],tail)
        rows=lines(*prefix,'>还没收到。')
        for override in [dict(time=rows[1]['time']),dict(time='2026-01-07 11:12'),
                         dict(chat_id='beta',sender_id='person-B')]:
            changed=dict(rows[2],**override)
            self.assertEqual(len(assess(self.source(rows[:2]+[changed]))[0]['tasks'][0]['history']),2)
        for cfg in [dict(P,coverage={}),P]:
            gap=lines(*prefix,'>图片','>收到了。')
            gap[2]['type']='image'
            source=rows if not cfg['coverage'] else gap
            self.assertEqual(len(assess(self.source(source),cfg)[0]['tasks'][0]['history']),2)

    def test_late_followup(self):
        a=lines('我会发文件。','文件已发。','>收到了。')
        b=self.source(a)
        d,cache=assess(b)
        self.assertEqual(d['tasks'][0]['history'][-1]['kind'],'收件')
        late=msg('new','换个话题。',when='01-07 11:01')
        newer=rw.read(clean(self.root,[late],'extra',previous=self.path),True)
        self.assertEqual(assess(newer,old=cache),assess(newer))
        self.assertEqual(len(assess(newer)[0]['tasks'][0]['history']),2)

    def test_followup_neighbours(self):
        for tail in ['>他说电话不用回了。','>电话不用回了吗？','>如果今天休息，电话就不用回了。','电话就不用回了。',
                     '>我不给你打电话了，你按原计划打过来。','>我只是想问，电话还要回吗？']:
            self.assertEqual(states(self.example('我会回电话。',tail)),[('回电话','承诺')],tail)
        for lead in ['>他说：','>如果明天停工，','>举例，']:
            self.assertEqual(states(self.example('我会回电话。',lead,'>电话就不用回了。')),[('回电话','承诺')],lead)
        for tail in ['>文件我让朋友取了，你不必跑一趟了。','>如果相机我让朋友取了，你不必跑一趟了。',
                     '>你是说“相机取好了”吗？','相机我让朋友取了，你不必跑一趟了。']:
            self.assertEqual(states(self.example('我会取相机。',tail)),[('取相机','承诺')],tail)
        result=self.example('我会发文件。','文件已发。','实际没发成功。','文件重发了，还是没发出去。','文件已经重发成功了。')
        self.assertEqual([x['kind'] for x in result['tasks'][0]['history']],['承诺','已办','未办','未办','已办'])

    def test_two_clauses(self):
        for a,b,expect in [('你发的是旧清单','电话不用回了','待核'),
                           ('电话不用回了','你发的是旧清单','待核'),
                           ('清单我收到了','电话不用回了','已办'),
                           ('你发的是旧文件','电话不用回了','已办')]:
            d=self.example('我会发清单。','我会回电话。','清单已发。','>'+a+'，'+b+'。')
            self.assertEqual(states(d),[('发清单',expect),('回电话','取消')],a)
            if a!='你发的是旧文件':
                self.assertEqual(d['tasks'][0]['history'][-1]['mid'],d['tasks'][1]['history'][-1]['mid'])
        for lead in ('他转述：','如果','她说：'):
            d=self.example('我会发清单。','我会回电话。','清单已发。','>'+lead+'你发的是旧清单，电话不用回了。')
            self.assertEqual(states(d),[('发清单','已办'),('回电话','承诺')])

    def test_colloquial(self):
        for text,subject in [('晚点我把合同发你','发合同'),('合同我晚点给你发','发合同'),
                             ('我答应你明天发合同','发合同'),('我一会儿给你送样品','送样品'),
                             ('我帮你带杯咖啡','带咖啡'),('周五我去接你','接人'),
                             ('灯我来带','带灯'),('我明早把资料寄给你','寄资料')]:
            with self.subTest(text=text):
                self.assertEqual(rw.automatic(text),[['承诺',subject]])

    def test_abstain(self):
        for s in ['我愿意带灯','我会考虑发合同','我会尽量发合同','我可以发合同','我会发合同，尽量吧',
                  '我打算给你发合同','我可能发合同','如果方便，我会发合同','我会发合同吗？',
                  '他说我会发合同','我会发合同，开玩笑的','我没说过我会发合同','也会发合同',
                  '我会给他发合同','我会发合同或门票','我会发合同和门票','你明天发合同吧',
                  '我会发合同，如果有空','我试试','请不要取消发合同','取消发合同被驳回了']:
            with self.subTest(s=s):
                self.assertFalse(set(rw.STATES)&{a[0] for a in rw.automatic(s)})

    def test_split_guards(self):
        for lead in ['我没说过','如果有空','他是这么说的：','我不保证','我只是说可能']:
            with self.subTest(lead=lead):
                self.assertFalse(self.example(lead,'我会发合同')['tasks'])

    def test_split_subject(self):
        d=self.example('我明天会','给你发合同')
        self.assertEqual(states(d),[('发合同','承诺')])
        self.assertIn('context_mid',d['tasks'][0]['history'][0])

    def test_accepted_request(self):
        for reply in ['行','我来','没问题','好']:
            d=self.example('>周五能帮我带灯吗？',reply)
            self.assertEqual(states(d),[('带灯','承诺')])
            self.assertEqual(d['tasks'][0]['history'][0]['context_mid'],d['timeline'][0]['mid'])

    def test_short_safety(self):
        for pair in [('>帮我带灯和相机好吗？','行'),('>你明天有空吗？','好'),
                     ('>请你帮我带灯','尽量吧'),('>帮我带灯吗？','收到'),
                     ('>你愿意见面吗？','好'),('请你帮我带灯','行'),
                     ('>你能帮我带灯吗？','>也能带钥匙吗？','好')]:
            with self.subTest(pair=pair):
                self.assertFalse(self.example(*pair)['tasks'])

    def test_gap(self):
        doc=self.source(lines('>请你帮我带灯','好'))
        self.assertFalse(assess(doc,dict(P,coverage={}))[0]['tasks'])
        self.assertFalse(assess(doc,dict(P,coverage={'2026-01':dict(status='缺段',gap='中间',resume='页二')}))[0]['tasks'])

    def test_multistep(self):
        d=self.example('我先取钥匙，再送过去','我取到钥匙了','我到楼下了')
        self.assertEqual(states(d),[('取钥匙','已办'),('送钥匙','承诺')])
        d=self.example('我先取钥匙，再送过去','我取到钥匙了','我到楼下了','钥匙已交给你了')
        self.assertEqual(states(d),[('取钥匙','已办'),('送钥匙','已办')])

    def test_arrival(self):
        d=self.example('我明天给你送样品','我拿到样品了','我到了','>收到样品了')
        self.assertEqual(states(d),[('送样品','承诺')])
        self.assertEqual([x['kind'] for x in d['tasks'][0]['history']],['承诺','进展','抵达','收件'])

    def test_partial(self):
        d=self.example('我会发资料','我把资料发了一半')
        self.assertEqual(d['pending'],1)
        self.assertEqual(d['tasks'][0]['history'][-1]['kind'],'进展')

    def test_exact_step(self):
        d=self.example('我会寄合同，我也会发合同','>合同不用寄了','合同改到周五发')
        self.assertEqual(states(d),[('寄合同','取消'),('发合同','改期')])

    def test_ambiguous(self):
        d=self.example('我会发合同，也会发门票','已发','>不用了','改期')
        self.assertEqual(d['pending'],2)
        self.assertTrue(d['incomplete'])

    def test_scoped(self):
        d=self.example('我会接你，也会发合同','>不用接了','合同已发')
        self.assertEqual(states(d),[('接人','取消'),('发合同','已办')])

    def test_short_update(self):
        for text,state in [('已发','已办'),('>不用了','取消'),('改期','改期')]:
            self.assertEqual(states(self.example('我会发合同',text)),[('发合同',state)])
        self.assertEqual(self.example('我会发合同','>今天几点吃饭','不用了')['pending'],1)

    def test_actor(self):
        for text in ['>我不发合同了','>我改到周五发合同','>我已经发合同了','>我没答应发合同']:
            self.assertEqual(self.example('我会发合同',text)['pending'],1)

    def test_separate(self):
        rows=lines('我会发合同','>合同已发')
        rows+=[msg('b','合同已发',when='01-07 11:02',chat='beta')]
        self.assertEqual(assess(self.source(rows))[0]['pending'],1)

    def test_same_object_ambiguous(self):
        d=self.example('我会发合同','我会发合同','合同已发')
        self.assertEqual(states(d),[('发合同','待核')]*2)

    def test_recalled_answer(self):
        rows=lines('>能帮我带灯吗？','好')
        doc=self.source(rows)
        d,c=assess(doc)
        self.assertEqual(d['pending'],1)
        later=clean(self.root,[dict(msg('r','撤回',when='01-07 11:12'),type='recall',target_id='m1')],'later',self.path)
        d2,_=assess(rw.read(later,True),old=c)
        self.assertEqual(d2['pending'],0)

    def test_late(self):
        rows=lines('>能帮我带灯吗？','>你看到消息了吗？','好')
        doc=self.source(rows[::2])
        first,cache=assess(doc)
        self.assertEqual(first['pending'],1)
        src=clean(self.root,[rows[1]],'late',self.path)
        doc=rw.read(src,True)
        fresh,_=assess(doc)
        self.assertEqual(fresh,assess(doc,old=cache)[0])
        self.assertEqual(fresh['pending'],0)

    def test_contrast(self):
        d=self.example('以前我支持远程办公','现在我改为反对远程办公')
        c=d['contrasts'][0]
        self.assertTrue(c['contrast'])
        self.assertEqual(len(c['against']),1)
        self.assertIn('待核',c['status'])
        self.assertFalse(any(t['qualified'] for t in d['trends']))

    def test_no_inference(self):
        for rows in [('我现在改为反对远程办公',),('我支持远程办公','>我反对远程办公'),
                     ('我不愿意见面','>我愿意见面'),('我想见面',)]:
            d=self.example(*rows)
            self.assertTrue(d['contrasts'])
            self.assertFalse(any(x['contrast'] for x in d['contrasts']))
            self.assertFalse(d['tasks'])

    def test_intent_action(self):
        d=self.example('>我想跟你见面','>如果有空我愿意见面','>我们见面了','>我不愿意见面')
        self.assertEqual(set(d['contrasts'][0]['by_kind']),{'意愿','条件','行动'})
        self.assertEqual(len(d['contrasts'][0]['against']),1)
        self.assertEqual(d['pending'],0)
        self.assertIn('未知',d['contrasts'][0]['status'])

    def test_marked_contrary(self):
        p=dict(P,period='2026-Q1',coverage={m:dict(status='已对账') for m in rw.span('2026-Q1')},checked=['认知'])
        doc=self.source([msg(str(i),t,when='0%d-01 10:10'%(i+1)) for i,t in enumerate(
            ['先试了一周','展会试了三天','现在我改为反对远程办公'])])
        p['notes']={token(doc,i):[['认知','远程办公','E'+str(i),'支持']] for i in (0,1)}
        d=assess(doc,p)[0]
        trend=next(t for t in d['trends'] if t['topic']=='认知')
        self.assertTrue(trend['against'])
        self.assertFalse(trend['qualified'])

    def correction(self):
        rows=lines('绝不带出窗口','我会发合同','可能明天吧','>别再联系我')
        rows+=[msg('b','别的会话',when='01-07 11:02',chat='beta')]
        doc=self.source(rows)
        k=token(doc,2)
        pack=rw.extract(doc,P,focus=k)
        patch=dict(proof=pack['proof'],refs=[token(doc,1),k],notes=[['改期','发合同','E1','事实']])
        return doc,k,pack,patch

    def test_context(self):
        doc,k,pack,patch=self.correction()
        self.assertEqual(len(pack['window']),3)
        for x in ('绝不带出窗口','别的会话',PEER,USER,'device-A'):
            self.assertNotIn(x.encode(),rw.encode(pack))
        p=dict(P,corrections={k:patch})
        d,c=assess(doc,p)
        self.assertEqual(states(d),[('发合同','承诺')])
        self.assertTrue(d['tasks'][0]['restricted'])
        self.assertEqual(d['pending'],0)
        self.assertIn('校订待核',[x['kind'] for x in d['timeline']])
        for x in ('可能明天吧','别再联系我','绝不带出窗口','别的会话'):
            self.assertNotIn(x.encode(),rw.encode([d,c])+rw.render(d))

    def test_forged(self):
        doc,k,pack,patch=self.correction()
        for changes in (dict(proof='x'),dict(refs=[k,'?']),dict(refs=[k,token(doc,3)]),
                        dict(refs=[k,k]),dict(refs=[]),dict(notes=[['已办','<b>','X','事实']])):
            with self.assertRaises(ValueError):
                assess(doc,dict(P,corrections={k:dict(patch,**changes)}))

    def test_stale(self):
        doc,k,pack,patch=self.correction()
        for target in ['m1','m2']:
            src=clean(self.root,[dict(msg('r','撤回',when='01-07 11:09'),type='recall',target_id=target)],target,self.path)
            with self.assertRaises(ValueError):
                assess(rw.read(src,True),dict(P,corrections={k:patch}))

    def test_postcondition(self):
        for suffix in ['但不一定','如果有空','开玩笑的','还没确定']:
            self.assertFalse(self.example('我会发合同',suffix)['tasks'])

    def test_many_requests(self):
        self.assertFalse(self.example('>能帮我带灯吗？','>能帮我带相机吗？','好')['tasks'])

    def test_ellipsis(self):
        d=self.example('>能帮我发合同吗？','我晚点发你')
        self.assertEqual(states(d),[('发合同','承诺')])
        self.assertFalse(self.example('>能帮我寄合同吗？','我晚点发你')['tasks'])

    def test_slots(self):
        d=self.example('我会在周五发合同','合同改到周六','合同改到下周一')
        self.assertEqual([x['slot'] for x in d['tasks'][0]['history']],['周五','周六','下周一'])
        self.assertIn('下周一',rw.render(d).decode())

    def test_withdraw_specific(self):
        d=self.example('我会发合同，也会寄合同','我撤销发合同的承诺')
        self.assertEqual(states(d),[('发合同','取消'),('寄合同','承诺')])

    def test_clipped(self):
        doc=self.source(lines('我可能'+'试'*150))
        k=token(doc,0)
        pack=rw.extract(doc,P,focus=k)
        self.assertEqual(len(pack['window'][0]['excerpt']),120)
        patch=dict(proof=pack['proof'],refs=[k],notes=[['观点','交接','E1','事实']])
        with self.assertRaises(ValueError):
            assess(doc,dict(P,corrections={k:patch}))

    def test_qualified(self):
        for s in ['我想，我会发合同','我再想想，我来发合同','我来发合同吧','我会发合同，可是我还没决定']:
            self.assertFalse(any(a[0]=='承诺' for a in rw.automatic(s)))
        self.assertFalse(self.example('>能帮我带灯吗？','可以')['tasks'])

    def test_third_person(self):
        for s in ['她想跟你见面','他不愿意见面','你愿意见面','对方愿意见面']:
            self.assertEqual([a[0] for a in rw.automatic(s)],['核对'])

    def test_refusal(self):
        d=self.example('我会去接你，也会发合同','>我不愿意再跟你见面')
        self.assertEqual([t['restricted'] for t in d['tasks']],[True,False])
        self.assertEqual(d['pending'],1)
        self.assertTrue(any(x['against'] for x in d['contrasts']))

    def test_spoken_equivalents(self):
        for phrase,action in [
                ('周日晚上七点半在火车站接你','接人'),('明早去地铁站接你','接人'),
                ('周三18:30到码头接你','接人'),('我到机场接你','接人'),
                ('放学我把水杯带过来给你','带水杯'),('课后我把工牌送到柜台','送工牌'),
                ('晚饭后把雨伞带过来给你','带雨伞'),('下班给你送外套','送外套'),
                ('我帮你问一下前台有没有位置','代问预订情况'),
                ('我会问客服有没有货','代问库存'),('我去替你问问老板怎么收费','代问费用'),
                ('我明早给你咨询一下是否营业','代问营业情况')]:
            with self.subTest(phrase=phrase):
                self.assertEqual(rw.automatic(phrase),[['承诺',action]])

    def test_scoped_question(self):
        d=self.example('我去帮你问问前台还有没有房','>有房就订吧','还有空房')
        self.assertEqual(states(d),[('代问预订情况','承诺')])
        self.assertEqual(d['pending'],1)

    def test_spoken_cautions(self):
        for phrase in ['我不太确定，明天我给你送文件','这只是个例子，明早我去接你',
                       '我应该，明天我给你送文件','我保证不了，周末我带雨伞','明早去地铁站接你吗？','我没答应，明早车站接你','你不是说，下午门口接你',
                       '姐问，周日机场接你','他告诉我，明早车站接你','周末帮你送雨伞，才怪呢',
                       '我去问你有没有空位','我可能给你咨询一下是否营业','我想问问前台有没有位置',
                       '要不我帮你打听一下票价','举个例子，放学我把外套拿给你','他下班给你送外套',
                       '我尽量给你带充电宝','难道明早车站接你','只要散会我就送门卡',
                       '我会帮你问票价吗？','可以，明早机场接你','我负责把水杯带来这句只是示范']:
            with self.subTest(phrase=phrase):
                self.assertNotIn('承诺',[r[0] for r in rw.automatic(phrase)])

    def test_strong_pair_variants(self):
        for ask,answer,task in [
                ('周五谁负责预订场地？','我负责','订场地'),
                ('你方便帮我去门卫取一下快递吗？','好嘞，我去取','取快递'),
                ('我没拿到大厅的座位图，能再发给我吗？','行，我稍后发给你','发座位图'),
                ('可不可以帮我拿一下耳机？','交给我','拿耳机'),
                ('周三能否代我把样品送到公司？','没问题，我来办','送样品'),
                ('谁愿意去拿门票？','由我来','拿门票')]:
            with self.subTest(ask=ask):
                doc=self.source(lines('>'+ask,answer))
                d,_=assess(doc,dict(P,coverage={}))
                self.assertEqual(states(d),[(task,'承诺')])
                self.assertTrue(d['incomplete'])
                self.assertEqual(d['tasks'][0]['history'][0]['basis'],'明确承担')
                self.assertEqual(d['tasks'][0]['history'][0]['context_mid'],d['timeline'][0]['mid'])
                self.assertFalse(d['review_queue'])

    def test_ambiguous_pairs(self):
        for pair in [('>谁去预订酒店？','好'),('>能不能去前台取一下票？','可以'),
                     ('>能替我带耳机吗？','我来？'),('>麻烦你带水杯','行，我去拿'),
                     ('>谁来预订餐厅？','我尽量'),('>你不会真让我订酒店吧？','我来'),
                     ('>她问，谁来订车票？','我来'),('>他说：','>谁来订机票？','我来'),
                     ('>你帮忙拿耳机还是送水杯？','我来办'),('>要是方便，替我取快递好吗？','我来'),
                     ('>能帮我买点杂货吗？','>谁来订场地？','我来负责'),
                     ('>能帮我拿一下门卡吗？','行，我去拿','不过不一定'),
                     ('>我没找到手册和样品，能发给我吗？','我来'),
                     ('>能帮我送工牌吗？','我来，开玩笑的')]:
            with self.subTest(pair=pair):
                self.assertFalse(self.example(*pair)['tasks'])

    def test_missing_or_stale_pair(self):
        rows=lines('>能帮我拿一下工牌吗？','行，我去拿')
        doc=self.source(rows)
        for status in ['截断','缺段']:
            policy=dict(P,coverage={'2026-01':dict(status=status,gap='中间',resume='补第一页')})
            d,_=assess(doc,policy)
            self.assertFalse(d['tasks'])
            self.assertTrue(d['review_queue'])
        rows[-1]['time']='2026-01-07 11:03'
        doc=self.source(rows)
        self.assertFalse(assess(doc,dict(P,coverage={}))[0]['tasks'])
        self.assertEqual(states(assess(doc)[0]),[('拿工牌','承诺')])

    def test_queue_and_proposal(self):
        doc=self.source(lines('>展览还有件事','我去问问新画展还收不收作品','>时间另说','谢谢'))
        d,_=assess(doc)
        self.assertFalse(d['tasks'])
        self.assertEqual(len(d['review_queue']),1)
        q=d['review_queue'][0]
        k=q['sources'][0][0]
        pack=rw.extract(doc,P,focus=k)
        self.assertEqual(q['window'],[x['mid'] for x in pack['window']])
        self.assertEqual(len(q['window']),3)
        self.assertNotIn('新画展',rw.render(d).decode())
        self.assertNotIn('新画展',rw.encode(d).decode())
        for mid in q['window']:
            self.assertIn('href="#r'+mid+'"',rw.render(d).decode())
        patch=dict(proof=pack['proof'],refs=[k],notes=[['承诺','代问征稿','E2','事实']])
        edited,_=assess(doc,dict(P,corrections={k:patch}))
        self.assertEqual(edited['pending'],0)
        self.assertFalse(edited['tasks'])
        self.assertIn('校订待核',[a['kind'] for a in edited['timeline']])

    def test_review_only_examples(self):
        for phrase in ['我明早把折叠凳带到那边','我帮你问问新展还收不收装置',
                       '我来搞定会场的布置','没问题，我来处理']:
            with self.subTest(phrase=phrase):
                doc=self.source(lines('>现场还有变动',phrase,'>先看明天的情况'))
                d,_=assess(doc)
                self.assertFalse(d['tasks'])
                self.assertEqual(len(d['review_queue']),1)
                q=d['review_queue'][0]
                self.assertEqual(q['sources'][0][0],token(doc,1))
                self.assertEqual(len(q['window']),3)

    def test_queue_is_selective(self):
        self.assertEqual(self.example('>天气晴朗','好','>下次聊','谢谢','嗯')['review_queue'],[])
        d=self.example('>请你拿一下门卡','可以')
        self.assertFalse(d['tasks'])
        self.assertEqual(len(d['review_queue']),1)

    def test_context_cli(self):
        doc,k,pack,patch=self.correction()
        path=self.root/'scope.json'
        path.write_bytes(rw.encode(P))
        args=[sys.executable,'-B',str(HERE/'review_wechat.py'),'--policy',str(path),'--report',str(self.path),
              '--context',k,'--save',str(self.root/'sample')]
        self.assertEqual(subprocess.run(args,capture_output=True).returncode,1)
        self.assertFalse((self.root/'sample').exists())
        done=subprocess.run(args+['--local-only'],capture_output=True)
        self.assertEqual((done.returncode,done.stdout,done.stderr),(0,b'',b''))
        self.assertEqual(rw.read(self.root/'sample'/'context.json'),rw.daily_review.context_only(pack))
        self.assertEqual(command(self.root,self.path,dict(P,corrections={k:patch}),'final').returncode,2)
        page=(self.root/'final'/'timeline.html').read_text()
        self.assertIn('校订待核',page)
        self.assertIn('default-src \'none\'',page)
        self.assertLessEqual(set(re.findall('href="#([^"]+)"',page)),set(re.findall('id="([^"]+)"',page)))


if __name__=='__main__':
    unittest.main()
