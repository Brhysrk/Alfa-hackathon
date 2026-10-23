"""Exercise a running synthetic demo using only the Python standard library.

Works with PIPELINE_MODE=sync and background: after submit the script waits until the pipeline
leaves the processing statuses.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen
from urllib.error import HTTPError

base = os.environ.get('API_URL', 'http://localhost:8000')
password = os.environ['DEMO_PASSWORD']
token = ''
PROCESSING = ('submitted', 'checking', 'enrichment', 'scoring')
LOGINS = {'ideal': 'demo01', 'greedy': 'demo02', 'nodocs': 'demo03', 'delinquent': 'demo04', 'borderline': 'demo11'}
CONSENT = {'consent_bki': True}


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


def login(username):
    global token
    auth = call('/auth/login', 'POST', {'username': username, 'password': password})
    token = auth['access_token']
    return auth


def wait(url, timeout=90):
    """Polls the application until the pipeline has finished or stopped."""
    deadline = time.time() + timeout
    while True:
        item = call(url)
        if item['status'] not in PROCESSING or item['next_action'] == 'retry_check':
            return item
        assert time.time() < deadline, ('pipeline did not finish', item['status'])
        time.sleep(0.3)


def application(persona):
    """Signs in as the persona's own login and creates a draft with the typical request from the profile."""
    login(LOGINS[persona] + '@alfa-demo.test')
    me = call('/me')
    request = me['last_request']
    body = {k: request[k] for k in ('product_id', 'amount', 'term_months', 'purpose')}
    return me, call('/applications', 'POST', body, expected=201)


def start(item_url):
    call(item_url + '/submit', 'POST', {}, expected=422)  # without consent the pipeline must not start
    call(item_url + '/submit', 'POST', {'consent_bki': False}, expected=422)
    first = call(item_url + '/submit', 'POST', CONSENT)
    assert first['status'] in PROCESSING + ('approved', 'counter_offer', 'info_requested', 'rejected', 'manual_review')
    return wait(item_url)


assert len(call('/products')) == 4
call('/demo/clients', expected=(401, 404))
me, ideal = application('ideal')
assert me['company']['inn'] == ideal['inn'] and me['company']['name'].startswith('ООО')
assert len(call('/me/offers')) == 4
foreign = {'inn': '7707083893', 'product_id': 'OBOR', 'amount': '1000000.00', 'term_months': 12, 'purpose': 'Проверка чужого ИНН'}
call('/applications', 'POST', foreign, expected=403)

url = '/applications/' + ideal['id']
# Two parallel submits must start the pipeline once. Under Compose this exercises the PostgreSQL row lock.
call(url + '/submit', 'POST', {}, expected=422)
if os.environ.get('CHECK_CONCURRENCY') == '1':
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: call(url + '/submit', 'POST', CONSENT), range(2)))
else:
    for _ in range(2):
        call(url + '/submit', 'POST', CONSENT)
result = wait(url)
assert result['status'] == 'approved', result['status']
assert [e['status'] for e in result['events']] == ['draft', 'submitted', 'checking', 'enrichment', 'scoring', 'scored', 'approved']
assert [s['step'] for s in result['steps']] == ['checking', 'enrichment', 'scoring', 'decision']
assert all('details' not in s for s in result['steps'])
assert call(url + '/submit', 'POST', CONSENT)['events'] == result['events']
assert call(url + '/accept', 'POST')['status'] == 'signing'
issued = call(url + '/sign', 'POST', {'code': '1234'})
assert issued['status'] == 'issued'
assert call(url + '/sign', 'POST', {'code': '1234'}) == issued
assert any(a['id'] == ideal['id'] for a in call('/applications'))

for persona, expected in [('greedy', 'counter_offer'), ('nodocs', 'info_requested'), ('delinquent', 'rejected')]:
    _, item = application(persona)
    item_url = '/applications/' + item['id']
    result = start(item_url)
    assert result['status'] == expected, (persona, result['status'])
    if persona == 'greedy':
        assert float(result['decision']['approved_amount']) < float(item['amount'])
        assert result['decision']['offer_features']['pti'] <= .4 + 1e-12
        assert call(item_url + '/decline', 'POST')['status'] == 'cancelled'
    if persona == 'nodocs':
        call(item_url + '/info', 'POST', {'has_bank_statement': True, 'has_financial_statements': True})
        updated = wait(item_url)
        assert updated['status'] != 'info_requested'
        assert 'Использовали данные, полученные ранее' in updated['steps'][1]['text']
login('demo01@alfa-demo.test')
call(url + '/info', 'POST', {}, expected=409)

_, manual = application('borderline')
manual_url = '/applications/' + manual['id']
assert start(manual_url)['status'] == 'manual_review'
call('/bank/applications', expected=403)
client_token = token
bank_auth = login('manager01@alfa-demo.test')
assert bank_auth['role'] == 'bank'
call('/applications', expected=403)
queue = call('/bank/applications?status=manual_review&limit=100')
assert any(a['id'] == manual['id'] and a['client_name'] for a in queue)
card = call('/bank' + manual_url)
assert card['client']['inn'] == manual['inn']
assert [s['source'] for s in card['sources']] == ['crm', 'egrul', 'fns', 'courts', 'abs_turnover', 'bki']
assert all(s['response'] for s in card['sources']) and card['consents'][0]['kind'] == 'bki_request'
assert [s['step'] for s in card['steps']] == ['checking', 'enrichment', 'scoring', 'decision']
body = {'outcome': 'counter_offer', 'approved_amount': '2000000.00', 'term_months': 24, 'rate': 20,
        'reasons': ['Условия проверены сотрудником'], 'comment': 'Внутренняя проверка для HTTP-сценария'}
bank_path = '/bank' + manual_url + '/decision'
if os.environ.get('CHECK_CONCURRENCY') == '1':
    with ThreadPoolExecutor(max_workers=2) as pool:
        decisions = list(pool.map(lambda _: call(bank_path, 'POST', body, expected=(200, 409)), range(2)))
    assert sum(d.get('status') == 'counter_offer' for d in decisions) == 1
    assert sum(d.get('detail') == 'Only manual_review applications can be decided' for d in decisions) == 1
else:
    call(bank_path, 'POST', body)
call(bank_path, 'POST', body, expected=409)
assert call('/bank' + manual_url)['reviews'][0]['comment'] == body['comment']
token = client_token
public = call(manual_url)
assert public['decision']['approved_amount'] == '2000000.00'
assert body['comment'] not in json.dumps(public, ensure_ascii=False)
assert call(manual_url + '/accept', 'POST')['status'] == 'signing'
assert call(manual_url + '/sign', 'POST', {'code': '1234'})['status'] == 'issued'
print('Smoke passed: staged pipeline, consent, company from login, client lifecycle, bank review to issued, '
      'role isolation, private audit, repeated actions.')
if len(sys.argv) > 1:
    from pathlib import Path
    Path(sys.argv[1]).write_text(ideal['id'])
