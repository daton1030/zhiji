"""Only generated fixtures. Run from the skill with python3 -B scripts/test_review_wechat.py."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import review_wechat as rw

HERE = Path(__file__).resolve().parent
USER = 'synthetic-owner'
POLICY = dict(scope='fixture',account='device-A',self=USER,offset='+08:00',period='2026-Q1',
              chats={'private:alpha':'person-A','private:beta':'person-B'})


def msg(mid, text, sender=USER, when='01-06 10:00', chat='alpha', **extra):
    if len(when)==11:
        when = '2026-'+when
    return dict(time=when,account='device-A',chat_type='private',chat_id=chat,sender_id=sender,
                sender_name='小禾',msg_id=mid,type='text',text=text,**extra)


A = [msg('01','我负责周五接你去看展，也会在周四晚上把两张电子门票发给你，请留意查收。 https://example.invalid/ONLY-A')]
A += [A[0], msg('02','不用接了','person-A','01-06 10:01'),msg('03','不用接了','person-A','01-06 10:01'),
      msg('01','已发','person-B','01-06 10:02','beta'),
      dict(msg('04','[图片]','person-A','03-06 09:00'),type='image')]
B = [msg('05','门票已发',when='01-06 10:03'), A[-1]]


def clean(root,rows,name='A',previous=None):
    src = root/(name+'.json')
    src.write_bytes(rw.encode(rows))
    dst = root/(name+'-clean.json')
    args = [sys.executable,'-B',str(HERE/'clean_wechat.py'),'--scope','fixture',
            '--offset','+08:00','-o',str(dst),str(src)]
    if previous:
        args.extend(['--previous',str(previous)])
    result = subprocess.run(args,capture_output=True)
    if result.returncode not in (0,2):
        raise ValueError('cleaning fixture failed')
    return dst


def command(root, src, p, name, old=None, save=True, approve=True):
    path = root/'policy.json'
    path.write_bytes(rw.encode(p))
    args = [sys.executable,'-B',str(HERE/'review_wechat.py'),'--policy',str(path),'--report',str(src)]
    if approve:
        args.append('--local-only')
    if save:
        args.extend(['--save',str(root/name),'--remember'])
    if old:
        args.extend(['--reuse',str(root/old/'memory.json')])
    return subprocess.run(args,capture_output=True)


def load(root,name):
    return rw.read(root/name/'review.json')


def internal(src,p):
    batch,_,_,errors=rw.extract(rw.read(src,True),p)
    return rw._rule_hypotheses(batch,p,errors)


def mock(root,rows,p=POLICY):
    doc = rw.read(clean(root,rows),True)
    data,_,_,err = rw.extract(doc,p)
    return rw._rule_hypotheses(data,p,err)


class TestReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_eight(self):
        root = self.root
        a = clean(root,A)
        b = clean(root,B,'B',a)
        replay = root/'replay.json'
        subprocess.run([sys.executable,'-B',str(HERE/'clean_wechat.py'),'--scope','fixture','--offset','+08:00',
                        '--previous',str(b),'-o',str(replay),str(root/'B.json')],capture_output=True)
        self.assertEqual(b.read_bytes(),replay.read_bytes())
        for src,name,old,num in [(a,'first',None,1),(b,'second','first',0),(replay,'third','second',0)]:
            result = command(root,src,POLICY,name,old)
            self.assertEqual(result.returncode,2)
            self.assertEqual(json.loads(result.stdout)['messages'],6-num)
            out = load(root,name)
            d = internal(src,POLICY)
            self.assertNotIn('tasks',out)
            self.assertEqual(out['months']['2026-01']['coverage'],d['months']['2026-01']['coverage'])
            self.assertEqual(d['pending'],num)
            self.assertEqual([x['state'] for x in d['tasks']],['取消','承诺' if num else '已办'])
            self.assertEqual(sum(x['kind']=='取消' for x in d['timeline']),1)
            self.assertEqual(len(d['tasks'][0]['history']),3)
            self.assertEqual(d['months']['2026-02']['coverage']['count'],0)
            self.assertEqual(d['months']['2026-03']['coverage']['media'],1)
            for secret in ['ONLY-A','小禾','person-A',USER,'不用接了','alpha','device-A']:
                self.assertNotIn(secret.encode(),result.stdout+result.stderr+b''.join(f.read_bytes() for f in (root/name).iterdir()))
        self.assertEqual(load(root,'second')['changed_months'],['2026-01'])
        self.assertEqual(load(root,'second')['months'],load(root,'third')['months'])
        self.assertNotIn('changed_tasks',load(root,'third'))
        self.assertEqual(load(root,'third')['changed_months'],[])

    def test_conflict(self):
        d = mock(self.root,A+[dict(B[-1],text='新图')])
        self.assertEqual(d['months']['2026-03']['coverage']['conflicts'],2)
        self.assertFalse(any(x['kind']=='承诺' for x in d['timeline'] if x['time'].startswith('2026-03')))

    def test_recall(self):
        rows=A+B+[dict(msg('06','撤回',when='02-01 09:00'),type='recall',target_id='05')]
        d=mock(self.root,rows)
        self.assertEqual(d['pending'],1)
        self.assertFalse(any(t['kind']=='已办' for t in d['timeline']))

    def test_roles(self):
        d=mock(self.root,[msg('a','我会发门票'),msg('b','门票已发','person-A','01-06 10:01'),
                          msg('c','已发','unknown-person','01-06 10:02')])
        self.assertEqual(d['pending'],1)

    def test_cross_year(self):
        p=dict(POLICY,period='2025-12:2026-01')
        d=mock(self.root,[msg('1','我会发合同',when='2025-12-31 23:59'),
                          msg('2','合同改到周五',when='2025-12-31T16:01:00Z'),
                          msg('3','合同已发',when='01-01 15:01')],p)
        self.assertEqual(d['comparison'][0]['as_of'],{'承诺':1})
        self.assertEqual(d['comparison'][1]['previous'],{'承诺':1})
        self.assertEqual([t['kind'] for t in d['timeline']],['承诺','改期','已办'])
        self.assertEqual(d['pending'],0)

    def test_narrow(self):
        root=self.root
        src=clean(root,A+B)
        command(root,src,POLICY,'all')
        p=dict(POLICY,period='2026-03',chats={'private:alpha':'person-A'})
        self.assertEqual(command(root,src,p,'refuse','all').returncode,1)
        self.assertFalse((root/'refuse').exists())
        self.assertEqual(command(root,src,p,'march').returncode,2)
        d=load(root,'march')
        self.assertEqual(list(d['months']),['2026-03'])
        self.assertNotIn('tasks',d)
        old=load(root,'all')['months']['2026-01']['rows'][0]
        for file in (root/'march').iterdir():
            for s in [old['mid'],old['sources'][0][0],'2026-01','接人','发门票']:
                self.assertNotIn(s.encode(),file.read_bytes())

    def test_no_permit(self):
        result=command(self.root,self.root/'absent',POLICY,'absent',approve=False)
        self.assertIn('先核授权'.encode(),result.stdout)
        self.assertFalse((self.root/'absent').exists())

    def test_preview(self):
        src=clean(self.root,A)
        (self.root/'policy.json').write_bytes(rw.encode(POLICY))
        before={p:p.read_bytes() for p in self.root.iterdir()}
        result=command(self.root,src,POLICY,'preview',save=False)
        self.assertEqual(result.returncode,2)
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.iterdir()})

    def test_error(self):
        src=clean(self.root,A+[{},{}])
        doc=rw.read(src,True)
        token=doc['errors'][0]['source']['token']
        p=dict(POLICY,error_months={token:'2026-02'},coverage={'2026-01':dict(status='截断',gap='15日至月底',resume='第21行')})
        batch,_,_,err=rw.extract(doc,p)
        self.assertEqual(len(err),1)
        self.assertEqual(batch['2026-02']['coverage']['errors'][0][0],token)
        self.assertEqual(batch['2026-01']['coverage']['resume'],'第21行')

    def test_correction(self):
        for text,state in [('合同已发','已办'),('我没答应发合同','否认'),('合同先搁置','搁置'),
                           ('合同改期','改期'),('合同没发','未办'),('合同不用发了','取消')]:
            with self.subTest(state=state), tempfile.TemporaryDirectory() as tmp:
                d=mock(Path(tmp),[msg('a','我会发合同'), msg('b',text,when='01-07 12:00')])
                self.assertEqual(d['tasks'][0]['state'],state)

    def test_uncertain(self):
        for s in ['如果可以，我会发合同','我会发门票吗？','我会给他发资料','我没说过我会发合同','他说我会发门票','不要取消','撤销失败','门票已发？','我会发合同和门票']:
            self.assertFalse(any(x[0] in rw.STATES for x in rw.automatic(s)))
        self.assertEqual(rw.automatic('别再联系我'),[['关系','联系边界']])

    def test_topics(self):
        rows=[msg(str(i+1),'已核线索'+str(i),when=date) for i,date in enumerate(['01-06 10:00','02-08 11:00','03-12 14:00'])]
        src=clean(self.root,rows)
        doc=rw.read(src,True)
        tokens=[x['sources'][0]['token'] for x in doc['messages']]
        p=dict(POLICY,checked=['成长'],coverage={m:dict(status='已对账') for m in rw.span('2026-Q1')})
        def assess(events, reverse=False):
            p['notes']={t:[['成长','先确认时间',ev,'反例' if i==2 and reverse else '支持']] for i,(t,ev) in enumerate(zip(tokens,events))}
            batches,_,_,err=rw.extract(doc,p)
            return rw._rule_hypotheses(batches,p,err)['trends'][0]
        self.assertTrue(assess('甲乙丙')['qualified'])
        self.assertFalse(assess('甲甲甲')['qualified'])
        self.assertFalse(assess('甲乙丙',True)['qualified'])
        p['checked']=[]
        self.assertFalse(assess('甲乙丙')['qualified'])
        p['checked']=['成长']
        p['period']='2026'
        self.assertFalse(assess('甲乙丙')['qualified'])

    def test_identity(self):
        d=mock(self.root,[msg('1','我会发合同'),msg('2','合同已发',chat='beta',when='01-06 10:05'),
                          dict(msg('3','合同已发',when='01-06 10:07'),account='device-B')])
        self.assertEqual(d['pending'],1)

    def test_boundaries(self):
        d=mock(self.root,[msg('1','我会发合同'),msg('2','别再联系我','person-A','01-06 10:01')])
        self.assertTrue(d['tasks'][0]['restricted'])
        self.assertEqual(d['pending'],0)

    def test_increment_alone(self):
        src=clean(self.root,A)
        command(self.root,src,POLICY,'first')
        inc=clean(self.root,B,'B')
        self.assertEqual(command(self.root,inc,POLICY,'bad','first').returncode,1)
        self.assertFalse((self.root/'bad').exists())

    def test_events(self):
        src=clean(self.root,[msg('1','我会寄展册'),msg('2','我会寄展册',when='01-08 10:00'),
                             msg('3','寄好了',when='03-06 10:00')])
        doc=rw.read(src,True)
        tokens=[x['sources'][0]['token'] for x in doc['messages']]
        notes={k:[[a,'寄展册',b,'事实']] for k,a,b in zip(tokens,['承诺','承诺','已办'],['春展','秋展','春展'])}
        p=dict(POLICY,notes=notes)
        batch,_,_,err=rw.extract(doc,p)
        d=rw._rule_hypotheses(batch,p,err)
        self.assertEqual([(x['event'],x['state']) for x in d['tasks']],[('春展','已办'),('秋展','承诺')])

    def test_partial_notes(self):
        for when in ['01-06 12:01','01-06 11:59','02-01 12:01']:
            with self.subTest(when=when), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                src=clean(root,[msg('01','我会寄展册',when='01-06 12:00')])
                key=rw.read(src,True)['messages'][0]['sources'][0]['token']
                p=dict(POLICY,period='2026-01:2026-02' if when.startswith('02') else '2026-01',
                       coverage={'2026-01':{'status':'已对账'}},
                       notes={key:[['承诺','寄展册','春展','事实']]})
                later=clean(root,[msg('02','好的','person-A',when)],'B',src)
                command(root,src,p,'start')
                command(root,later,p,'fresh')
                command(root,later,p,'increment','start')
                a,b=load(root,'fresh'),load(root,'increment')
                self.assertEqual(internal(later,p)['pending'],1)
                self.assertNotIn('pending',b)
                self.assertEqual(a['months'],b['months'])
                self.assertEqual(len(b['changed_months']),1)

    def test_mixed_actions(self):
        src=clean(self.root,[msg('1','我会发合同'),msg('2','我会寄展册',when='01-06 11:00'),
                             msg('3','合同已发',when='01-06 11:02')])
        doc=rw.read(src,True)
        key=doc['messages'][1]['sources'][0]['token']
        p=dict(POLICY,notes={key:[['承诺','寄展册','春展','事实']]})
        data,_,_,err=rw.extract(doc,p)
        d=rw._rule_hypotheses(data,p,err)
        self.assertEqual([(x['subject'],x['state']) for x in d['tasks']],[('发合同','已办'),('寄展册','承诺')])

    def test_scoped_limits(self):
        for text,blocked in [('只做朋友',False),('不想见面',False),('别再联系我了',True)]:
            with self.subTest(text=text),tempfile.TemporaryDirectory() as tmp:
                d=mock(Path(tmp),[msg('1','我会发合同'),msg('2',text,'person-A','01-07 12:00')])
                self.assertEqual(d['pending'],int(not blocked))
                self.assertEqual(d['tasks'][0]['restricted'],blocked)
                if not blocked:
                    self.assertIn('不建议联系',d['next_step'])

    def test_meeting_only(self):
        d=mock(self.root,[A[0],msg('2','不想见面','person-A','01-07 12:00')])
        self.assertEqual([t['restricted'] for t in d['tasks']],[True,False])
        self.assertEqual(d['pending'],1)

    def test_counterexample(self):
        for reply,expected in [('好的',1),('别再联系我',0)]:
            with self.subTest(reply=reply),tempfile.TemporaryDirectory() as tmp:
                doc=rw.read(clean(Path(tmp),[msg('1','我会发合同'),msg('2',reply,'person-A','01-07 12:00')]),True)
                a,b=[row['sources'][0]['token'] for row in doc['messages']]
                p=dict(POLICY,notes={a:[['承诺','发合同','甲','事实']],b:[['关系','守时','乙','反例']]})
                batch,_,_,err=rw.extract(doc,p)
                d=rw._rule_hypotheses(batch,p,err)
                self.assertEqual(d['pending'],expected)
                self.assertTrue(d['trends'][0]['against'])
                self.assertFalse(d['trends'][0]['qualified'])

    def test_repeated_limit(self):
        src=clean(self.root,[msg('1','我会发合同'),msg('2','你又迟到了。别再联系我，别再找我。','person-A','01-06 10:01')])
        token=rw.read(src,True)['messages'][1]['sources'][0]['token']
        counter=['关系','守时','乙','反例']
        ban=['关系','联系边界','乙','事实']
        for n,items in enumerate([[],[counter],[counter,ban],[ban,counter],[ban]]):
            with self.subTest(items=items):
                p=dict(POLICY,notes={token:items} if items else {})
                result=command(self.root,src,p,'mark'+str(n))
                self.assertEqual(result.returncode,2)
                d=internal(src,p)
                self.assertNotIn('boundaries',load(self.root,'mark'+str(n)))
                self.assertEqual(d['pending'],0)
                self.assertTrue(d['tasks'][0]['restricted'])
                self.assertEqual(sum(x['subject']=='联系边界' for x in d['timeline']),1)
                self.assertEqual(sum(x.get('side')=='反例' for x in d['timeline']),int(counter in items))

    def test_separate_chats(self):
        src=clean(self.root,[msg('b','我会发方案',chat='beta')])
        command(self.root,src,POLICY,'before')
        before=internal(src,POLICY)
        for n,text in enumerate(['别再联系我','只做朋友','不想见面']):
            with self.subTest(text=text):
                new=clean(self.root,[msg('a',text,'person-A','01-07 10:00')],'more'+str(n),src)
                command(self.root,new,POLICY,'after'+str(n),'before')
                d=internal(new,POLICY)
                self.assertEqual(d['next_step'],before['next_step'])
                self.assertEqual(d['tasks'],before['tasks'])
                self.assertNotIn('next_step',load(self.root,'after'+str(n)))
                self.assertEqual(d['pending'],1)
                self.assertEqual(len(d['boundaries']),1)
                self.assertNotIn(d['tasks'][0]['chat'],d['boundaries'])
                page=rw.render(d).decode()
                self.assertIn('仅会话 '+next(iter(d['boundaries'])),page)
                self.assertNotIn('不建议联系',page.split('</header>')[0])

    def test_two_refusals(self):
        rows=[msg('1','我会发合同'),msg('2','别再联系我，不想见面，别再找我。','person-A','01-07 10:00'),
              msg('3','别再联系我','person-A','01-08 10:00')]
        d=mock(self.root,rows)
        self.assertEqual([x['subject'] for x in d['timeline'] if x['kind']=='关系'],['联系边界','见面边界','联系边界'])
        self.assertEqual(list(d['boundaries'].values()),[['联系边界','见面边界']])

    def test_safety(self):
        src=clean(self.root,A)
        command(self.root,src,POLICY,'fresh')
        self.assertEqual(command(self.root,src,POLICY,'fresh').returncode,1)
        src.write_bytes(src.read_bytes().replace(b'ONLY-A',b'BROKEN'))
        self.assertEqual(command(self.root,src,POLICY,'tamper').returncode,1)
        self.assertFalse((self.root/'tamper').exists())


if __name__=='__main__':
    unittest.main()
