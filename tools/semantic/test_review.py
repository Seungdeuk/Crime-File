import unittest
import json
import time
import sys
from review import (MODEL,Budget,Fact,MAX_MICRO,run,paired,compare,extract,
                    parse,request,Path,inspect_package,PROMPT_VERSION)
from pilot import blind_metrics,plan
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'local_admin'))
from comparison import project,PROMPT

facts=[Fact(id='f1',text='어제 처음 배웠다.'),Fact(id='f2',text='일주일 전에 이미 알고 있었다.')]
loc={'f1':'knownFacts','f2':'knownFacts'}
flag=('KNOWLEDGE_EARLY','knownFacts')
def note(**override):
    return dict(dict(code=flag[0],ref='f2',related=['f1'],hold=False,severity='medium',
                     reason='순서 충돌',counterexample='다른 대상을 지칭할 수 있음',recommendation='대상을 확인'),**override)
def answer(*notes):
    return json.dumps(dict(defer=False,findings=notes))

class TestReview(unittest.TestCase):
    def test_separation(self):
        def fail(): raise AssertionError()
        seen=[]
        result=run('llm',facts,loc,fail,Budget(),lambda b:seen.append(b) or answer(note()))
        self.assertEqual(result.flags,{flag})
        self.assertEqual(json.loads(seen[0]['input']),[f.model_dump() for f in facts])
        self.assertFalse(seen[0]['store'])
        self.assertNotIn('tools',seen[0])
        self.assertRaises(Exception,Fact.model_validate,dict(id='f1',text='t',gold=True))

    def test_hybrid_dedup(self):
        provider=lambda _:answer(note(),note())
        r=paired(facts,loc,lambda:{flag},Budget(),provider)
        self.assertEqual(r['hybrid'].flags,{flag})
        self.assertEqual(len(r['llm'].notes),1)
        self.assertEqual(paired(facts,loc,set(),Budget(),provider)['hybrid'].flags,{flag})

    def test_bad_refs(self):
        for raw in ('bad',answer(note(related=['absent'])),answer(note(code='bad')),answer(note(ref='f1')),answer(note(reason=' '))):
            r=run('hybrid',facts,loc,{flag},Budget(),lambda _:raw)
            self.assertTrue(r.held)
            self.assertEqual(r.flags,{flag})
            self.assertEqual(r.notes,[])

    def test_hold(self):
        for x in (note(related=[]),note(hold=True)):
            r=run('llm',facts,loc,set(),Budget(),lambda _:answer(x))
            self.assertTrue(r.held)
            self.assertFalse(r.flags)

    def test_caps(self):
        for budget in (Budget(0),Budget(8,MAX_MICRO-1)):
            self.assertEqual(run('llm',facts,loc,None,budget,lambda _:answer()).state,'limit')
        b=Budget(1)
        self.assertEqual(run('llm',facts,loc,None,b,lambda _:time.sleep(.05),.001).state,'timeout')
        self.assertEqual(run('llm',facts,loc,None,b,lambda _:answer()).state,'limit')
        self.assertEqual(b.calls,1)
        self.assertRaises(ValueError,request,[Fact(id='aa',text='문'*3000)])

    def test_failed(self):
        def fail(_):raise ConnectionError('private')
        for callback in (fail,None,lambda _:dict(status='incomplete')):
            r=run('hybrid',facts,loc,{flag},Budget(),callback)
            self.assertTrue(r.held)
            self.assertEqual(r.flags,{flag})
            self.assertNotIn('private',repr(r))
        self.assertEqual(run('hybrid',[],{},set(),Budget(),fail).calls,0)

    def test_measure(self):
        fake=dict(status='completed',model=MODEL,output=[dict(type='message',content=[
            dict(type='output_text',text=answer(note()))])],usage=dict(input_tokens=100,output_tokens=10))
        r=run('llm',facts,loc,None,Budget(),lambda _:fake)
        self.assertEqual(r.usage,(100,10,.000045))
        empty=run('llm',facts,loc,None,Budget(),lambda _:answer())
        m=compare([({flag},[r,r]),(set(),[r]),({flag},[empty])],'llm')
        self.assertEqual((m['tp'],m['fp'],m['fn'],m['f1'],m['consistency']),(1,1,1,.5,1))
        self.assertIsNone(m['cost_usd'])
        self.assertEqual(compare([({flag},[r])],'llm')['cost_usd'],.000045)

    def test_minimal(self):
        v={'roles':{'id':{'knownFacts':['a'],'secrets':['SECRET']}},'solution':{'culpritId':'SECRET'}}
        selected=extract({},v,['v/roles/id/knownFacts/0'])
        self.assertNotIn('SECRET',json.dumps(request(selected)))
        self.assertRaises(ValueError,extract,{},v,['v/solution/culpritId'])
        folder=Path(__file__).resolve().parents[2]/'backend/tests/fixtures/scenarios/syn-location'
        s=json.loads((folder/'scenario.json').read_bytes())
        v=json.loads((folder/'variants/5.json').read_bytes())
        r,mapping=inspect_package(folder,s,v,['s/publicSynopsis'],'hybrid',Budget())
        self.assertEqual((r.state,r.calls),('offline',0))
        self.assertFalse(r.flags)
        self.assertEqual(mapping,{'f1':'s/publicSynopsis'})

    def test_export(self):
        n=run('llm',facts,loc,None,Budget(),lambda _:answer(note()))
        m=compare([({flag},[n])],'llm')
        safe=project('llm',m,{flag[0]:1})
        self.assertEqual(safe['types'][flag[0]],[1,1])
        self.assertNotIn('reason',safe)
        hold=run('llm',facts,loc,None,Budget())
        m=compare([({flag},[hold])],'llm')
        self.assertEqual((m['fn'],m['tn'],m['abstention']),(1,0,1))
        self.assertIsNone(m['fpr'])

    def test_protocol_only(self):
        self.assertEqual(len(list(plan())),12)
        r=run('llm',facts,{x.id:x.id for x in facts},None,Budget(),lambda _:answer(note()))
        m=blind_metrics({('s',0):facts},{('s',0):r},{'s':{(flag[0],'f2')}})
        self.assertEqual(m['f1'],1)
        self.assertEqual(PROMPT_VERSION,PROMPT)
        data=project('llm',None,{'type':1})
        self.assertIsNone(data['cost_usd'])
        self.assertRaises(ValueError,project,'hybrid',dict(data,hits={'type':1},f1='SECRET'),{'type':1})
        self.assertNotIn('SECRET',json.dumps(project('llm',dict(data,hits={'type':1},notes='SECRET'),{'type':1})))

if __name__=='__main__':
    unittest.main()

