"""Public output contract. All conversations generated locally."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
import re

from test_review_wechat import clean, command, load, msg, rw, HERE
from test_semantic_turns import lines, P
from test_primary import cli, walk, rows, ref, reply

FORBIDDEN={'state','restricted','pending','tasks','next','next_step','conclusions','conclusion',
           'assessment','decision','changes','changed_tasks','changed_findings','findings','daily',
           'memo','actions','history','trends','inference','boundaries','as_of','qualified','host_review',
           'proposal','reviewed','comparison','contrasts','done','remind','complete','source_hints'}


class History(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def safe(self,obj):
        if isinstance(obj,dict):
            self.assertFalse(FORBIDDEN.intersection(obj))
            for v in obj.values():
                self.safe(v)
        if isinstance(obj,list):
            for x in obj:
                self.safe(x)

    def surfaces(self,src,tag,policy=P,prior=None):
        import subprocess,sys
        status=command(self.root,src,policy,tag,prior)
        self.assertIn(status.returncode,(0,2),status.stderr)
        result=subprocess.run([sys.executable,'-B',str(HERE/'review_wechat.py'),'--daily','--local-only',
                               '--policy',str(self.root/'policy.json'),'--report',str(src)],capture_output=True)
        self.assertIn(result.returncode,(0,2))
        daily=json.loads(result.stdout)
        preview=json.loads(status.stdout)
        saved=load(self.root,tag)
        folder=self.root/tag
        cache=rw.read(folder/'memory.json',True)
        self.assertEqual(set(cache),{'format','scope','months','observed'})
        self.assertTrue(all(re.fullmatch('[a-f0-9]{64}',x) for x in cache['months'].values()))
        page=(folder/'timeline.html').read_text()
        for packet in [daily,preview,saved]:
            self.assertIn('未经上下文核实',packet['notice'])
            self.assertIn('不得据此行动',packet['notice'])
        self.safe([daily,saved,preview,cache])
        for bad in ['不重复提醒','可联系','回看与下一步','本期判断','已办','已完成','已接手','停止提醒','本人待核行动','已收到']:
            self.assertNotIn(bad,page+str(daily)+str(saved)+str(preview))
        self.assertIn('未经上下文核实',page.split('</header>')[0])
        self.assertTrue(set(re.findall('href="#([^"]+)"',page))<=set(re.findall('id="([^"]+)"',page)))
        sources={s['token']:s['position'] for m in rw.read(src,True)['messages'] for s in m['sources']}
        for month,group in saved['months'].items():
            shown=daily['months'][month]
            self.assertEqual(shown['coverage'],group['coverage'])
            self.assertEqual(len(group['rows']),len(shown['rows']))
            for a,b in zip(group['rows'],shown['rows']):
                for k in ['time','mid','chat','who','sources','verify','flags']:
                    self.assertEqual(a[k],b[k])
                self.assertTrue(a['verify'])
                self.assertTrue(a['topics'] or a['flags'])
                self.assertIn(a['time'][:10],page)
                self.assertIn(a['chat'],page)
                self.assertIn(a['mid'],page)
                for token,position in a['sources']:
                    self.assertEqual(sources[token],position)
                    self.assertIn(token,page)
                    self.assertIn(position,page)
        return saved

    def test_plain_and_adverse(self):
        for i,seq in enumerate([
            ('我会回电话。','>别再打给我，听到了没？'),
            ('我会回电话。','>等我下班后再说。'),
            ('我会发合同。','合同已发。','撤回上句，附件是空的。'),
            ('我会发合同。','合同已发。','发错地址了。'),
            ('我会发合同。','合同已发。','>合同我收到了。'),
            ('我会发合同。','合同已发。','>误会了，是上一版。','新文件发出去了。'),
            ('>我想再见面。','>不再见面了。','>我说的是工作。')]):
            name=str(i)
            report=self.surfaces(clean(self.root,lines(*seq),'sample'+name),'out'+name)
            evidence=report['months']['2026-01']['rows']
            self.assertEqual(len(evidence),len(seq))
            self.assertIn(['回电话','发合同','见面'][0 if i<2 else 2 if i==6 else 1],evidence[0]['topics'])
            self.assertEqual(evidence[-1]['who'],'对方' if seq[-1].startswith('>') else '本人')
            self.assertEqual(evidence[-1]['previous_mid'],evidence[-2]['mid'])

    def test_late_change_and_old_cache(self):
        p=dict(P,period='2026-01:2026-02',coverage={m:{'status':'已对账'} for m in ['2026-01','2026-02']})
        a=clean(self.root,lines('我会发文件。','文件已发。'),'start')
        self.surfaces(a,'initial',p)
        b=clean(self.root,[msg('k','没有发出去。',when='02-01 20:00')],'extra',a)
        inc=self.surfaces(b,'inc',p,'initial')
        full=self.surfaces(b,'full',p)
        self.assertEqual(inc.pop('changed_months'),['2026-02'])
        full.pop('changed_months')
        self.assertEqual(full,inc)
        self.assertEqual((self.root/'full'/'timeline.html').read_bytes(),(self.root/'inc'/'timeline.html').read_bytes())
        stale=rw.read(self.root/'initial'/'memory.json',True)
        stale['conclusions']={'bad':'old'}
        target=self.root/'stale'
        target.mkdir()
        (target/'memory.json').write_bytes(rw.encode(dict(stale,sha256=rw.code(stale))))
        self.assertEqual(command(self.root,b,p,'bad','stale').returncode,1)
        self.assertFalse((self.root/'bad').exists())

    def test_evidence_is_separate(self):
        source=clean(self.root,lines('>能发座位图吗？','我会发座位图。','座位图已发。','>附件里只有旧图。'))
        self.surfaces(source,'aux')
        batch,_,_,errors=rw.extract(rw.read(source,True),P)
        packet=rw.review(batch,P,errors)
        self.safe(packet)
        self.assertEqual(len(packet['months']['2026-01']['rows']),4)
        self.assertIn('不得据此行动',packet['notice'])
        self.assertTrue(all('topics' in q for q in packet['review_queue']))
        policy=dict(P,chats={'private:alpha':'person-A'},reading=dict(processor='当前托管助手',
            purpose='收到本次座位图了吗？',destination='本人私密答复',local_file=True,verbatim=True,
            characters=40,rows=2,report_sha256=rw.read(source)['sha256'],
            **{'from':'2026-01-01T00:00:00','until':'2026-02-01T00:00:00'}))
        pages=walk(self.root,source,policy)
        ask,take,sent,issue=rows(pages)
        item=dict(topic='座位图',answer='对方提出请求，你答应并自述已发，对方反馈仅见旧图。',
                  conditions='只核原话。助手没有获准发图。',counter='旧图不能证实新版收到。',
                  unknown='新版是否送达未知。',refs=[ref(ask,'能发座位图吗'),ref(take,'我会发座位图'),
                  ref(sent,'座位图已发'),ref(issue,'只有旧图','反证')])
        answer=reply(pages,[item])
        checked=cli(self.root,source,policy,reply=answer)
        self.assertEqual(checked['items'][0]['answer'],item['answer'])
        self.assertEqual(len(checked['items'][0]['refs']),4)
        cli(self.root,source,policy,reply=dict(answer,send=True),fail=True)
        cli(self.root,source,policy,reply=dict(answer,pages=answer['pages'][:1]),fail=True)
        self.assertEqual(set((self.root/'aux').iterdir()),{self.root/'aux'/x for x in
                         ('timeline.html','memory.json','review.json')})


if __name__=='__main__':
    unittest.main()
