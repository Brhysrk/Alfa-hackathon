"""Exercise a running synthetic demo using only the Python standard library."""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen
from urllib.error import HTTPError

base = os.environ.get('API_URL', 'http://localhost:8000')
password = os.environ['DEMO_PASSWORD']
token = ''


def call(path, method='GET', body=None, expected=200):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                      method=method, headers=headers)
    try:
        with urlopen(request, timeout=60) as response:
            status, payload = response.status, json.load(response)
    except HTTPError as exc:
        status, payload = exc.code, json.load(exc)
    assert status in (expected if isinstance(expected, tuple) else (expected,)), (path, status, payload)
    return payload


auth = call('/auth/login', 'POST', {'username':'demo01@alfa-demo.test','password':password})
token = auth['access_token']
assert len(call('/products')) == 4
clients = {p['key']:p for p in call('/demo/clients')}
fields = ('inn','product_id','amount','term_months','purpose')


def application(persona):
    return call('/applications', 'POST', {k:clients[persona][k] for k in fields}, expected=201)


ideal = application('ideal')
url = '/applications/' + ideal['id']
# This also exercises the PostgreSQL row lock when run under Compose.
if os.environ.get('CHECK_CONCURRENCY') == '1':
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: call(url+'/submit','POST'), range(2)))
else:
    outcomes = [call(url+'/submit','POST') for _ in range(2)]
assert outcomes[0] == outcomes[1]
assert outcomes[0]['status'] == 'approved'
assert len(outcomes[0]['events']) == 4
assert call(url+'/accept','POST')['status'] == 'signing'
issued = call(url+'/sign','POST',{'code':'1234'})
assert issued['status'] == 'issued'
assert call(url+'/sign','POST',{'code':'1234'}) == issued

for persona, expected in [('greedy','counter_offer'),('nodocs','info_requested'),('delinquent','rejected')]:
    item = application(persona)
    item_url = '/applications/' + item['id']
    result = call(item_url+'/submit','POST')
    assert result['status'] == expected
    if persona == 'greedy':
        assert float(result['decision']['approved_amount']) < float(item['amount'])
        assert result['decision']['offer_features']['pti'] <= .4 + 1e-12
        assert call(item_url+'/decline','POST')['status'] == 'cancelled'
    if persona == 'nodocs':
        updated = call(item_url+'/info','POST',{'has_bank_statement':True,'has_financial_statements':True})
        assert updated['status'] != 'info_requested'
call(url+'/info','POST',{},expected=409)

manual = application('borderline')
manual_url = '/applications/' + manual['id']
assert call(manual_url+'/submit','POST')['status'] == 'manual_review'
call('/bank/applications', expected=403)
client_token = token
bank_auth = call('/auth/login','POST',{'username':'manager01@alfa-demo.test','password':password})
assert bank_auth['role'] == 'bank'
token = bank_auth['access_token']
call('/applications', expected=403)
assert any(a['id']==manual['id'] for a in call('/bank/applications?status=manual_review&limit=100'))
assert call('/bank'+manual_url)['client']['inn'] == manual['inn']
body = {'outcome':'counter_offer','approved_amount':'2000000.00','term_months':24,'rate':20,
        'reasons':['Условия проверены сотрудником'], 'comment':'Внутренняя проверка для HTTP-сценария'}
bank_path = '/bank'+manual_url+'/decision'
if os.environ.get('CHECK_CONCURRENCY') == '1':
    with ThreadPoolExecutor(max_workers=2) as pool:
        decisions = list(pool.map(lambda _: call(bank_path,'POST',body,expected=(200,409)), range(2)))
    assert sum(d.get('status')=='counter_offer' for d in decisions)==1
    assert sum(d.get('detail')=='Only manual_review applications can be decided' for d in decisions)==1
else:
    call(bank_path,'POST',body)
call(bank_path,'POST',body,expected=409)
assert call('/bank'+manual_url)['reviews'][0]['comment'] == body['comment']
token = client_token
public = call(manual_url)
assert public['decision']['approved_amount']=='2000000.00'
assert body['comment'] not in json.dumps(public,ensure_ascii=False)
assert call(manual_url+'/accept','POST')['status']=='signing'
assert call(manual_url+'/sign','POST',{'code':'1234'})['status']=='issued'
print('Smoke passed: client lifecycle, bank review to issued, role isolation, private audit, repeated actions.')
if len(sys.argv)>1:
    from pathlib import Path
    Path(sys.argv[1]).write_text(ideal['id'])
