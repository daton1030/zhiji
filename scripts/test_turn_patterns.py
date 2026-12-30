"""Run from the skill root. Entirely synthetic. No service, model or persistent files."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import clarify_turn
from test_semantic_turns import lines, assess, states, token, P, rw, clean, HERE


class Patterns(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.n=0

    def source(self,*texts):
        self.n+=1
        self.path=clean(self.root,lines(*texts),'s'+str(self.n))
        return rw.read(self.path,True)

    def run_turns(self,*texts):
        return assess(self.source(*texts))[0]

    def test_open_objects(self):
        for text,verb in [('明早我帮你捎一盒拼图','带'),('修钟表的事由我负责','修'),
                          ('借走的那本词典，我后天还给你','还'),('明早我给你送一袋木屑','送')]:
            with self.subTest(text=text):
                d=self.run_turns(text)
                self.assertEqual(d['pending'],1)
                self.assertTrue(d['tasks'][0]['subject'].startswith(verb+'物件_'))
                self.assertNotIn(text,rw.render(d).decode())

    def test_exact_opaque_object(self):
        d=self.run_turns('借走的那本词典，我后天还给你','借的那本画报，我明早还给你','词典已还给你了')
        self.assertEqual([t['state'] for t in d['tasks']],['已办','承诺'])
        self.assertNotIn('词典',rw.encode(d).decode())

    def test_agency_limited(self):
        d=self.run_turns('楼层我代你问一下，能不能成还要看管理员。','>没问题','我到了')
        self.assertEqual(d['pending'],1)
        self.assertTrue(d['tasks'][0]['subject'].startswith('代问事项_'))

    def test_product_handoff(self):
        d=self.run_turns('>明天谁整理工作记录？','我整理，之后提交给大家',
                         '工作记录整理好了','>工作记录改到下周提交','>工作记录不用提交了')
        self.assertEqual(states(d),[('整理工作记录','已办'),('提交工作记录','取消')])
        a,b=d['tasks']
        self.assertEqual(a['bundle'],b['bundle'])
        self.assertEqual([e['kind'] for e in b['history']],['承诺','改期','取消'])
        self.assertIn(a['bundle'],rw.render(d).decode())

    def test_minutes_not_conditional(self):
        d=self.run_turns('>今天谁写讨论纪要？','我写，之后发给大家','>讨论纪要不用发了')
        self.assertEqual(states(d),[('写讨论纪要','承诺'),('发讨论纪要','取消')])

    def test_short_relay(self):
        for ask,reply,v in [('楼下的展板麻烦你帮我搬一下','我负责','搬'),
                            ('能把两箱物资一起搬掉吗？','嗯，这件事我负责','搬'),
                            ('明天的展具能帮我去领取吗？','成，我下班就去取','取')]:
            with self.subTest(ask=ask):
                d=self.run_turns('>'+ask,reply)
                self.assertEqual(d['pending'],1)
                self.assertTrue(d['tasks'][0]['subject'].startswith(v))
                self.assertIn('context_mid',d['tasks'][0]['history'][0])

    def test_no_greedy_match(self):
        for sample in [('我给你买个西瓜如何',),('我帮你捎个口信只是个例子',),
                       ('我替你买个木箱吧',),('我替你买个木箱已经办完了',),
                       ('我帮你捎个苹果再去买杯水',),('如果有空，借走的那本词典，我后天还给你',),
                       ('听说场次我帮你问，结果得看场馆',),('这次谁整理工作记录？','我整理，之后提交给大家'),
                       ('>楼下的展板和箱子麻烦你帮我搬一下','我负责'),
                       ('>后天的展具能帮我提吗？','我去寄'),('>谁写活动总结？','我写，可能发给你'),
                       ('>谁写活动总结？','我记，散会后发群里'),('>能把两箱物资一起搬掉吗？','好')]:
            with self.subTest(sample=sample):
                self.assertFalse(self.run_turns(*sample)['tasks'])

    def test_qualified_outing(self):
        d=self.run_turns('>有机会我们一起逛个书店。','>最近要出差，等回来再看看。')
        self.assertFalse(d['tasks'])
        self.assertEqual([a['subject'] for a in d['timeline']][:2],['逛书店','逛书店'])
        self.assertFalse({'书','行动'} & {x[k] for x in d['timeline'] for k in ('subject','kind')})

    def test_division_revision(self):
        d=self.run_turns('周报全让机器写就够了。','上次数字弄反了，从今往后数据我来核，正文它写。')
        self.assertFalse(states(d))
        self.assertEqual(d['pending'],0)
        self.assertEqual([(x['kind'],x['subject']) for x in d['timeline'] if x['kind']=='分工'],[('分工','核对数据')])
        self.assertIn('不计作单次待办',rw.render(d).decode())
        self.assertTrue(d['contrasts'][0]['contrast'])
        self.assertEqual(d['timeline'][1]['context_mid'],d['timeline'][0]['mid'])
        self.assertFalse(any(x['qualified'] for x in d['trends']))

    def test_periodic_responsibility(self):
        for text in ('每周五，我负责发合同','我每周五负责发合同','今后，合同我来发','每期周报的数据由我负责核对'):
            with self.subTest(text=text):
                d=self.run_turns(text)
                self.assertFalse(d['tasks'])
                self.assertIn('分工',[x['kind'] for x in d['timeline']])
        d=self.run_turns('>以后谁来写讨论纪要？','我写，之后发给大家')
        self.assertFalse(d['tasks'])

    def test_single_assignment(self):
        d=self.run_turns('今后数据我来核，正文工具写。','这份周报的数据我来核。')
        self.assertEqual(states(d),[('核对数据','承诺')])
        self.assertEqual(d['pending'],1)
        d=self.run_turns('以后数据我来核，今晚我会发合同。')
        self.assertEqual(states(d),[('发合同','承诺')])
        self.assertIn('分工',[x['kind'] for x in d['timeline']])

    def test_scoped_reply(self):
        doc=self.source('>明早的分享谁来主持？','算我一个，开场和串场都归我。')
        d,cache=assess(doc)
        self.assertEqual(d,assess(doc,old=cache)[0])
        q,=d['review_queue']
        self.assertEqual((q['who'],q['step_count'],q['sources'][0][0]),('本人',2,token(doc,1)))
        self.assertEqual(q['window'],[q['prompt_mid'],q['mid']])
        self.assertIn('不能从部分环节推及全程',rw.render(d).decode())
        self.assertNotIn('明早的分享',rw.render(d).decode())
        self.assertEqual((d['tasks'],d['pending']),([],0))
        a=dict(self.make_sheet(doc),speech='承接',binding='上句',counter='未见',steps=['主持开场','负责串场'])
        updated,_=assess(doc,clarify_turn.patches(P,[a]))
        evidence=[x for x in updated['timeline'] if x['kind']=='校订待核']
        self.assertEqual([x['subject'] for x in evidence],['承诺 · 主持开场','承诺 · 负责串场'])
        self.assertTrue(all(x['who']=='本人' and x['mid']==q['mid'] for x in evidence))
        self.assertEqual((updated['tasks'],updated['pending']),([],0))
        for change in [dict(speaker='对方'),dict(steps=['主持开场']),dict(steps=['主持开场','主持全场']),
                       dict(steps=['开场','串场','闭幕']),dict(steps=['负责开场','主持开场']),
                       dict(binding='本句',speech='直述'),dict(refs=[a['target']])]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                assess(doc,clarify_turn.patches(P,[dict(a,**change)]))
        for idx in (0,1):
            k=token(doc,idx)
            pack=rw.extract(doc,P,focus=k)
            patch=dict(proof=pack['proof'],refs=[k],notes=[['承诺','全程主持','E1','事实']])
            with self.assertRaises(ValueError):
                assess(doc,dict(P,corrections={k:patch}))

    def test_response_direction(self):
        for reply,parts in [('我负责迎宾和收尾',['负责迎宾','收尾']),('我只负责布展',['承担布展']),
                            ('签到、引座与清场由我负责',['签到','引座','清场'])]:
            doc=self.source('下午谁来统筹？','>'+reply)
            q,=assess(doc)[0]['review_queue']
            self.assertEqual((q['who'],q['step_count']),('对方',len(parts)))
            a=dict(self.make_sheet(doc),speech='承接',binding='上句',counter='未见',steps=parts)
            d,_=assess(doc,clarify_turn.patches(P,[a]))
            self.assertFalse(d['tasks'])

    def test_response_guard(self):
        for question,reply in [('谁来统筹？','我负责布展和收尾'),('>谁说要主持？','开场和串场归我'),
                               ('>谁来统筹？','可能我负责布展和收尾'),('>谁来统筹？','他说布展和收尾归我')]:
            d=self.run_turns(question,reply)
            self.assertFalse(any(x.get('step_count') for x in d['review_queue']))
            self.assertFalse(d['tasks'])
        for dialogue in [('>谁来统筹？','我负责布展和收尾','>不用了'),('>每次谁来统筹？','我负责布展和收尾')]:
            doc=self.source(*dialogue)
            a=dict(self.make_sheet(doc),speech='承接',binding='上句',counter='未见',steps=['布展','收尾'])
            with self.assertRaises(ValueError):
                assess(doc,clarify_turn.patches(P,[a]))

    def test_no_tool_inference(self):
        for prior in ['>月报全部交给工具生成','去图书馆','没听清']:
            d=self.run_turns(prior,'今后金额由我负责检查，文字它起草。')
            self.assertNotIn('修正',[x['kind'] for x in d['timeline']])
            self.assertTrue(d['review_queue'])

    def make_sheet(self,doc,idx=1,policy=P):
        pack=rw.extract(doc,policy,focus=token(doc,idx))
        self.assertEqual(len(pack['questions']),6)
        return dict(pack['form'],speech='代问',binding='本句',counter='限代问',
                    decision='承诺候选',steps=['代问征稿'],refs=[x['token'] for x in pack['window']])

    def verify_label(self,doc,label,ok,idx=1,speech='承接',omit_follow=False):
        a=dict(self.make_sheet(doc,idx),speech=speech,binding='上句' if speech=='承接' else '本句',
               counter='限代问' if speech=='代问' else '未见',steps=[label])
        patch=dict(proof=a['proof'],refs=a['refs'][:-1] if omit_follow else a['refs'],
                   notes=[['承诺',label,'K1','事实']])
        for policy in [clarify_turn.patches(P,[a]),dict(P,corrections={a['target']:patch})]:
            with self.subTest(label=label,legacy='notes' in policy['corrections'][a['target']]):
                if ok:
                    d,_=assess(doc,policy)
                    self.assertEqual([x['subject'] for x in d['timeline'] if x['kind']=='校订待核'],['承诺 · '+label])
                    self.assertEqual(d['tasks'],assess(doc)[0]['tasks'])
                else:
                    with self.assertRaises(ValueError):
                        assess(doc,policy)

    def test_grounded_labels(self):
        doc=self.source('>能帮我去服务台领一下号码牌吗？','行，散会我就过去。','>酒店是另一个话题')
        for label in ['服务台领号码牌','取号码牌','领取号码牌','领取物品','代取物件']:
            self.verify_label(doc,label,True)
        for label in ['替人订酒店','取门牌','送号码牌','取号码牌并寄出','取酒店房卡','前台领号码牌','取全部号码牌']:
            self.verify_label(doc,label,False)

    def test_source_limited_to_focus(self):
        doc=self.source('>现场还有变动','我明早把折叠凳带到那边','>有人去订酒店')
        self.verify_label(doc,'带折叠凳',True,speech='直述')
        self.verify_label(doc,'预订酒店',False,speech='直述')
        self.verify_label(doc,'买折叠凳',False,speech='直述')

    def test_only_ask(self):
        doc=self.source('座位的事我帮你打听一下，能不能换可说不准。')
        for label in ['代问换座','代问座位','代问事项']:
            self.verify_label(doc,label,True,0,'代问')
        for label in ['代问订房','代问换座成功','换座','代问酒店','代问确保换座']:
            self.verify_label(doc,label,False,0,'代问')

    def test_later_withdrawal(self):
        for after in ['>改主意了，这次不录了。','这次不录音。','>录音取消了。','我反悔了。','>先别录了','>不用录音了']:
            doc=self.source('>明天谁录音？','我负责。',after)
            self.verify_label(doc,'负责录音',False,omit_follow=True)
            a=dict(self.make_sheet(doc),speech='承接',binding='上句',counter='有反证',decision='待核',steps=[])
            d,_=assess(doc,clarify_turn.patches(P,[a]))
            self.assertIn('待核 · 待核',[x['subject'] for x in d['timeline']])
        for after in ['>酒店不用订了。','>改主意了，这次不寄样品了。','>谢谢。']:
            self.verify_label(self.source('>明天谁录音？','我负责。',after),'负责录音',True)

    def test_same_verb_different_object(self):
        for after,ok in [('>不用领号码牌了。',False),('>门票不用领了。',True),('>不用取了。',False)]:
            doc=self.source('>能帮我去服务台领一下号码牌吗？','行，散会我就过去。',after)
            self.verify_label(doc,'取号码牌',ok)

    def test_reply_scope(self):
        for question,reply in [('能不能帮我把进场须知检查一下？','没问题，收工前给你回话。'),
                               ('请帮我核实报名材料。','好，稍后我回复你。')]:
            doc=self.source('>'+question,reply)
            d,_=assess(doc)
            q,=d['review_queue']
            self.assertEqual((q['who'],q['sources'][0][0]),('本人',token(doc,1)))
            self.assertTrue(q['reply_only'])
            self.assertEqual(q['window'],[q['prompt_mid'],q['mid']])
            self.assertFalse(d['tasks'])
            self.assertIn('核查结果未知',rw.render(d).decode())
            self.verify_label(doc,'回复',True)
            for wrong in ['保证通过','确认无误','代问进场','已核验','预订酒店']:
                self.verify_label(doc,wrong,False)
        for question,reply in [('谁能检查清单和订餐？','好，稍后我回复你。'),
                               ('请帮忙核实资料。','如果可以，稍后我回复你。'),
                               ('你已经检查了吗？','好，稍后我回复你。'),
                               ('天气怎么样？','好，稍后我回复你。')]:
            self.assertFalse(any(q.get('reply_only') for q in self.run_turns('>'+question,reply)['review_queue']))

    def test_call_boundary(self):
        d=self.run_turns('我会给你打电话','我会发合同','>别再给我打电话了，工作上的事走邮件就好。')
        self.assertEqual([t['restricted'] for t in d['tasks']],[True,False])
        self.assertEqual(d['pending'],1)
        self.assertEqual(list(d['boundaries'].values()),[['电话边界']])
        self.assertEqual(d['review_queue'][-1]['who'],'对方')
        self.assertIn('其他渠道另核',rw.render(d).decode())
        self.assertNotIn('停止联系',rw.render(d).decode())
        for text in ('>她说别给我打电话了','>举例来说，别给我打电话。','>如果很晚，别给我打电话。'):
            self.assertFalse(self.run_turns('我会回电话',text)['boundaries'])
        self.assertFalse(self.run_turns('我会回电话','别给我打电话')['tasks'][0]['restricted'])

    def test_local_scope_sources(self):
        for line,scope,action in [('别来找我','到访边界','上门'),('请别再上门了','到访边界','上门'),
                                  ('别再给我发消息了','消息边界','发消息'),('别再来电了','电话边界','回电话')]:
            with self.subTest(line=line):
                doc=self.source('我负责这件事','我会发合同','>'+line)
                d=assess(doc,dict(P,notes={token(doc,0):[['承诺',action,'办理','事实']]}))[0]
                self.assertEqual(list(d['boundaries'].values()),[[scope]])
                self.assertEqual([x['restricted'] for x in d['tasks']],[True,False])
                self.assertEqual(states(d),[(action,'承诺'),('发合同','承诺')])
                q=d['review_queue'][-1]
                self.assertEqual(q['sources'][0][0],token(doc,2))
                self.assertIn(scope,q['reason'])
                self.assertIn('#r'+q['mid'],rw.render(d).decode())
                self.assertNotIn('停止联系',rw.render(d).decode())
        d=self.run_turns('我会回电话','>别来找我，也别再给我打电话。')
        self.assertEqual(set(next(iter(d['boundaries'].values()))),{'到访边界','电话边界'})
        self.assertTrue(d['tasks'][0]['restricted'])

    def test_unclear_local_scope(self):
        for line in ['别再来公司找我了','暂时不方便接电话','不要在晚上给我打电话',
                     '如果还在开会，别给我打电话。','今天别来我家','能不能不要上门？','请只通过邮件联系']:
            with self.subTest(line=line):
                d=self.run_turns('我会发合同','>'+line)
                self.assertFalse(d['boundaries'])
                self.assertEqual(d['pending'],1)
                self.assertIn('范围待核',d['review_queue'][-1]['reason'])
                self.assertEqual(d['review_queue'][-1]['who'],'对方')
        for line in ['她说别再上门了','举例来说，别给我打电话','我们还没见面']:
            d=self.run_turns('我会发合同','>'+line)
            self.assertFalse(d['boundaries'])
            self.assertFalse(any(x['kind']=='行动' for x in d['timeline']))
            self.assertEqual(d['pending'],1)
        for line,scope,restricted in [('只做朋友','关系边界',False),('请不要再联系我了','联系边界',True)]:
            d=self.run_turns('我会发合同','>'+line)
            self.assertEqual(list(d['boundaries'].values()),[[scope]])
            self.assertEqual(d['tasks'][0]['restricted'],restricted)

    def test_meeting_by_date(self):
        rows=lines('>我愿意见面。','>我不想再见面了。','>我们还没见面。')
        for day,row in enumerate(rows,10):
            row['time']='2026-01-%d 11:00'%day
        doc=rw.read(clean(self.root,rows[::-1],'dated'),True)
        d=assess(doc)[0]
        meeting,=[c for c in d['contrasts'] if c['subject']=='见面']
        self.assertEqual(meeting['against'],meeting['by_kind']['意愿'][1:])
        section=rw.render(d).decode().split('<article>',1)[1]
        self.assertLess(section.index('2026-01-10'),section.index('2026-01-11'))
        self.assertIn('可能的反例',section)
        self.assertFalse(any(x['kind']=='行动' for x in d['timeline']))

    def test_scoped_opinion_and_refusal(self):
        d=self.run_turns('以前我支持远程办公。','现在想想，只有写文档那天适合在家，开会我还是想当面聊。')
        self.assertIn('适用条件',d['review_queue'][-1]['reason'])
        self.assertFalse(any(c['contrast'] for c in d['contrasts']))
        d=self.run_turns('>我愿意见面。','>我不想再见面了。','>我拿到票了。')
        meeting,=[c for c in d['contrasts'] if c['subject']=='见面']
        self.assertEqual(len(meeting['by_kind']['意愿']),2)
        self.assertTrue(meeting['contrast'])
        self.assertIn('不推断同意',meeting['status'])
        self.assertEqual(list(d['boundaries'].values()),[['见面边界']])
        self.assertFalse(d['tasks'])

    def test_refusal_clause(self):
        for refusal in ('别再联系我，听明白了吗？','别再联系我，难道还不清楚吗？','我不希望你再联系我。','请你以后不要再联系我了，能不能做到？',
                        '今后我不希望你再联系我，谢谢。','我希望我们不要再联系了','麻烦你以后别联系我，行吗？','别再联系我。你还要我说几遍？'):
            with self.subTest(refusal=refusal):
                d=self.run_turns('我会发链接','>'+refusal)
                self.assertEqual(d['pending'],0)
                self.assertTrue(d['tasks'][0]['restricted'])
                self.assertEqual(list(d['boundaries'].values()),[['联系边界']])
        for quoted in ('她说，别再联系我，明白吗？','“别再联系我”是她写的。','你是说别再联系我吗？',
                       '我不希望你再联系我吗？','假如我说别再联系我呢？','别再联系我？','如果明天下雨，别再联系我。',
                       '别再联系我，这句话怎么翻译？','我不是不希望你再联系我。'):
            with self.subTest(quoted=quoted):
                d=self.run_turns('我会发链接','>'+quoted)
                self.assertFalse(d['boundaries'])
                self.assertEqual(d['pending'],1)

    def test_scoped_exception(self):
        for prior,scope,blocked in [('以后别再给我发消息','消息边界',False),('别联系我','联系边界',True),
                                    ('我不希望你再打电话给我，明白吗？','电话边界',False)]:
            d=self.run_turns('我会寄合同','>'+prior,'>这次仅允许回一句是否办妥。')
            self.assertEqual(list(d['boundaries'].values()),[[scope]])
            self.assertEqual(d['tasks'][0]['restricted'],blocked)
            self.assertIn('对象、内容和期限',d['review_queue'][-1]['reason'])
            self.assertEqual(states(d),[('寄合同','承诺')])

    def test_result_correction(self):
        for mark,negative in [('', '没成功'),('。','没成功'),('！','没有成功。'),('。','我刚才说错了，没成功。'),
                              ('!','发送失败'),('。','其实没发'),('','链接没发出去'),('。','没发成功。')]:
            with self.subTest(mark=mark,negative=negative):
                d=self.run_turns('我会发链接','链接已发'+mark,negative)
                self.assertEqual(states(d),[('发链接','未办')])
                self.assertEqual(d['pending'],1)
                history=d['tasks'][0]['history']
                self.assertEqual([x['kind'] for x in history],['承诺','已办','未办'])
                self.assertEqual(len({x['sources'][0][0] for x in history}),3)
                self.assertEqual(history[-1]['mid'],d['review_queue'][-1]['mid'])
        d=self.run_turns('我会发链接','链接已发。没成功。')
        self.assertEqual(states(d),[('发链接','未办')])

    def test_incomplete_claim(self):
        for suffix in ('……','...'):
            d=self.run_turns('我会发合同','合同已发'+suffix,'没发出去。')
            self.assertEqual(states(d),[('发合同','待核')])
            t=d['tasks'][0]
            self.assertEqual([x.get('correction') for x in t['history']],[None,'结果存疑','否定结果'])
            self.assertEqual(len({x['mid'] for x in t['history']}),3)

    def test_counter_target(self):
        for tail in [('>没成功',),('>链接没发成功',),('合同没寄成功',),('没成功？',),('她说没成功。',),
                     ('这次申请没成功',),('没寄成功',),('我还要去打印','没成功'),('>谢谢','没成功'),
                     ('>你是说没成功吗？',),('撤销失败',),('付款没成功',),('我关机了，没成功',)]:
            with self.subTest(tail=tail):
                d=self.run_turns('我会发链接','链接已发。',*tail)
                self.assertEqual(states(d),[('发链接','已办')])
        d=self.run_turns('我会发链接，也会寄合同','合同已寄','链接已发。','没成功')
        self.assertEqual(states(d),[('发链接','未办'),('寄合同','已办')])
        d=self.run_turns('我会发链接，也会寄合同','链接已发，合同已寄。','没成功')
        self.assertEqual(states(d),[('发链接','已办'),('寄合同','已办')])
        self.assertTrue(d['review_queue'])

    def test_current_result(self):
        for update in ('现在链接已发。','目前我已经发了链接','我刚刚把链接发出去了','链接现在已发',
                       '刚才我发出了链接','现在，链接已发。','现在链接已发送。'):
            with self.subTest(update=update):
                d=self.run_turns('我会发链接','链接没发',update)
                self.assertEqual(states(d),[('发链接','已办')])
                self.assertEqual([h['kind'] for h in d['tasks'][0]['history']],['承诺','未办','已办'])
                self.assertIn('收件结果另核',d['tasks'][0]['next'])
        for update in ('>现在链接已发。','现在合同已发。','现在链接已发吗？','他说现在链接已发。',
                       '现在我打算发链接','现在链接只发了一半','如果现在链接已发，记得告诉我。','现在我会发链接吗？'):
            with self.subTest(update=update):
                self.assertEqual(states(self.run_turns('我会发链接','链接没发',update)),[('发链接','未办')])

    def test_latest_conflict(self):
        for update in ('现在链接好像已发。','现在链接发没发我不确定','现在链接可能没发。','我不确定链接有没有发成功'):
            seq=('我会发链接，也会寄合同','链接没发',update)
            d=self.run_turns(*seq)
            self.assertEqual(states(d),[('发链接','待核'),('寄合同','承诺')])
            self.assertEqual(d['tasks'][0]['history'][-1]['mid'],d['review_queue'][-1]['mid'])
            self.assertIn('发链接',d['next_step'])
            newer=self.run_turns(*seq,'刚刚链接已发')
            self.assertEqual(states(newer),[('发链接','已办'),('寄合同','承诺')])

    def test_boundary_incremental_outcomes(self):
        from test_review_wechat import msg
        p=dict(P,period='2026-Q1',coverage={m:dict(status='已对账') for m in rw.span('2026-Q1')})
        rows=[msg('1','我会发合同',when='01-31 23:58'),msg('2','合同已发。',when='01-31 23:59'),
              msg('3','没成功',when='02-01 00:00'),msg('4','现在合同已发。',when='02-01 00:01'),
              msg('5','别再联系我，明白了吗？','person-A',when='02-01 00:02'),
              msg('6','我会寄展册',chat='beta',when='02-01 00:03')]
        cache=prev=None
        for i,row in enumerate(rows):
            prev=clean(self.root,[row],'part'+str(i),previous=prev)
            doc=rw.read(prev,True)
            d,cache=assess(doc,p,cache)
            fresh,expected=assess(doc,p)
            self.assertEqual((d,cache),(fresh,expected))
            self.assertEqual(rw.render(d),rw.render(fresh))
            self.assertEqual(d['tasks'][0]['state'],['承诺','已办','未办','已办','已办','已办'][i])
        self.assertEqual([t['restricted'] for t in d['tasks']],[True,False])
        self.assertEqual(d['pending'],1)
        self.assertEqual(assess(doc,p,cache),(d,cache))

    def test_addressed_channel_pledge(self):
        for act,who,limit in [('明天给你发消息','发消息','请别给我发消息了'),
                              ('到访','上门','请不要上门，听见了吗？'),
                              ('回电话','回电话','请别打电话，难道还不明白吗？')]:
            d=self.run_turns('我会'+act,'>'+limit)
            self.assertEqual(states(d),[(who,'承诺')])
            self.assertTrue(d['tasks'][0]['restricted'])
            self.assertEqual(d['pending'],0)
        for text in ('我会发消息','我会给他发消息','我会上门维修','我会上门吗？','我愿意上门','我会给你发消息，才怪'):
            self.assertFalse(self.run_turns(text)['tasks'],text)

    def test_assignment_or_time(self):
        for sep in ('。','，',''):
            for act,doubt in [('发合同','还没确定是否由我来发'),('回电话','不过不确定能不能回'),
                              ('上门','但是还没确定'),('给你发消息','不过还没有完全敲定')]:
                first='我会'+act
                seq=(first+sep+doubt,) if sep else (first,doubt)
                d=self.run_turns(*seq)
                self.assertFalse(d['tasks'],seq)
                self.assertTrue(d['review_queue'],seq)
                date='只是具体时间还不确定'
                seq=(first+sep+date,) if sep else (first,date)
                d=self.run_turns(*seq)
                self.assertEqual(d['pending'],1,seq)
                self.assertTrue(d['review_queue'],seq)
        for tail in [('>没确定',),('还没确定是否由我来寄',),('还没确定是否由我来发链接',)]:
            d=self.run_turns('我会发合同。',*tail)
            self.assertEqual(states(d),[('发合同','承诺')])
        d=self.run_turns('我会发合同。还没确定是否由我来发链接。')
        self.assertEqual(states(d),[('发合同','承诺')])

    def test_result_unrelated_within_row(self):
        d=self.run_turns('我会发链接','链接已发。电脑开机，没成功。')
        self.assertEqual(states(d),[('发链接','已办')])
        self.assertTrue(d['review_queue'])

    def test_scope_questions_stay_review_only(self):
        d=self.run_turns('>能替我去取乐谱吗？','成。')
        self.assertFalse(d['tasks'])
        self.assertEqual(d['review_queue'][-1]['who'],'本人')
        self.assertIn('单项请求',d['review_queue'][-1]['reason'])
        d=self.run_turns('>我自己去取乐谱行吗？','成。')
        self.assertFalse(d['tasks'])
        self.assertFalse(any(q['who']=='本人' for q in d['review_queue']))
        d=self.run_turns('以前我支持统一着装。','现在我改为反对统一着装。')
        self.assertEqual(len(d['review_queue']),2)
        contrast,=d['contrasts']
        self.assertTrue(contrast['contrast'])
        self.assertIn('实际变化待核',contrast['status'])
        self.assertFalse(any(t['qualified'] for t in d['trends']))
        self.assertEqual(contrast['supports']+contrast['against'],[q['mid'] for q in d['review_queue']])
        self.assertNotIn('统一着装',rw.encode(d).decode())

    def test_explicit_recipient_single_object(self):
        for request,reply,action in [('你能替我取乐谱吗？','成。','取'),('你方便帮我搬布景吗？','没问题','搬'),
                                     ('你可以帮我去领取徽章吗？','好嘞','取')]:
            d=self.run_turns('>'+request,reply)
            task,=d['tasks']
            self.assertEqual((task['owner'],task['state']),('本人','承诺'))
            self.assertTrue(task['subject'].startswith(action+'物件_'))
            self.assertEqual(task['history'][0]['context_mid'],d['timeline'][0]['mid'])
            self.assertNotIn(request,rw.render(d).decode())
        for ask,answer in [('我自己去取乐谱行吗？','成。'),('你能帮我取乐谱吗？','好'),
                           ('你能帮我取乐谱和支架吗？','成。'),('你能帮我取乐谱再送过来吗？','成。'),
                           ('她问你能帮我取乐谱吗？','成'),('你能帮我取乐谱吗？','成？'),
                           ('你能帮我取乐谱吗？','看情况'),('若有时间，你能帮我取乐谱吗？','成')]:
            self.assertFalse(self.run_turns('>'+ask,answer)['tasks'],ask)
        d=self.run_turns('>我自己去取乐谱行吗？','成。')
        self.assertIn('自己办理',d['review_queue'][0]['reason'])
        doc=self.source('>你能帮我取乐谱吗？','成。')
        self.assertFalse(assess(doc,dict(P,coverage={}))[0]['tasks'])

    def test_unlisted_stance_controls(self):
        for second in ('现在我改为反对弹性排班。','>现在我反对统一着装。',
                       '现在我反对统一着装吗？','如果下雨我反对统一着装。','他说我反对统一着装。',
                       '我不再反对统一着装','现在我改为反对统一着装的提议。'):
            d=self.run_turns('以前我支持统一着装。',second)
            self.assertFalse(any(c['contrast'] for c in d['contrasts']),second)
        d=self.run_turns('我赞成轮换值班','现在我反对轮换值班')
        self.assertTrue(d['contrasts'][0]['contrast'])
        self.assertNotIn('轮换值班',rw.render(d).decode())

    def test_once_preserves_restriction(self):
        refusal='以后别再给我发消息'
        scope='这次只准回复一条是否完成。'
        for tail in [('>'+refusal,'>'+scope),('>'+refusal+'，'+scope,)]:
            d=self.run_turns('我会给你发消息',*tail)
            self.assertEqual(list(d['boundaries'].values()),[['消息边界']])
            self.assertTrue(d['tasks'][0]['restricted'])
            self.assertEqual(d['pending'],0)
            q=d['review_queue'][-1]
            self.assertEqual(q['who'],'对方')
            for phrase in ('仅本次','一条','办理结果','截止时间未明','未获代发授权'):
                self.assertIn(phrase,q['reason'])
            self.assertIn('#r'+q['mid'],rw.render(d).decode())
        d=self.run_turns('我会寄合同','>不要再联系我','>本次只能回一句是否收到。')
        self.assertIn('收件情况',d['review_queue'][-1]['reason'])
        self.assertEqual(states(d),[('寄合同','承诺')])
        self.assertTrue(d['tasks'][0]['restricted'])

    def test_open_scope_incremental(self):
        from test_review_wechat import msg
        p=dict(P,period='2026-Q1',coverage={m:dict(status='已对账') for m in rw.span('2026-Q1')})
        rows=[msg('v','以前我支持分时用餐',when='01-31 23:55'),
              msg('x','你能帮我去取餐盒吗？','person-A',when='01-31 23:59'),
              msg('y','成。',when='02-01 00:00'),
              msg('w','现在我改为反对分时用餐',chat='beta',when='02-01 00:01'),
              msg('z','现在我改为反对分时用餐',when='02-02 09:00'),
              msg('late','先等等。','person-A',when='01-31 23:59')]
        memo=prev=None
        for i,row in enumerate(rows):
            prev=clean(self.root,[row],'more'+str(i),previous=prev)
            doc=rw.read(prev,True)
            d,memo=assess(doc,p,memo)
            self.assertEqual((d,memo),assess(doc,p))
            self.assertEqual(d['pending'],int(2<=i<5))
            self.assertEqual(sum(c['contrast'] for c in d['contrasts']),int(i>=4))
            for subject in ('餐盒','分时用餐'):
                self.assertNotIn(subject,rw.encode([d,memo]).decode())

    def test_answers_cli(self):
        doc=self.source('>展览还有件事','我去问问新画展还收不收作品','>谢谢')
        scope=self.root/'scope.json'
        scope.write_bytes(rw.encode(P))
        base=[sys.executable,'-B',str(HERE/'review_wechat.py'),'--local-only','--policy',str(scope),'--report',str(self.path)]
        def run(*args):
            return subprocess.run(base+list(map(str,args)),capture_output=True)
        excerpt=self.root/'snippet'
        self.assertEqual(run('--context',token(doc,1),'--save',excerpt).returncode,0)
        packet=rw.read(excerpt/'context.json')
        a=self.make_sheet(doc)
        self.assertEqual(packet['form']['target'],a['target'])
        answers=self.root/'answers.json'
        answers.write_bytes(rw.encode([a]))
        dest=self.root/'reviewed'
        self.assertEqual(run('--answers',answers,'--save',dest,'--remember').returncode,1)
        self.assertFalse(dest.exists())
        result=run('--answers',answers,'--save',dest)
        self.assertEqual(result.returncode,2)
        self.assertEqual(json.loads(result.stdout)['validated_forms'],1)
        d=rw.read(dest/'review.json')
        self.assertFalse({'tasks','pending','conclusions'} & set(d))
        self.assertIn('校订待核',(dest/'timeline.html').read_text())
        self.assertNotIn('承诺候选',(dest/'timeline.html').read_text())
        self.assertNotIn('新画展',rw.encode(d).decode())
        self.assertFalse((dest/'memory.json').exists())
        self.assertEqual(run('--answers',answers,'--save',dest).returncode,1)
        bad=self.root/'bad'
        answers.write_bytes(rw.encode([dict(a,proof='wrong')]))
        self.assertEqual(run('--answers',answers,'--save',bad).returncode,1)
        self.assertFalse(bad.exists())

    def test_answers_guards(self):
        doc=self.source('>展览还有件事','我去问问新画展还收不收作品','>谢谢')
        a=self.make_sheet(doc)
        for edit in [dict(steps=['保证入选']),dict(steps=['代问成功']),dict(steps=['代问征稿','寄画']),
                     dict(counter='未见'),dict(decision='非承诺'),dict(speech='直述'),dict(steps=[]),
                     dict(speaker='对方'),dict(proof='missing'),dict(refs=[a['target']]),
                     dict(refs=[a['target'],'foreign']),dict(binding='冲突'),dict(self='other')]:
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                assess(doc,clarify_turn.patches(P,[dict(a,**edit)]))
        with self.assertRaises(ValueError):
            clarify_turn.patches(P,[a,a])

    def test_answers_conflict(self):
        for after in ['>不用问了','刚刚开玩笑的','>谢谢'+'啊'*125]:
            doc=self.source('>展览还有件事','我去问问新画展还收不收作品',after)
            with self.assertRaises(ValueError):
                assess(doc,clarify_turn.patches(P,[self.make_sheet(doc)]))
        doc=self.source('>展览还有件事','我去问问新画展还收不收作品','>谢谢')
        p=dict(P,coverage={})
        with self.assertRaises(ValueError):
            assess(doc,clarify_turn.patches(p,[self.make_sheet(doc,policy=p)]))

    def test_answers_negative(self):
        doc=self.source('>要带什么？','我可能会把资料发给你','>好')
        a=dict(self.make_sheet(doc),speech='意愿',counter='有反证',decision='非承诺',steps=[])
        d,_=assess(doc,clarify_turn.patches(P,[a]))
        self.assertEqual(d['review_queue'][0]['assessment']['decision'],'非承诺')
        self.assertFalse(d['tasks'])
        with self.assertRaises(ValueError):
            assess(doc,clarify_turn.patches(P,[dict(a,decision='承诺候选',counter='未见',speech='直述',steps=['发资料'])]))

    def test_answers_relay(self):
        doc=self.source('>帮我把礼堂的门帘挂起来好吗？','交给我吧','>谢谢')
        a=dict(self.make_sheet(doc),speech='承接',binding='上句',counter='未见',steps=['挂门帘'])
        d,_=assess(doc,clarify_turn.patches(P,[a]))
        self.assertFalse(d['tasks'])
        self.assertEqual(d['review_queue'][1]['assessment']['steps'],['挂门帘'])
        with self.assertRaises(ValueError):
            assess(doc,clarify_turn.patches(P,[dict(a,binding='本句')]))


if __name__=='__main__':
    unittest.main()
