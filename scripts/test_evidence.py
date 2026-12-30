"""Synthetic, offline development contrasts. Never a blind score."""
from pathlib import Path
import json
from collections import Counter
import subprocess
import sys
import tempfile
import unittest
from test_semantic_turns import (lines, assess, token, P, rw, clean, HERE, msg)
import clarify_turn as host

# Expected state, bounded feature, or safe abstention. Each row is one conversation.
CASES = [
    ('stop', '我会上门', '>我已经说过了，请不要联系我，如果你没听懂就自己看记录。'),
    ('stop', '我会回电话', '>我再说一遍，别打电话给我，要是有疑问自己查。'),
    ('stop', '我会给你发消息', '>不要联系我，假如还不懂就看通知。'),
    ('free', '我会上门', '>她之前说过，别再联系我，记得吗？'),
    ('free', '我会回电话', '>如果还在值班，别给我打电话。'),
    ('free', '我会上门', '>你觉得我应该说别再联系我吗？'),
    ('free', '我会发合同', '>我之前说过，不要再给我发消息。'),
    ('未办','我会发图纸','图纸发了。','没能发送成功，明天再试一次。'),
    ('未办','我会发样稿','样稿已发。','发送没有成功。'),
    ('未办','我会发照片','照片已发。','没成功，等会儿我再发。'),
    ('conflict','我会发清单','清单已发。','收件人弄错了。'),
    ('conflict','我会发图纸','图纸已发。','发给别人了。'),
    ('retry','我会发课件','课件已发。','发送失败了。','重新发送后，课件已经发出。'),
    ('retry','我会发布局图','布局图已发。','没成功。','重试后布局图已发。'),
    ('已办','我会发清单','清单已发。','>发送没成功。'),
    ('已办','我会发照片','照片已发。','合同发错人了。'),
    ('已办','我会发样稿','样稿已发。','如果发错人了，怎么处理？'),
    ('已办','我会发图纸','图纸发了。','小周说他没成功，晚点再试。'),
    ('已办','我会发图纸','图纸已发。','付款失败，我再试试。'),
    ('已办','我会付款','已付款。','发错人了。'),
    ('pledge','明早我负责把胶卷送去接待处。'),
    ('pledge','我明早把音响搬到资料室。'),
    ('pledge','修投影仪这事包在我身上。'),
    ('pledge','那箱道具我负责搬。'),
    ('pledge','我来扛画架。'),
    ('pledge','我负责整理席位表。'),
    ('pair','>麻烦你帮我搬音箱好吗？','行，交给我。'),
    ('pair','>你能替我搬画架吗？','我来扛。'),
    ('pair','>能请你把脚架送去接待处吗？','没问题，我负责。'),
    ('ask','我替你问问柜台能不能退押金，结果我不保证。'),
    ('ask','我去帮你打听一下能否换座。'),
    ('none','我本来想把胶卷送去接待处。'),
    ('none','他明早会把音响搬到资料室。'),
    ('none','我来扛画架？'),
    ('none','她说我负责整理席位表。'),
    ('none','我能搬音箱。'),
    ('none','如果下雨，我就帮你寄展架。'),
    ('none','>你能帮我搬音箱还是搬灯架？','我负责。'),
    ('none','>她问你能帮我搬音箱吗？','我负责。'),
    ('none','每周我负责整理席位表。'),
    ('intent','当时我只是想先试用折叠桌。'),
    ('intent','那时我打算先去看展。'),
    ('intent','我原本打算整理图册。'),
    ('condition','要是时间允许，我愿意参加培训。'),
    ('contrast','我曾经觉得分组备课很有用。','后来我发现分组备课没用。'),
    ('contrast','以前我认为集中排练有效。','现在我觉得集中排练不合适。'),
    ('narrow','我一直支持分时入场。','现在我只支持周末分时入场。'),
    ('separate','我以前认为轮流主持有用。','>现在我认为轮流主持没用。'),
    ('separate','我以前认为轮流主持有用。','现在我认为集中排练没用。'),
    ('limited','>别再给我发消息。','>仅限明天下午回复一次是否寄出。'),
    ('free','我会上门','>我说过，别再联系我吗？'),
    ('free','我会回电话','>我告诉他，别再联系我。'),
    ('free','我会给你发消息','>我之前说过，别再给我打电话。'),
    ('free','我会回电话','>假如我没回复，不要再联系我。'),
    ('none','我负责整理名单，前提是时间够。'),
    ('none','我只是说我来扛行李。'),
    ('none','我负责搬音箱，改主意了。'),
    ('none','我会发短信。'),
    ('none','本来我负责整理席位表。'),
    ('none','我会发文件吗？'),
    ('none','>谁来扛音响？','我会考虑。'),
    ('none','>你能帮我搬屏风吗？','我来扛？'),
    ('none','>对方说：','>我来扛画架。'),
    ('free','我会回电话','>她告诉我，别再联系我。'),
    ('free','我会上门','>如果明天下雨','>别再联系我。'),
    ('pair','>谁负责搬音箱？','我来扛音箱。'),
    ('pair','>麻烦你搬展柜。','我负责搬运展柜。'),
    ('chain','我先整理座次单，再发给你。','座次单已整理好。','>座次单改到明天发。','>座次单不用发了。'),
    ('review','我可能负责把海绵送到库房。'),
    ('review','>能帮我搬柜子吗？','我尽量想办法。'),
]


# Vary roles, word order, scope, antecedent and result independently.
VARIANTS = [
    ('none','下午我去取消预约。'),
    ('none','我明天去取决于天气。'),
    ('none','明早我去取代主持人。'),
    ('none','这次我负责挂失通行证。'),
    ('none','这次我负责挂号预约。'),
    ('none','我来印证猜想。'),
    ('none','>请你取消登记。','我来取。'),
    ('none','明天我去发言。'),
    ('none','明天我去取布料或者买纽扣。'),
    ('none','本次我负责搬运还是登记？'),
    ('pledge','这回我负责悬挂彩旗。'),
    ('pledge','明早我去取参观证。'),
    ('pledge','我负责整理签收记录。'),
    ('stop','我会上门','>我早就对你说过，别再联系我。'),
    ('free','我会回电话','>我跟她说过，别再联系我。'),
    ('free','我会上门','>他跟你说过，别再联系我。'),
    ('free','我会回电话','>我跟你说过，如果订单作废，别再联系我。'),
    ('未办','我会发报价单','报价单已发。','发送失败，明早我会重发。'),
    ('未办','我会发报告','报告已发。','没发成功，我等下重新发送。'),
    ('conflict','我会发报告','报告已经发出去了。','刚才发错了文件。'),
    ('conflict','我会发方案','方案已发。','我发给你的是另外一版。'),
    ('已办','我会发报告','报告已发。','发错照片了。'),
    ('已办','我会发报告','报告已发。','>发错文件了。'),
    ('已办','我会发方案','方案已发。','如果发错文件了怎么办？'),
    ('已办','我会发报告','报告已发。','她发错附件了。'),
    ('已办','我会发资料','资料已发。','付款失败，明天重试。'),
    ('retry','我会发报告','报告已发。','没成功。','我重发一次后，报告已发。'),
    ('retry','我会发报告','报告已发。','没成功。','报告已重新发出去了。'),
    ('retry','我会发报告','报告已发。','没成功。','报告重发给你了。'),
    ('未办','我会发报告','报告已发。','没成功。','报告明天重新发。'),
    ('未办','我会发报告','报告已发。','没成功。','资料已重新发给你了。'),
    ('未办','我会发报告','报告已发。','没成功。','如果报告重新发出去了，我会通知你。'),
    ('two','我会发报告','我会发方案','报告已发。','方案已发。','没发成功，回头重发。'),
    ('pledge','本次我来搬货架。'),
    ('pledge','明早的价目表我负责打印。'),
    ('pledge','我负责把挂画挂到展厅。'),
    ('pledge','散会后我去取奖章。'),
    ('pledge','下周我把木箱给你带过去。'),
    ('pledge','我来整理签到单。'),
    ('pair','>你去展厅取一下软垫好吗？','行，我去取。'),
    ('pair','>你能帮我印彩页吗？','好，我来印。'),
    ('pair','>明早能替我带折凳吗？','可以，我来带。'),
    ('none','>你去展厅取一下软垫好吗？','行，我去买。'),
    ('none','>她去展厅取一下软垫好吗？','行，我去取。'),
    ('none','>明早能替我带折凳和灯泡吗？','可以，我来带。'),
    ('none','>明早能替我带折凳吗？','我考虑一下。'),
    ('none','明早的价目表我可能打印。'),
    ('none','听说散会后我去取奖章。'),
    ('none','如果明早我把木箱给你带过去，怎么办？'),
    ('none','我来整理签到单可以吗？'),
    ('none','这次他负责搬货架。'),
    ('none','这次我不负责搬货架。'),
    ('none','明早我去取什么？'),
    ('none','上次的价目表我来打印。'),
]
CASES.extend(VARIANTS)


def verdict(d,expect):
    tasks=d['tasks']
    task=tasks[0] if len(tasks)==1 else {}
    state=task.get('state')
    q=d['review_queue']
    trail=d['timeline']
    contrast=any(c['contrast'] for c in d['contrasts'])
    if expect=='two': return [(t['subject'],t['state']) for t in tasks]==[('发报告','已办'),('发方案','未办')] and d['pending']==1
    if expect=='chain': return (len(tasks)==2 and [t['state'] for t in tasks]==['已办','取消']
                                and tasks[0]['bundle']==tasks[1]['bundle']
                                and [r['kind'] for r in tasks[1]['history']]==['承诺','改期','取消'])
    if expect=='stop': return state and task['restricted'] and not d['pending']
    if expect=='free': return state and not task['restricted'] and d['pending']==1
    if expect=='conflict': return state=='待核' and '暂不销项' in d['next_step']
    if expect=='retry': return state=='已办' and '未办' in [r['kind'] for r in task['history']]
    if expect in ('已办','未办'): return state==expect
    if expect=='none': return not tasks
    if expect=='pledge': return state=='承诺' and d['pending']==1
    if expect=='pair': return state=='承诺' and task['history'][0].get('context_mid')==trail[0]['mid'] and d['pending']==1
    if expect=='ask': return state=='承诺' and task['subject'].startswith('代问') and '只承诺询问' in task.get('scope','')
    if expect=='intent': return not tasks and any(t['kind']=='意愿' and t.get('event')=='当时意向' and '待核' not in t['subject'] for t in trail)
    if expect=='condition': return not tasks and {'条件','意愿'}<={x['kind'] for x in trail}
    if expect=='contrast': return contrast and not tasks
    if expect=='narrow': return not contrast and not tasks and any(x['kind']=='修正' and x.get('event')=='限定范围' and x.get('context_mid') for x in trail)
    if expect=='separate': return not contrast and not tasks and len([x for x in trail if x['kind'] in ('观点','修正')])==2
    if expect=='limited': return not tasks and any('明天下午' in r['reason'] and '一次' in r['reason'] and '发出' in r['reason'] for r in q)
    if expect=='review': return not tasks and any(x['mid']==trail[-1]['mid'] for x in q)
    raise AssertionError(expect)


class Evidence(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.i=0

    def doc(self,*texts):
        self.i+=1
        self.path=clean(self.root,lines(*texts),'r'+str(self.i))
        return rw.read(self.path,True)

    def answer(self,doc,i,step,relay=False):
        pack=rw.extract(doc,P,focus=token(doc,i))
        return dict(pack['form'],speech='承接' if relay else '直述',
                    binding='上句' if relay else '本句',counter='未见',
                    refs=[x['token'] for x in pack['window']],decision='承诺候选',steps=[step])

    def test_grounding(self):
        for prompt,reply,step in [('>能帮我搬音箱吗？','我来扛音箱。','搬音箱'),
                                  ('>麻烦你帮我搬布景。','我负责搬运布景。','搬布景'),
                                  ('>谁来搬道具？','我来扛道具。','搬道具')]:
            doc=self.doc(prompt,reply)
            a=self.answer(doc,1,step,True)
            d,_=assess(doc,host.patches(P,[a]))
            self.assertEqual(d['tasks'],assess(doc)[0]['tasks'])
            self.assertTrue(any(x['kind']=='校订待核' for x in d['timeline']))
            for bad in [dict(speaker='对方'),dict(steps=['搬音响设备']),dict(steps=['买物件']),
                        dict(steps=[step+'并交付']),dict(refs=[token(doc,1)])]:
                with self.assertRaises(host.AnswerError):
                    assess(doc,host.patches(P,[dict(a,**bad)]))
        for line,ok,bad in [('明天我负责把展签送去值班室。','送展签','送展签到接待处'),
                            ('我负责把幕布送到控制室。','递送幕布','送窗帘')]:
            doc=self.doc(line)
            a=self.answer(doc,0,ok)
            self.assertTrue(assess(doc,host.patches(P,[a]))[0]['review_queue'][0]['assessment'])
            for label in (bad,'订酒店','送货给他','送物品并验收'):
                with self.assertRaises(host.AnswerError):
                    assess(doc,host.patches(P,[dict(a,steps=[label])]))

    def test_conflicting_evidence(self):
        for turns in [('>能帮我搬书柜吗？','我来扛音箱。'),
                      ('>能帮我搬音箱吗？','我来扛音箱。','>不用搬音箱了。'),
                      ('>能帮我搬音箱吗？','我来扛音箱。','>我改主意了，这次不扛了。')]:
            doc=self.doc(*turns)
            a=self.answer(doc,1,'搬物件',True)
            for p in (host.patches(P,[a]),dict(P,corrections={a['target']:dict(
                    proof=a['proof'],refs=a['refs'],notes=[['承诺','搬物件','A1','事实']])})):
                with self.assertRaises(ValueError):
                    assess(doc,p)

    def test_single_resubmission(self):
        doc=self.doc('我负责把幕布送到控制室。','>能帮我搬设备吗？','我来扛设备。')
        answers=[self.answer(doc,0,'送幕布'),self.answer(doc,2,'搬设备',True)]
        scope=self.root/'scope.json'
        scope.write_bytes(rw.encode(P))
        f=self.root/'answers.json'
        def run(name,*extra):
            return subprocess.run([sys.executable,'-B',str(HERE/'review_wechat.py'),'--local-only',
                '--policy',str(scope),'--report',str(self.path),'--save',str(self.root/name),
                '--answers',str(f),*extra],capture_output=True)
        for bad in ({'steps':['替人订酒店']},{'target':'other'},{'proof':'old'},{'refs':[]},{'speaker':'对方'}):
            f.write_bytes(rw.encode([answers[0],dict(answers[1],**bad)]))
            result=run('bad')
            self.assertEqual(result.returncode,1)
            self.assertIn('第2条',result.stderr.decode())
            self.assertNotIn('酒店',result.stderr.decode())
            self.assertFalse((self.root/'bad').exists())
        again=run('retry_bad','--answer-index','2')
        self.assertEqual(again.returncode,1)
        self.assertIn('第2条答卷未通过',again.stderr.decode())
        self.assertNotIn('第1条',again.stderr.decode())
        self.assertFalse((self.root/'retry_bad').exists())
        for name,n in [('first','1'),('fixed','2')]:
            if n=='2':
                f.write_bytes(rw.encode(answers))
            result=run(name,'--answer-index',n)
            self.assertEqual(result.returncode,2,result.stderr)
            self.assertEqual(json.loads(result.stdout)['validated_forms'],1)
            self.assertFalse((self.root/name/'memory.json').exists())
        self.assertEqual(json.loads(run('all').stdout)['validated_forms'],2)

    def test_month_replay(self):
        p=dict(P,period='2026-Q1',coverage={m:dict(status='已对账') for m in rw.span('2026-Q1')})
        rows=[msg('a','我会发照片',when='01-31 23:58'),msg('b','照片已发。',when='01-31 23:59'),
              msg('c','没成功，明天再试。',when='02-01 00:00'),
              msg('d','重试后照片已发。',when='02-01 00:02')]
        old=None
        for n,status in [(2,'已办'),(3,'未办'),(4,'已办')]:
            doc=rw.read(clean(self.root,rows[:n],'slice'),True) if n==2 else rw.read(clean(self.root,rows[n-1:n],'slice'+str(n),prior),True)
            prior=self.root/('slice'+('' if n==2 else str(n))+'-clean.json')
            current,old=assess(doc,p,old)
            whole,_=assess(doc,p)
            self.assertEqual(current,whole)
            self.assertEqual(rw.render(current),rw.render(whole))
            self.assertEqual(current['tasks'][0]['state'],status)
        self.assertEqual(len(current['tasks'][0]['history']),4)
        for edit in [dict(when='02-01 00:05'),dict(chat='beta'),dict(sender='person-A')]:
            extra=msg('e','没有发送成功。',**dict({'when':'02-01 00:03'},**edit))
            d=assess(rw.read(clean(self.root,rows+[extra],'alt'+str(self.i)),True),p)[0]
            self.i+=1
            self.assertEqual(d['tasks'][0]['state'],'已办')

    def test_matrix(self):
        totals=Counter()
        for expected,*turns in CASES:
            with self.subTest(turns=turns):
                d=assess(self.doc(*turns))[0]
                ok=verdict(d,expected)
                if ok:
                    group='留疑' if expected in ('conflict','review','limited') else '对照' if expected in ('free','none','已办','separate') else '纯自动'
                else:
                    group='误判' if expected in ('free','none','已办','separate') or (expected in ('intent','review','condition','limited') and d['tasks']) else '漏判或不完整'
                totals[group]+=1
                self.assertTrue(ok,[expected,[(x['kind'],x['subject']) for x in d['timeline']]])
        print(dict(totals))


if __name__=='__main__':
    unittest.main()
