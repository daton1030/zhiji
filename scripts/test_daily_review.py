"""Synthetic daily use through both CLIs, without real accounts or model calls."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from test_semantic_turns import P, HERE, clean, lines, rw, msg


class Daily(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.policy=self.root/'policy.json'
        self.policy.write_bytes(rw.encode(P))

    def prepare(self,*dialogue):
        self.use_rows(lines(*dialogue))

    def use_rows(self,rows):
        self.src=clean(self.root,rows,"fixture"+str(len(list(self.root.iterdir()))))
        self.before={p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def read(self,*args,output=False,answer=None,fail=False):
        cmd=[sys.executable,'-B',str(HERE/'review_wechat.py'),'--local-only','--policy',str(self.policy),'--report',str(self.src)]
        if not output:
            cmd.append('--daily')
        if answer is not None:
            cmd+=['--answers','-']
        r=subprocess.run(cmd+list(args),capture_output=True,input=rw.encode(answer) if answer is not None else b'')
        self.assertIn(r.returncode,(1,) if fail else (0,2),r.stderr)
        if not output:
            self.assertEqual(self.before,{p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        if fail:
            self.assertFalse(r.stdout)
            return r.stderr.decode()
        return json.loads(r.stdout)

    def hypotheses(self,answer=None):
        # Keep the old semantic assertions at the internal layer. Separately exercise the
        # actual CLI for each dialogue and compare every source, including unmatched rows.
        public=self.read(answer=answer)
        p=rw.read(self.policy)
        if answer is not None:
            p=rw.clarify_turn.patches(p,answer)
        labels,texts={},{}
        months,_,_,errors=rw.extract(rw.read(self.src,True),p,labels=labels,daily_texts=texts)
        self.assertNotIn('pending',public)
        self.assertNotIn('conclusions',public)
        self.assertIn('不得据此行动',public['notice'])
        for m,b in months.items():
            rows=public['months'][m]['rows']
            self.assertEqual([r['sources'] for r in rows],[r['sources'] for r in b['rows']])
            self.assertTrue(all(x['verify'] and 'actions' not in x for x in rows))
        d=rw._rule_hypotheses(months,p,errors)
        cards,host=rw.daily_review._rule_cards(d,rw.BLOCKS,labels)
        rw.daily_review._rule_supplement(cards,months,texts,errors,labels)
        return dict(conclusions=cards,host_review=host,pending=d['pending'])

    def test_scope_reversal(self):
        for condition in ['节假日','工作日']:
            self.prepare('我赞成延后关门。','>再想想。','我只在'+condition+'支持延后关门。',
                         '工作日我按原时间关门。','>我赞成每天延后关门。')
            d=self.hypotheses()
            c,=[x for x in d['conclusions'] if x['section']=='主张与个案']
            self.assertEqual([x['locations'][0]['position'] for x in c['evidence']],['item:3','item:4'])
            self.assertTrue(all(x['who']=='本人' for x in c['evidence']))
            self.assertIn(condition,c['conclusion'])
            self.assertEqual('有出入' in c['conclusion'],condition=='工作日')
            self.assertNotIn('每天',c['conclusion'])
            self.assertEqual(d['pending'],0)

    def test_nonqueued_trace(self):
        rows=lines('我支持提前集合。','>好。','今天天晴。','上次集合是在桥边。','>集合我也到了。')
        rows.extend([msg('b','集合在别处。',chat='beta'),msg('out','集合另说。',when='02-01 11:44')])
        self.use_rows(rows)
        scope=self.read('--locate')
        self.assertNotIn('天晴',str(scope))
        people={r['locations'][0]['position']:r for r in scope['positions']}
        self.assertNotIn('item:7',people)
        mid=people['item:1']['mid']
        links=self.read('--trace',mid,'--span','5','7')
        self.assertTrue(links['read_only'])
        self.assertEqual([x['mid'] for x in links['related']],[people['item:4']['mid']])
        self.assertNotIn('桥边',str(links))
        off=links['related'][0]['mid']
        self.assertNotIn(off,[x['mid'] for x in self.hypotheses()['host_review']])
        self.assertEqual(self.read('--trace',off)['excerpt'],'上次集合是在桥边。')
        self.assertNotIn('form',self.read('--trace',off))
        for args in (('--trace',mid,'--span','-1','5'),('--trace',mid,'--span','0','100'),
                     ('--trace',mid,'--context',mid),('--locate','--span','0','1')):
            self.read(*args,fail=True)
        self.read('--trace',mid,answer=[],fail=True)
        self.read('--trace',mid,output=True,fail=True)
        self.read('--trace',mid,'--save',str(self.root/'not-written'),fail=True)
        self.assertIn('missing',self.read('--trace','out-of-scope'))

    def test_missing_impact(self):
        rows=lines('我会发合同。','>图像未读','不应显示的内容','冲突文字一','冲突文字二')
        rows[1]['type']='image'
        rows[2]['status']='recalled'
        rows[4]['msg_id']=rows[3]['msg_id']
        self.use_rows(rows)
        d=self.hypotheses()
        card,=d['conclusions']
        self.assertIn('发合同',card['conclusion'])
        self.assertIn('不能排除',card['gap'])
        loc=self.read('--locate')
        for row in loc['positions'][1:]:
            self.assertFalse(row['readable'])
            result=self.read('--trace',row['mid'])
            self.assertIn('missing',result)
            self.assertNotIn('excerpt',result)
            self.assertNotIn('form',result)
        self.assertNotIn('不应显示',str(loc)+str(d))

    def test_bound_to_scope(self):
        rows=lines('我会发合同。','>行。')
        rows.append(msg('private','另一会话的发言。',chat='beta'))
        self.use_rows(rows)
        prior=self.read('--locate')['positions']
        foreign=next(x['mid'] for x in prior if x['locations'][0]['position']=='item:3')
        self.policy.write_bytes(rw.encode(dict(P,chats={'private:alpha':'person-A'})))
        self.use_rows(rows)
        self.assertEqual(len(self.read('--locate')['positions']),2)
        self.assertNotIn('excerpt',self.read('--trace',foreign))
        self.assertIn('missing',self.read('--trace',foreign))

    def test_steps_and_choices(self):
        for x,status in [('我排好版了。','已完成'),('我还没排完版。','未完成')]:
            self.prepare('>传单谁处理？','我只接排版。','>校对归我。',x,'>先别发。')
            d=self.hypotheses()
            titles=[c['conclusion'] for c in d['conclusions']]
            self.assertIn('本人自述排版'+status,titles)
            self.assertIn('对方自述负责校对',titles)
            self.assertEqual(d['pending'],0)
        for option in ['剪辑','配音']:
            self.prepare('>你来'+option+'还是翻译？','成')
            d=self.hypotheses()
            item,=[c for c in d['conclusions'] if c['section']=='两项未分清']
            self.assertIn(option,item['conclusion'])
            self.assertIn('翻译',item['conclusion'])
            self.assertEqual(d['pending'],0)

    def test_scope_filter(self):
        self.prepare('我只在下午支持提前开会。','>下午我按原时间开会。','下午我按原时间闭馆。','>下午我按原时间开会了。')
        self.assertFalse(any(c['section']=='主张与个案' for c in self.hypotheses()['conclusions']))
        self.prepare('我不确定是否只在上午支持延后集合。','上午我按原时间集合。')
        self.assertFalse(any(c['section']=='主张与个案' for c in self.hypotheses()['conclusions']))

    def test_work_does_not_authorize_send(self):
        for answer in ['未完成','完成了']:
            self.prepare('我只负责校对。','>我负责剪辑。','我校对'+answer+'。','>先别发。')
            d=self.hypotheses()
            self.assertTrue(any('本人自述校对'+('未完成' if answer=='未完成' else '已完成') in x['conclusion'] for x in d['conclusions']))
            self.assertTrue(any('暂缓' in x['conclusion'] and '全面禁联' in x['limit'] for x in d['conclusions']))
            self.assertEqual(d['pending'],0)

    def test_scoped_host(self):
        self.prepare('>明早的分享谁来主持？','算我一个，开场和串场都归我。')
        q,=self.hypotheses()['host_review']
        pack=self.read('--context',q['mid'])
        self.assertEqual([x['excerpt'] for x in pack['window']],['明早的分享谁来主持？','算我一个，开场和串场都归我。'])
        ans=dict(pack['form'],speech='承接',binding='上句',counter='未见',
                 refs=[x['token'] for x in pack['window']],decision='承诺候选',steps=['主持开场','负责串场'])
        result=self.hypotheses(answer=[ans])
        self.assertEqual((result['pending'],result['host_review']),(0,[]))
        card,=result['conclusions']
        self.assertIn('主持开场、负责串场',card['conclusion'])
        self.assertEqual([x['mid'] for x in card['evidence']],[x['mid'] for x in pack['window']])
        for wrong in (dict(ans,steps=['主持开场','主持全场']),dict(ans,proof='a'*64),dict(ans,speaker='对方')):
            self.read(answer=[wrong],fail=True)
        self.assertEqual([q],self.hypotheses()['host_review'])

    def test_view_and_practice(self):
        self.prepare('以前我支持纸质存档。','这次我没用纸质存档。','现在我反对纸质存档。','>我这次用了纸质存档。')
        result=self.hypotheses()
        card,=[x for x in result['conclusions'] if x['section']=='观点与行动']
        self.assertIn('纸质存档',card['conclusion'])
        self.assertIn('前后说法不同',card['conclusion'])
        self.assertEqual([x['meaning'] for x in card['evidence']],['支持','自述未做','持相反或保留意见'])
        self.assertEqual(result['pending'],0)

    def test_boundary(self):
        self.prepare('我会回电话。','我会发合同。','>不要再给我打电话，明白了吗？','>这次只准回复一条是否完成。')
        d=self.hypotheses()
        self.assertEqual(d['pending'],1)
        phone,=[c for c in d['conclusions'] if '回电话' in c['conclusion']]
        self.assertIn('暂停',phone['limit'])
        self.assertEqual(phone['evidence'][-1]['who'],'对方')
        self.assertTrue(any('内容限办理结果' in c['limit'] for c in d['conclusions']))

    def test_narrow_answer(self):
        self.prepare('>能不能帮我把进场须知检查一下？','没问题，收工前给你回话。')
        card,=self.hypotheses()['conclusions']
        self.assertIn('仅限答复',card['limit'])
        self.assertEqual(len(card['evidence']),2)

    def test_read_only(self):
        self.prepare('>明天能帮我取一下彩旗吗？','我来取。','彩旗已取到手了。')
        d=self.hypotheses()
        c,=d['conclusions']
        self.assertIn('取彩旗',c['conclusion'])
        self.assertEqual(len(c['evidence']),3)
        self.assertIn('不推断收件',c['limit'])
        mid=c['evidence'][-1]['mid']
        pack=self.read('--context',mid)
        self.assertEqual((pack['queued'],len(pack['window'])),(False,1))
        self.assertNotIn('form',pack)
        self.assertIn('取彩旗',str(self.read()['months']))
        dest=self.root/'save'
        self.read('--save',str(dest),fail=True)
        self.read('--context','unknown',fail=True)
        self.assertNotIn('彩旗',str(self.read(output=True)))
        self.read('--save',str(dest),output=True)
        page=(dest/'timeline.html').read_text()
        report=(dest/'review.json').read_text()
        self.assertNotIn('彩旗',page+report)
        self.assertIn('历史线索',page)
        self.assertTrue(json.loads(report)['months']['2026-01']['rows'])
        self.assertIn('href="#r'+mid+'"',page)
        self.assertTrue(set(re.findall('href="#([^"]+)"',page))<=set(re.findall('id="([^"]+)"',page)))

    def test_installments(self):
        self.prepare('我先打印展板，再送给你。','展板打印好了。','>展板不用送了。')
        d=self.hypotheses()
        first,second=d['conclusions']
        self.assertIn('打印展板，承担者自述已完成',first['conclusion'])
        self.assertIn('送展板，这一步已提出取消',second['conclusion'])
        self.assertEqual(d['pending'],0)
        self.assertEqual(first['evidence'][0]['mid'],second['evidence'][0]['mid'])
        self.assertEqual(second['evidence'][-1]['who'],'对方')

    def test_actual_intention(self):
        self.prepare('>我想再见面','>如果有空我愿意见面','>我们见面了','>我不愿意见面')
        cards=self.hypotheses()['conclusions']
        row,=[x for x in cards if x['section']=='意愿与行动']
        self.assertIn('行动自述，随后明确不愿',row['conclusion'])
        self.assertIn('不能推断',row['limit'])
        self.assertIn('有前提',[e['meaning'] for e in row['evidence']])
        self.assertTrue(any('明确拒绝见面' in c['conclusion'] for c in cards))

    def test_inquiry_limit(self):
        self.prepare('我会帮你问问还有没有名额。','>太好了。')
        c,=self.hypotheses()['conclusions']
        self.assertIn('只承诺询问',c['limit'])

    def test_version_and_call(self):
        prefix=('我会发清单。','我会回电话。','清单已发。')
        for amendment,after,expected,phone,pending in [
            ('我刚发现，发的是旧稿。','>电话就不用回了，只请补一下清单新版。','请求补新版','本次不用回电',0),
            ('>你发的是旧清单，新版没收到。','>我在开会，电话就不要打了。','称未收到新版','暂缓本次电话',0),
            ('我发的是旧清单。','>清单先别发了，只回个电话就行。','暂缓发送','仍提及回电',1),
            ('>收到清单了。','>电话还是要回的。','称已收到','仍提及回电',1)]:
            self.prepare(*prefix,amendment,after)
            d=self.hypotheses()
            one,two=[x for x in d['conclusions'] if x['section']=='逐件进展']
            self.assertIn(expected,one['conclusion'])
            self.assertIn(phone,two['conclusion'])
            self.assertEqual(d['pending'],pending)
            self.assertNotIn('全面禁联',str(d))
            self.assertEqual([x['locations'][0]['position'] for x in two['evidence']],['item:2','item:5'])
            self.assertEqual([x['locations'][0]['position'] for x in one['evidence']][:3],['item:1','item:3','item:4'])
            target=self.root/('report'+str(len(list(self.root.iterdir()))))
            self.read('--save',str(target),output=True)
            page=(target/'timeline.html').read_text()
            self.assertNotIn(expected,page)
            self.assertNotIn(phone,page)
            for e in one['evidence']+two['evidence']:
                self.assertIn(e['mid'],page)
            self.assertTrue(set(re.findall('href="#([^\"]+)"',page))<=set(re.findall('id="([^\"]+)"',page)))

    def test_pickup_scope(self):
        for end,word in [('>相机我已经请同事去拿了，你不必跑一趟了。','不用再跑'),
                         ('>我让朋友去取相机了，你不用去了。','不用再跑'),
                         ('>等我确认后再拿，先不要去。','先不去取'),
                         ('我到现场了。','是否取到'),('相机取好了。','未证明交付')]:
            self.prepare('>你能帮我去取相机吗？','行。',end)
            t,=[c for c in self.hypotheses()['conclusions'] if c['section']=='逐件进展']
            self.assertIn(word,t['conclusion'])
            self.assertEqual(len(t['evidence']),3)

    def test_receipt_feedback(self):
        for reply,result in [('>还没收到。','对方称未收到'),('>已经收到了。','对方称已收到')]:
            self.prepare('我会发文件。','文件已发。',reply)
            t,=self.hypotheses()['conclusions']
            self.assertIn(result,t['conclusion'])
            self.assertIn('自述已发出',t['conclusion'])
            self.assertIn('推定',t['limit'])
            self.assertEqual(t['evidence'][-1]['who'],'对方')

    def test_separate_tasks(self):
        self.prepare('我会发合同。','我会回电话。','合同已发。','不对，合同发送失败了。')
        d=self.hypotheses()
        printout=[c['conclusion'] for c in d['conclusions']]
        self.assertEqual(len(printout),2)
        self.assertIn('未完成',printout[0])
        self.assertIn('未见确定结果',printout[1])
        self.assertEqual(len(d['conclusions'][0]['evidence']),3)


if __name__=='__main__':
    unittest.main()
