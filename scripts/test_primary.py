"""Generated cases only. Run python3 -B scripts/test_primary.py."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import review_wechat as rw
from test_review_wechat import msg, POLICY, USER, clean, HERE

PEER='person-A'


def setup(folder,records,tag='synthetic',**opts):
    report=clean(folder,records,tag)
    grant=dict(processor='当前托管助手',purpose='校对这些材料的后续和限制',destination='本人私密答复',
               local_file=True,verbatim=True,characters=100,rows=2,report_sha256=rw.read(report)['sha256'],
               **{'from':'2026-01-01T00:00:00','until':'2026-03-01T00:00:00'})
    grant.update(opts)
    policy=dict(POLICY,period='2026-01:2026-02',chats={'private:alpha':PEER},
                coverage={m:{'status':'已对账'} for m in ['2026-01','2026-02']},reading=grant)
    return report,policy


def cli(root,report,policy,*extra,reply=None,reader='hosted',fail=False):
    cfg=root/'request.json'
    cfg.write_bytes(rw.encode(policy))
    cmd=[sys.executable,'-B',str(HERE/'review_wechat.py'),'--primary','--reader',reader,
         '--local-only','--policy',str(cfg),'--report',str(report)]+list(extra)
    if reply is not None:
        cmd+=['--reply','-']
    before={p:p.read_bytes() for p in root.iterdir() if p.is_file()}
    r=subprocess.run(cmd,input=rw.encode(reply) if reply is not None else b'',capture_output=True)
    assert before=={p:p.read_bytes() for p in root.iterdir() if p.is_file()}
    if fail:
        assert r.returncode==1 and not r.stdout,(r.stdout,r.stderr)
        return r.stderr.decode()
    assert r.returncode in (0,2),r.stderr
    packet=rw.parse(r.stdout.decode())
    assert (r.returncode==2)==packet['gaps']
    return packet


def walk(folder,src,p):
    result=[]
    extra=[]
    while True:
        d=cli(folder,src,p,*extra)
        result.append(d)
        assert d['number']==len(result) and len(result)<=d['total_pages']
        if d['after'] is None:
            assert len(result)==d['total_pages']
            return result
        extra=['--after',d['after']]


def rows(pages):
    return [row for d in pages for row in d['rows']]


def ref(row,quote,use='依据'):
    return dict(mid=row['mid'],who=row['who'],quote=quote,use=use)


def reply(pages,items):
    return dict(scope=pages[0]['scope'],pages=[d['receipt'] for d in pages],items=items)


class Primary(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.data=[msg('f','我来做试音记录。',when='01-02 09:30'),
                   msg('g','预演的不用记，只记正场。',PEER,'02-27 13:00')]
        self.src,self.p=setup(self.root,self.data,rows=1)

    def call(self,*args,**kw):
        return cli(self.root,self.src,self.p,*args,**kw)

    def all(self):
        return walk(self.root,self.src,self.p)

    def sample(self):
        pages=self.all()
        a,b=rows(pages)
        return reply(pages,[dict(topic='试音记录',answer='你接了记录。对方后来把要求缩到正场。',
            conditions='只限正场',counter='预演排除在外。',unknown='没看到交稿凭证。',
            refs=[ref(a,'我来做试音记录。'),ref(b,'只记正场','限定')])])

    def test_relay_scope(self):
        # Synthetic assistant drafts. Verify position, role and scope, not semantics.
        data=[msg('a','请把两张校样交给我。',PEER,'01-30 10:00'),
              msg('b','我帮你送到前台，请小岑转交。',when='01-30 10:10'),
              msg('c','两张都给小岑了。',when='01-31 11:00'),
              msg('d','小岑给了我一张，颜色还没核。',PEER,'02-01 08:15')]
        source,policy=setup(self.root,data,'relay',rows=1,purpose='校样交到谁手里，验收了吗？')
        early=deepcopy(policy)
        early.update(period='2026-01',coverage={'2026-01':{'status':'已对账'}})
        early['reading']['until']='2026-02-01T00:00:00'
        first=walk(self.root,source,early)
        ask,take,pass_on=rows(first)
        def evidence(a,b,c):
            return [ref(a,'请把两张校样交给我'),ref(b,'送到前台，请小岑转交','限定'),
                    ref(c,'两张都给小岑了')]
        item=dict(topic='校样代交',answer='你说两张都已交给小岑。',
                  conditions='你接的是送到前台请小岑转交。助手未获代办授权。',
                  counter='截至一月底，未见对方确认收到。',
                  unknown='小岑是否转交、对方收了几张、是否验收都未知。',
                  refs=evidence(ask,take,pass_on))
        earlier=reply(first,[item])
        checked=cli(self.root,source,early,reply=earlier)
        self.assertEqual([r['position'] for r in checked['items'][0]['refs']],['item:1','item:2','item:3'])
        pages=walk(self.root,source,policy)
        a,b,c,d=rows(pages)
        cli(self.root,source,policy,reply=earlier,fail=True)
        updated=dict(item,answer='你说两张给了小岑。对方只确认从小岑手里收到一张。',
                     counter='交给中间人的数量不能证明对方全部收到，颜色也还没核。',
                     unknown='第二张是否送到、两张的验收结果都不明。',
                     refs=evidence(a,b,c)+[ref(d,'小岑给了我一张','反证'),ref(d,'颜色还没核','限定')])
        full=reply(pages,[updated])
        checked=cli(self.root,source,policy,reply=full)['items'][0]
        self.assertEqual([r['position'] for r in checked['refs']],['item:1','item:2','item:3','item:4','item:4'])
        self.assertEqual(checked['unknown'],updated['unknown'])
        mistaken=deepcopy(full)
        mistaken['items'][0]['refs'][2]['who']='对方'
        cli(self.root,source,policy,reply=mistaken,fail=True)
        cli(self.root,source,early,reply=full,fail=True)

    def test_no_grant_no_read(self):
        import argparse
        args=argparse.Namespace(local_only=True,report=self.src,policy=self.root/'p',reader='hosted',
            daily=False,save=None,remember=False,reuse=None,answers=None,locate=False,trace=None,
            context=None,span=None,answer_index=None,after=None,reply=None)
        def check_read(path,*args2):
            self.assertEqual(path,args.policy)
            return self.p
        before=deepcopy(self.p)
        for key,value in [('local_file',False),('verbatim',1),('destination','工作群'),('processor','当前本机助手'),
                          ('rows',True),('characters',0),('from','2025-12-31T12:00:00')]:
            self.p=deepcopy(before)
            self.p['reading'][key]=value
            with self.assertRaises(ValueError):
                rw.primary_read.run(args,check_read,rw.policy)
        self.p=before
        self.p.pop('reading')
        with self.assertRaises(ValueError):
            rw.primary_read.run(args,check_read,rw.policy)
        self.call(fail=True)

    def test_not_a_rule_pipeline(self):
        import argparse,io
        args=argparse.Namespace(primary=True,local_only=True,report=self.src,policy=self.root/'p',reader='hosted',
            daily=False,save=None,remember=False,reuse=None,answers=None,locate=False,trace=None,
            context=None,span=None,answer_index=None,after=None,reply=None)
        args.policy.write_bytes(rw.encode(self.p))
        with patch.object(rw,'extract',side_effect=AssertionError),patch.object(rw,'review',side_effect=AssertionError), \
                patch.object(rw,'automatic',side_effect=AssertionError),patch.object(rw.sys,'stdout') as dest:
            dest.buffer=io.BytesIO()
            self.assertEqual(rw.run_review(args),0)
            self.assertIn('我来做试音记录。',dest.buffer.getvalue().decode())

    def test_isolation(self):
        for args in [('--daily',),('--save',str(self.root/'new')),('--reuse','x'),('--remember',),
                     ('--context','x'),('--answers','-'),('--trace','x'),('--locate',),('--after','bad')]:
            self.call(*args,fail=True)
        self.assertFalse((self.root/'new').exists())
        self.call(reader='local',fail=True)
        self.p['chats']['private:beta']='person-B'
        self.call(fail=True)
        self.p['chats']={'group:alpha':None}
        self.call(fail=True)

    def test_interval_and_duplicates(self):
        data=[self.data[1],msg('h','OUT',when='03-01 00:00'),self.data[0],self.data[0],
              msg('r','OUT',chat='beta'),dict(msg('t','OUT'),account='device-B'),
              msg('before','OUT',when='2025-12-31 23:59'),msg('start','起点',when='01-01 00:00')]
        self.src,self.p=setup(self.root,data,'scope')
        pages=self.all()
        self.assertNotIn('OUT',str(pages))
        self.assertEqual([r['text'] for r in rows(pages)],['起点',self.data[0]['text'],self.data[1]['text']])
        self.assertEqual(pages[0]['coverage']['2026-01']['duplicates'],1)
        self.assertFalse(pages[0]['gaps'])
        self.p['reading']['from']='2026-01-02T09:31:00'
        self.assertTrue(self.call()['gaps'])
        self.call('--after',pages[0]['receipt'],fail=True)

    def test_chunks_and_exact_quotes(self):
        long='  '+('待核🌱'*44)+'\r\n撤下窗边那一件。'
        self.src,self.p=setup(self.root,[dict(self.data[0],text=long),self.data[1]],'chunk',characters=32)
        pages=self.all()
        first=[r for r in rows(pages) if r['position']=='item:1']
        self.assertEqual(''.join(r['text'] for r in first),long)
        self.assertTrue(first[0]['more'] and first[-1]['continued'] and not first[-1]['more'])
        for d in pages:
            self.assertLessEqual(sum(len(x['text']) for x in d['rows']),32)
            for r in d['rows']:
                if r['position']=='item:1':
                    self.assertEqual(r['text'],long[r['begin']:r['end']])
        item=dict(topic='尾句',answer='本人说撤下一件。',conditions='窗边',counter='未见冲突',
                  unknown='未见执行',refs=[ref(first[0],long[-25:])])
        x=reply(pages,[item])
        self.assertEqual(self.call(reply=x)['items'][0]['refs'][0]['begin'],len(long)-25)
        item['refs']=[ref(first[0],'待核')]
        self.call(reply=x,fail=True)
        item['refs'][0]['begin']=2
        self.call(reply=x)
        item['refs'][0]['begin']=False
        self.call(reply=x,fail=True)

    def test_hidden_and_gaps(self):
        d=[msg('p','HIDDEN',sender='intruder'),dict(msg('v','HIDDEN'),type='voice'),
           dict(msg('q','HIDDEN'),type='quote'),msg('r','HIDDEN'),dict(msg('z','撤回'),type='recall',target_id='r'),
           msg('c','HIDDEN'),msg('c','HIDDEN2'),msg('f','HIDDEN',status='failed'),
           msg('a','HIDDEN',status='recalled'),{},self.data[1]]
        self.src,self.p=setup(self.root,d,'hidden',rows=16)
        self.p['coverage']['2026-01']=dict(status='缺段',gap='一月一日',resume='下旬补件')
        p=self.call()
        self.assertTrue(p['gaps'])
        self.assertNotIn('HIDDEN',str(p))
        self.assertEqual(p['coverage']['2026-01']['media'],1)
        self.assertEqual(p['coverage']['2026-01']['hidden'],9)
        self.assertEqual(p['unplaced'],1)
        self.assertEqual(p['coverage']['2026-01']['resume'],'下旬补件')
        item=dict(topic='试音',answer='仅见对方限定',conditions='正场',counter='未见',
                  unknown='一月缺段，无法确认接手',refs=[ref(p['rows'][-1],'只记正场')])
        self.assertTrue(self.call(reply=reply([p],[item]))['incomplete'])
        for x in p['rows'][:-1]:
            item['refs']=[ref(x,'HIDDEN')]
            self.call(reply=reply([p],[item]),fail=True)

    def test_invalid_refs_atomic(self):
        x=self.sample()
        d=self.call(reply=x)
        self.assertEqual([r['position'] for r in d['items'][0]['refs']],['item:1','item:2'])
        self.assertEqual(d['pages_checked'],2)
        for bad in [dict(who='对方'),dict(quote='我来做试音记录！'),dict(quote='只记正场'),dict(mid='旧引'),
                    dict(use='自动销项'),dict(send=True),dict(begin=-1)]:
            case=deepcopy(x)
            case['items'].append(deepcopy(x['items'][0]))
            case['items'][1]['refs'][0].update(bad)
            self.assertIn('第2项',self.call(reply=case,fail=True))
        for bad in [dict(save=True),dict(scope='other'),dict(pages=x['pages'][1:]),
                    dict(pages=x['pages'][::-1]),dict(pages=x['pages']*2)]:
            self.call(reply=dict(x,**bad),fail=True)

    def test_changed_reader(self):
        import shutil
        previous=self.sample()
        with tempfile.TemporaryDirectory() as scratch:
            folder=Path(scratch)
            for name in ('primary_read','review_wechat','clean_wechat','semantic_turns',
                         'daily_review','clarify_turn','turn_patterns'):
                script=HERE/(name+'.py')
                if script.is_file():
                    shutil.copyfile(script,folder/script.name)
            with patch.dict(cli.__globals__,HERE=folder):
                self.call(reply=previous)
                for name in ('primary_read','review_wechat','clean_wechat'):
                    path=folder/(name+'.py')
                    path.write_bytes(path.read_bytes()+b'\n# fixture revision\n')
                    self.call('--after',previous['pages'][0],fail=True)
                    self.call(reply=previous,fail=True)
                    previous=self.sample()
                    self.call(reply=previous)

    def test_changed_later(self):
        x=self.sample()
        self.src,self.p=setup(self.root,self.data+[msg('late','只留音轨',PEER,'02-26 16:00')],'revision')
        self.call('--after',x['pages'][0],fail=True)
        self.call(reply=x,fail=True)
        self.assertEqual(rows(self.all())[1]['text'],'只留音轨')
        self.src=self.root/'synthetic-clean.json'
        self.call(fail=True)

    def test_cross_chat(self):
        self.src,self.p=setup(self.root,self.data+[msg('f',self.data[0]['text'],chat='beta')],'other')
        x=self.sample()
        self.p['chats']={'private:beta':'person-B'}
        d=self.all()
        self.assertEqual(len(rows(d)),1)
        x['items'][0]['refs'][0]=ref(rows(d)[0],self.data[0]['text'])
        self.p['chats']={'private:alpha':PEER}
        self.call(reply=x,fail=True)
        self.p['reading']['purpose']='新问题'
        self.call('--after',x['pages'][0],fail=True)

    def test_no_evidence(self):
        self.p['chats']={'private:unused':'other'}
        packet=self.call()
        self.assertTrue(packet['gaps'])
        self.assertFalse(packet['rows'])
        self.assertIsNone(packet['after'])
        self.call(reply=reply([packet],[]),fail=True)


if __name__=='__main__':
    unittest.main()
