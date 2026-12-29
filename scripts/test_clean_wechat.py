"""Self-contained CLI regression. Only synthetic records in a temporary directory."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().with_name('clean_wechat.py')
BASE = dict(time='2025-01-01 08:00:00', account='A', chat_type='group',
            chat_id='G', sender_id='U1', msg_id='001', type='text', text='到北门', sender_name='蓝')


class ChatTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.output = self.root / 'report.json'

    def export(self, *rows, name='data.json'):
        path = self.root / name
        path.write_text(json.dumps([dict(BASE, **row) for row in rows], ensure_ascii=False), encoding='utf8')
        return path

    def cli(self, *paths, code=0, prev=None, scope='demo', zone='+08:00', output=None):
        out = output or self.output
        cmd = [sys.executable, '-B', SCRIPT, '--scope', scope, '-o', out]
        if zone:
            cmd += ['--offset', zone]
        if prev:
            cmd += ['--previous', prev]
        before = {p: p.read_bytes() for p in [*paths, prev, out] if p and p.is_file()}
        proc = subprocess.run([*cmd, *paths], capture_output=True)
        self.assertEqual(proc.returncode, code, proc.stderr)
        for p, data in before.items():
            self.assertEqual(p.read_bytes(), data)
        if code in (0, 2):
            s = self.stats = json.loads(proc.stdout)
            doc = json.loads(out.read_bytes())
            self.assertEqual(s['scanned'], s['replayed'] + s['added'])
            self.assertEqual(s['observations'], s['messages'] + s['duplicates'] + s['errors'])
            self.assertEqual(s['messages'], s['text'] + s['system'] + s['review'])
            self.assertNotIn(str(self.root), out.read_text(encoding='utf8'))
            return doc

    def test_formats(self):
        data = dict(BASE, text='  问候,\n原话\t保留  ')
        files = [self.export(data)]
        p = self.root / 'data.jsonl'
        p.write_text(json.dumps(dict(data, time=1735689600000))+'\n', encoding='utf-8-sig')
        files.append(p)
        for filename in ('data.csv', 'data.md', 'data.txt'):
            p = self.root / filename
            with p.open('w', encoding='utf-8-sig', newline='') as fp:
                w = csv.DictWriter(fp, fieldnames=list(data), delimiter=',' if p.suffix == '.csv' else '\t')
                w.writeheader()
                w.writerow(dict(data, time='2025-01-01T00:00Z'))
            files.append(p)
        doc = self.cli(*files)
        self.assertEqual(doc['counts']['duplicates'], 4)
        msg, = doc['messages']
        self.assertEqual(msg['text'], data['text'])
        self.assertEqual(msg['clean'], data['text'].strip())
        self.assertEqual(msg['time'], '2025-01-01T00:00:00Z')
        self.assertEqual({s['position'] for s in msg['sources']}, {'item:1','line:1','line:2-3'})

    def test_cross_account(self):
        doc = self.cli(self.export({}, dict(account='B', sender_name='青', time=1735689600),
                                   dict(chat_id='G2'), dict(chat_type='private'),
                                   dict(chat_type='private', account='B')))
        self.assertEqual(doc['counts']['messages'], 4)
        msg, = [x for x in doc['messages'] if len(x['sources']) == 2]
        self.assertEqual({(s['account'],s['sender_name']) for s in msg['sources']}, {('A','蓝'),('B','青')})
        self.assertEqual(msg['author'], ['demo','U1'])

    def test_incremental(self):
        p = self.export({}, dict(msg_id=''))
        self.cli(p, p, code=2)
        self.assertEqual(self.stats['replayed'], 2)
        p = self.export({}, dict(msg_id=''), dict(msg_id='new'))
        nxt = self.root / 'next.json'
        self.cli(p, code=2, prev=self.output, output=nxt)
        self.assertEqual(self.stats['added'], 1)
        again = self.root / 'again.json'
        self.cli(p, code=2, prev=nxt, output=again)
        self.assertEqual(self.stats['added'], 0)
        self.assertEqual(again.read_bytes(), nxt.read_bytes())

    def test_conflict_late(self):
        p = self.export({},dict(msg_id='2'))
        self.cli(p)
        q = self.export(dict(account='B',sender_id='U2'), dict(msg_id='2',text='改地点'),name='later.json')
        doc = self.cli(q, prev=self.output, output=self.root / 'new.json', code=2)
        self.assertEqual(doc['counts']['review'],4)
        for m in doc['messages']:
            self.assertIsNone(m['author'])
            self.assertIn('id_conflict',m['flags'])

    def test_uncertain(self):
        p = self.export(dict(sender_id=''),dict(sender_id=''), dict(msg_id=''),dict(msg_id=0),
                        dict(msg_id='2', sender_id='U2'),dict(msg_id='3'),dict(msg_id='4', account=''))
        doc = self.cli(p,code=2)
        self.assertEqual(doc['counts']['messages'],7)
        self.assertEqual(doc['counts']['review'],5)
        self.assertEqual({m['author'][1] for m in doc['messages'] if m['route']=='text'}, {'U1','U2'})

    def test_no_id_distinct_files(self):
        files = [self.export(dict(msg_id=''),name=name) for name in ('first.json','second.json')]
        doc = self.cli(*files,code=2)
        self.assertEqual(doc['counts']['review'],2)
        self.assertEqual(doc['counts']['duplicates'],0)

    def test_noise(self):
        p = self.export(dict(type='system'),dict(msg_id='2',text='系统消息只是普通文本'),
                        dict(msg_id='3',type='system',text='撤回了一条消息'),
                        dict(msg_id='4',type='system',text='',status='failed'))
        doc = self.cli(p,code=2)
        self.assertEqual([m['route'] for m in doc['messages']],['system','text','review','review'])
        self.assertIn('recall_unlinked',doc['messages'][2]['flags'])

    def test_recall(self):
        p = self.export({},dict(chat_id='G2'))
        self.cli(p)
        q = self.export(dict(account='B',msg_id='002',type='recall',target_id='001',text=''),name='later.json')
        doc = self.cli(q,prev=self.output,output=self.root/'new.json',code=2)
        self.assertEqual(doc['counts']['review'],2)
        self.assertIn('recall_target',doc['messages'][0]['flags'])
        self.assertEqual(doc['messages'][2]['route'],'text')

    def test_disputed_notice(self):
        for idx, (target, text) in enumerate([('N','撤回'),('M','撤回了另一条消息')]):
            base = self.export(dict(msg_id='M'),dict(msg_id='N'),
                               dict(msg_id='R',type='recall',target_id='M',text='撤回'))
            prior = self.root / f'before{idx}.json'
            self.cli(base,code=2,output=prior)
            late = self.export(dict(account='B',msg_id='R',type='recall',target_id=target,text=text),
                               name='new.json')
            full = self.cli(base,late,code=2,output=self.root / f'full{idx}.json')
            delta = self.cli(late,code=2,prev=prior,output=self.root / f'delta{idx}.json')
            self.assertEqual(full,delta)
            for m in full['messages']:
                if m['msg_id'] in ('M',target):
                    self.assertIn('recall_disputed',m['flags'])
                    self.assertNotIn('recall_target',m['flags'])
                    self.assertEqual(m['route'],'review')
                elif m['msg_id']=='N':
                    self.assertEqual(m['route'],'text')

    def test_recalled_quote(self):
        p=self.export(dict(msg_id='M'), dict(type='quote',msg_id='Q',status='recalled',target_id='M'))
        original,quote = self.cli(p,code=2)['messages']
        self.assertEqual(original['route'],'text')
        self.assertIn('self_recalled',quote['flags'])
        self.assertNotIn('recall_unlinked',quote['flags'])

    def test_notice_about_quote(self):
        p=self.export(dict(msg_id='M'),dict(type='quote',msg_id='Q',target_id='M'),
                      dict(type='system',msg_id='R',target_id='Q',text='撤回了一条消息'))
        original,quote,notice = self.cli(p,code=2)['messages']
        self.assertEqual(original['route'],'text')
        self.assertIn('recall_target',quote['flags'])
        self.assertIn('recall',notice['flags'])

    def test_system_requires_complete_identity(self):
        p=self.export(*(dict({'type':'system','msg_id':str(i+1)},**{key:''})
                        for i,key in enumerate(('msg_id','sender_id','account','chat_id'))))
        self.assertEqual(self.cli(p,code=2)['counts']['review'],4)

    def test_flags(self):
        values = [('quote',dict(quote='引文')), ('mention',dict(text='@蓝')),
                  ('media_unread',dict(type='image',text=None)), ('media_unread',dict(text='[语音]')),
                  ('failed',dict(status='failed')), ('empty',dict(text=' ')),
                  ('pending',dict(status='pending')),('recall',dict(status='recalled'))]
        p = self.export(*(dict(row,msg_id=str(i+1)) for i,(_,row) in enumerate(values)))
        doc = self.cli(p,code=2)
        for m,(flag,_) in zip(doc['messages'],values):
            self.assertIn(flag,m['flags'])
            self.assertEqual(m['route'],'review')

    def test_bad_rows(self):
        p=self.root/'rows.jsonl'
        p.write_text('\n'.join([json.dumps(BASE),'bad','{"x":2,"x":1}',json.dumps(dict(BASE,time='bad')),
                                json.dumps(dict(BASE,msg_id='2'))]),encoding='utf8')
        q=self.root/'bad.txt'
        q.write_bytes(b'\xff')
        doc=self.cli(p,q,code=2)
        self.assertEqual(self.stats['text'],2)
        self.assertEqual({x['source']['position'] for x in doc['errors']},{'line:2','line:3','line:4','file'})

    def test_dates(self):
        p=self.export({},dict(time='2025-02-29T00:00Z'),dict(time='2025-01-01T08:00+08:60'),
                      dict(time='2025-01-01T00:00:00.5Z',msg_id='002'),dict(time=1735689600))
        doc=self.cli(p,zone=None,code=2)
        self.assertEqual(self.stats['errors'],3)
        self.assertEqual(doc['coverage_utc'],['2025-01-01T00:00:00Z','2025-01-01T00:00:00.500000Z'])

    def test_safety(self):
        p=self.export({})
        self.cli(p)
        self.cli(p,code=1)
        for unsafe in [p, self.root]:
            proc = subprocess.run([sys.executable,'-B',SCRIPT,'--scope','demo','-o',unsafe,p],capture_output=True)
            self.assertNotEqual(proc.returncode,0)
        self.assertEqual(json.loads(p.read_bytes()), [BASE])
        new=self.root/'n.json'
        self.cli(p,code=1,prev=self.output,output=new,scope='other')
        self.cli(p,code=1,prev=self.output,output=new,zone='+01:00')
        self.output.write_bytes(self.output.read_bytes().replace(b'001',b'999'))
        self.cli(p,code=1,prev=self.output,output=new)
        self.assertFalse(new.exists())


if __name__ == '__main__':
    unittest.main()

