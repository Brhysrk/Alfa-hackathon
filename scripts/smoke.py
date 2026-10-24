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
LOGINS = {'ideal': 'demo01', 'greedy': 'demo02', 'nodocs': 'demo03', 'delinquent': 'demo04', 'young_ip': 'demo06',
          'investment': 'demo08'}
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


def application(persona, **changes):
    """Signs in as the persona's own login and creates a draft with the typical request from the profile."""
    login(LOGINS[persona] + '@alfa-demo.test')
    me = call('/me')
    request = me['last_request']
    body = {k: request[k] for k in ('product_id', 'amount', 'term_months', 'purpose')}
    return me, call('/applications', 'POST', {**body, **changes}, expected=201)


def start(item_url, retry=False):
    call(item_url + '/submit', 'POST', {}, expected=422)  # without consent the pipeline must not start
    call(item_url + '/submit', 'POST', {'consent_bki': False}, expected=422)
    first = call(item_url + '/submit', 'POST', CONSENT)
    assert first['status'] in PROCESSING + ('approved', 'counter_offer', 'info_requested', 'rejected', 'manual_review')
    result = wait(item_url)
    if retry and result['next_action'] == 'retry_check':  # demo scenario: a source is down, the second attempt succeeds
        call(item_url + '/retry', 'POST')
        result = wait(item_url)
    return result


assert len(call('/products')) == 4
call('/demo/clients', expected=(401, 404))
# 10 million asked by ideal exceeds what the cash flow covers (counter offer), so the lifecycle uses 8 million.
me, ideal = application('ideal', amount='8000000.00')
assert me['company']['inn'] == ideal['inn'] and me['company']['name'].startswith('ООО')
assert len(call('/me/offers')) == 4
assert call('/applications?limit=1&offset=0')[0]['id'] == ideal['id'] and call('/applications?limit=1&offset=1') == []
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

for persona, expected in [('greedy', 'rejected'), ('nodocs', 'info_requested'), ('delinquent', 'rejected')]:
    _, item = application(persona)
    item_url = '/applications/' + item['id']
    result = start(item_url)
    assert result['status'] == expected, (persona, result['status'])
    if persona == 'greedy':
        # The bank payment on other loans exceeds the available cash flow: confirmed shortage, not a counter offer.
        assert result['decision']['capacity']['binding'] == 'cashflow'
        assert call(item_url + '/accept', 'POST', expected=409)
    if persona == 'nodocs':
        call(item_url + '/info', 'POST', {'has_bank_statement': True, 'has_financial_statements': True})
        updated = wait(item_url)
        assert updated['status'] != 'info_requested'
        assert 'Использовали данные, полученные ранее' in updated['steps'][1]['text']

# Two offers of the same borrower are both valid until one is accepted; the borrower limit then lets only one through.
# Under Compose the parallel accepts exercise the PostgreSQL advisory lock.
offers = []
for _ in range(2):
    _, item = application('investment')
    result = start('/applications/' + item['id'], retry=True)
    assert result['status'] == 'counter_offer', result['status']
    assert result['decision']['cashflow_coverage'] >= 1.2 - 1e-9
    offers.append((item['id'], token))
if os.environ.get('CHECK_CONCURRENCY') == '1':
    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted = list(pool.map(lambda o: call('/applications/' + o[0] + '/accept', 'POST', expected=(200, 409)), offers))
else:
    accepted = [call('/applications/' + o[0] + '/accept', 'POST', expected=(200, 409)) for o in offers]
assert {a.get('status') or a['detail'][:23] for a in accepted} == {'Лимит клиента изменился', 'signing'}, accepted
login('demo01@alfa-demo.test')
call(url + '/info', 'POST', {}, expected=409)

# The manual decision is also bound by the borrower limit: 100 000 fits the cash flow of this sole proprietor, 1 million does not.
_, manual = application('young_ip')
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
body = {'outcome': 'counter_offer', 'approved_amount': '100000.00', 'term_months': 12, 'rate': 26,
        'reasons': ['Условия проверены сотрудником'], 'comment': 'Внутренняя проверка для HTTP-сценария'}
too_much = {**body, 'outcome': 'counter_offer', 'approved_amount': '1000000.00'}
assert 'допустимую нагрузку' in call('/bank' + manual_url + '/decision', 'POST', too_much, expected=422)['detail']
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
assert call('/bank' + manual_url)['decision']['applicability']['model_applicable'] is True
token = client_token
public = call(manual_url)
assert public['decision']['approved_amount'] == '100000.00'
assert 'applicability' not in public['decision'] and 'audit' not in public['decision']  # internal fields stay with the bank
assert body['comment'] not in json.dumps(public, ensure_ascii=False)
assert call(manual_url + '/accept', 'POST')['status'] == 'signing'
assert call(manual_url + '/sign', 'POST', {'code': '1234'})['status'] == 'issued'
print('Smoke passed: staged pipeline, consent, company from login, client lifecycle, bank review to issued, '
      'role isolation, private audit, repeated actions.')
if len(sys.argv) > 1:
    from pathlib import Path
    Path(sys.argv[1]).write_text(ideal['id'])
