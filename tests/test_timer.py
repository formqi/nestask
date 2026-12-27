import datetime
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fnos/app/server'))
import desk
import reports


class TimerTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(root='/demo', history=True, enabled=True, model='demo')
        self.params = dict(op='put', kind='timer', title='Test', text='Report',
                           clock='21:00', day=-1)
        self.calls = []

    def call(self, **data):
        return desk.library(self.state, self.state.update, data)

    def tick(self):
        desk.tick(self.state, self.state.update, lambda *args, **kw: self.calls.append(kw),
                  datetime.datetime(2026, 1, 2, 21, 0))

    def test_once_per_day(self):
        self.call(**self.params)
        self.tick()
        self.tick()
        self.assertEqual(len(self.calls), 1)

    def test_workspace_and_pause(self):
        timer = self.call(**self.params)['items'][0]
        self.state['root'] = '/another'
        self.tick()
        self.state['root'] = '/demo'
        self.call(op='toggle', id=timer['id'])
        self.tick()
        self.assertEqual(len(self.calls),1)

    def test_no_history(self):
        self.call(**self.params)
        self.state['history']=False
        self.tick()
        self.assertEqual(len(self.calls),1)

    def test_catchup(self):
        from unittest.mock import patch
        now=datetime.datetime(2026,1,2,21,15)
        with patch('desk.time.time',return_value=now.timestamp()-3600):
            self.call(**self.params)
            self.state['schedulerAt']=desk.time.time()
        with patch('desk.time.time',return_value=now.timestamp()):
            for _ in range(2):
                desk.tick(self.state,self.state.update,lambda *a,**kw:self.calls.append(kw),now)
        self.assertEqual(len(self.calls),1)

    def test_zone(self):
        self.assertEqual(desk.now('UTC').utcoffset(),datetime.timedelta(0))


    def test_token_lifecycle(self):
        report = dict(base='https://example.org', sources={'data': '/stats'},
                      metrics=[dict(label='n', source='data', field='count')])
        row = self.call(**self.params, report=report, credential='test-only-value')['items'][0]
        self.assertTrue(row['configured'])
        self.assertNotIn('test-only-value', str(self.call()))
        self.call(op='delete', id=row['id'])
        self.assertFalse(self.state['reportKeys'])

    def test_requires_binding(self):
        with self.assertRaises(ValueError):
            self.call(**self.params, push=True)

    def test_sum(self):
        self.assertEqual(reports.measure([{'n': 3}, {'n': 5}], {'field': '*.n'}), 8)

    def test_plain_http_rejected(self):
        with self.assertRaises(ValueError):
            reports.validate(dict(base='http://example.org'))


if __name__ == '__main__':
    unittest.main()
