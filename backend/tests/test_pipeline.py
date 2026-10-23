import time
from dataclasses import replace
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.catalog import Catalog, annuity
from app.integrations import SOURCES, Integrations, SourceNotFound
from app.main import create_app
from app.models import Application, Consent, Event, SourceResponse, PipelineStep
from golden_flow import PERSONAS, evaluations
from helpers import CONSENT, MANAGER, PAYLOAD, as_persona, auth, create, payload, spy_integrations


def rows(client, model, application_id=None):
    with Session(client.app.state.engine) as session:
        query = select(model)
        if application_id is not None:
            query = query.where(model.application_id == application_id)
        return session.scalars(query.order_by(model.id)).all()


def test_me_returns_company_from_login(settings):
    with TestClient(create_app(settings)) as c:
        me = c.get('/me', headers=auth(c)).json()
        assert me['role'] == 'client' and me['company']['inn'] == PAYLOAD['inn']
        assert me['company']['name'] == 'ООО «Ромашка Логистик»' and me['company']['representative']['role'] == 'director'
        assert me['last_request']['product_id'] == 'OBOR' and me['last_request']['amount'] == '10000000.00'
        assert me['consents']['bki_request']['version'] and me['consents']['bki_request']['text']
        ip = c.get('/me', headers=auth(c, PERSONAS['greedy']['login'])).json()
        assert ip['company']['legal_form'] == 'ИП' and ip['company']['representative']['role'] == 'owner'
        bank = c.get('/me', headers=auth(c, MANAGER)).json()
        assert bank['role'] == 'bank' and bank['company'] is None


def test_credit_history_is_requested_only_with_a_stored_consent(settings):
    integrations, calls, _ = spy_integrations(settings)
    with TestClient(create_app(settings, integrations=integrations)) as c:
        h = auth(c)
        url = create(c, h)
        for body in (None, {}, {'consent_bki': False}, {'consent_bki': 'yes'}, {'consent_bki': True, 'extra': 1}):
            assert c.post(url + '/submit', headers=h, json=body).status_code == 422
        assert c.get(url, headers=h).json()['status'] == 'draft' and rows(c, Consent) == []
        assert [name for name, *_ in calls] == ['crm']  # без согласия запрошено только досье при создании заявки
        done = c.post(url + '/submit', headers=h, json=CONSENT).json()
        assert done['status'] == 'approved'
        consent = rows(c, Consent)
        assert len(consent) == 1 and consent[0].kind == 'bki_request' and consent[0].owner_id == 'demo01@alfa-demo.test'
        bki = [r for r in rows(c, SourceResponse) if r.source == 'bki']
        assert bki[0].request['consent_id'] == consent[0].id and bki[0].response['consent_id'] == consent[0].id
        assert [name for name, *_ in calls].count('bki') == 1


def test_client_sees_stage_summaries_with_timestamps(settings):
    with TestClient(create_app(settings)) as c:
        _, item, h = as_persona(c, 'ideal')
        steps = item['steps']
        assert [(s['step'], s['status']) for s in steps] == [('checking', 'ok'), ('enrichment', 'ok'), ('scoring', 'ok'), ('decision', 'ok')]
        assert all(set(s) == {'step', 'status', 'text', 'started_at', 'finished_at'} for s in steps)
        assert all(a['started_at'] <= a['finished_at'] <= b['started_at'] for a, b in zip(steps, steps[1:]))
        assert 'Получили данные' in steps[1]['text'] and 'Бюро кредитных историй' in steps[1]['text']
        listing = c.get('/applications', headers=h).json()
        assert listing[0]['steps'] == steps


def test_default_scenario_succeeds_on_the_second_attempt(settings):
    with TestClient(create_app(settings)) as c:
        _, item, _ = as_persona(c, 'investment')
        assert item['status'] == 'approved'
        bki = [r for r in rows(c, SourceResponse, item['id']) if r.source == 'bki']
        assert [(r.attempt, r.status) for r in bki] == [(1, 'timeout'), (2, 'ok')]
        assert bki[0].response is None and 'timeout' in bki[0].error
        detail = c.get('/bank/applications/' + item['id'], headers=auth(c, MANAGER)).json()
        bki_source = next(s for s in detail['sources'] if s['source'] == 'bki')
        assert [a['status'] for a in bki_source['attempts']] == ['timeout', 'ok'] and bki_source['response']
        report = {s['source']: s for s in detail['steps'][1]['details']['sources']}
        assert report['bki']['attempts'] == 2 and report['egrul']['attempts'] == 1


def test_demo_persona_with_fns_outage_needs_one_retry(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c, PERSONAS['taxdebt']['login'])
        url = create(c, h, payload('taxdebt'))
        stopped = c.post(url + '/submit', headers=h, json=CONSENT).json()
        assert stopped['status'] == 'submitted' and stopped['next_action'] == 'retry_check'
        assert 'ФНС' in stopped['steps'][-1]['text']
        done = c.post(url + '/retry', headers=h).json()
        assert done['status'] == 'approved'
        fns = [(r.attempt, r.status) for r in rows(c, SourceResponse, done['id']) if r.source == 'fns']
        assert fns == [(1, 'unavailable'), (2, 'unavailable'), (3, 'ok')]
        assert [(r.attempt, r.status) for r in rows(c, SourceResponse, done['id']) if r.source == 'egrul'] == [(1, 'ok')]


def test_outage_stops_the_run_and_retry_asks_only_the_failed_source(settings):
    integrations, calls, failures = spy_integrations(settings, {'bki': 2})
    with TestClient(create_app(settings, integrations=integrations)) as c:
        h = auth(c)
        url = create(c, h)
        item = c.post(url + '/submit', headers=h, json=CONSENT).json()
        assert item['status'] == 'submitted' and item['next_action'] == 'retry_check'
        assert [(s['step'], s['status']) for s in item['steps']] == [('checking', 'ok'), ('enrichment', 'failed')]
        assert 'Бюро кредитных историй' in item['steps'][-1]['text']
        assert [e['status'] for e in item['events']] == ['draft', 'submitted', 'checking', 'enrichment', 'submitted']
        assert [name for name, *_ in calls].count('bki') == 2 and [name for name, *_ in calls].count('egrul') == 1
        assert c.get(url, headers=h).json() == item
        done = c.post(url + '/retry', headers=h).json()
        assert done['status'] == 'approved' and [s['step'] for s in done['steps']] == ['checking', 'enrichment', 'scoring', 'decision']
        names = [name for name, *_ in calls]
        assert names.count('bki') == 3 and names.count('egrul') == 1 and names.count('crm') == 1  # досье взято один раз, при создании заявки
        bki = [(r.attempt, r.status) for r in rows(c, SourceResponse) if r.source == 'bki']
        assert bki == [(1, 'unavailable'), (2, 'unavailable'), (3, 'ok')]  # счёт попыток сквозной по заявке
        assert failures['bki'] == 0


class FailingPort:
    def __init__(self, name, error=None, response=None):
        self.name, self.error, self.response, self.calls = name, error, response, 0

    def fetch(self, key, *, attempt=1, **context):
        self.calls += 1
        if self.error:
            raise self.error
        return self.response


def with_port(settings, port):
    base = spy_integrations(settings)[0]
    return Integrations(**{name: (port if name == port.name else base.get(name)) for name in SOURCES})


def test_not_found_and_broken_responses_are_not_retried(settings):
    settings = replace(settings, pipeline_attempts=3)
    for port, status in ((FailingPort('egrul', SourceNotFound('нет такой компании')), 'not_found'),
                         (FailingPort('fns', response={'inn': 'x'}), 'error'),
                         (FailingPort('courts', error=ValueError('boom')), 'error')):
        with TestClient(create_app(settings, integrations=with_port(settings, port))) as c:
            h = auth(c)
            url = create(c, h)
            item = c.post(url + '/submit', headers=h, json=CONSENT).json()
            assert item['next_action'] == 'retry_check' and port.calls == 1
            attempts = [(r.source, r.status) for r in rows(c, SourceResponse, item['id']) if r.source == port.name]
            assert attempts == [(port.name, status)]


def test_unexpected_exception_does_not_leave_the_application_hanging(settings):
    class Broken:
        def score(self, app):
            raise RuntimeError('bug')
    with TestClient(create_app(settings, Broken())) as c:
        h = auth(c)
        item = c.post(create(c, h) + '/submit', headers=h, json=CONSENT).json()
        assert item['status'] == 'submitted' and item['next_action'] == 'retry_check'
        assert item['steps'][-1]['step'] == 'internal' and 'Внутренняя ошибка' in item['steps'][-1]['text']


def test_info_answer_reuses_the_snapshot(settings):
    integrations, calls, _ = spy_integrations(settings)
    with TestClient(create_app(settings, integrations=integrations)) as c:
        url, first, h = as_persona(c, 'nodocs')
        made = list(calls)
        answered = c.post(url + '/info', headers=h, json={'has_bank_statement': True, 'has_financial_statements': True}).json()
        assert answered['status'] != 'info_requested' and calls == made
        assert 'Использовали данные, полученные ранее' in answered['steps'][1]['text']
        assert [e['status'] for e in answered['events']][:6] == ['draft', 'submitted', 'checking', 'enrichment', 'scoring', 'scored']
        assert 'info_requested' in [e['status'] for e in answered['events']]
        assert len(evaluations(c, first['id'])) == 2


def test_background_mode_answers_immediately_and_finishes_later(settings):
    settings = replace(settings, pipeline_mode='background', mock_latency_ms=80)
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        url = create(c, h)
        started = time.perf_counter()
        item = c.post(url + '/submit', headers=h, json=CONSENT).json()
        assert time.perf_counter() - started < 0.5
        assert item['status'] in ('submitted', 'checking', 'enrichment', 'scoring') and item['next_action'] == 'wait_check'
        deadline, seen = time.time() + 20, set()
        while time.time() < deadline:
            current = c.get(url, headers=h).json()
            seen.add(current['status'])
            if current['status'] == 'approved':
                break
            time.sleep(0.03)
        assert current['status'] == 'approved' and current['next_action'] == 'accept_or_decline'
        assert [s['step'] for s in current['steps']] == ['checking', 'enrichment', 'scoring', 'decision']
        assert seen & {'checking', 'enrichment', 'scoring', 'submitted'}
        assert c.post(url + '/submit', headers=h, json=CONSENT).json() == current


def test_restart_returns_interrupted_applications_to_retry(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        url = create(c, h)
        application_id = url.split('/')[-1]
        with Session(c.app.state.engine) as session:  # процесс остановили посреди обогащения
            item = session.get(Application, application_id)
            item.status = 'enrichment'
            item.events.append(Event(status='submitted'))
            item.events.append(Event(status='enrichment'))
            session.add(Consent(application_id=application_id, owner_id=item.owner_id, kind='bki_request', text_version='test'))
            session.commit()
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        stuck = c.get(url, headers=h).json()
        assert stuck['status'] == 'submitted' and stuck['next_action'] == 'retry_check'
        assert stuck['steps'][-1]['step'] == 'interrupted' and 'перезапуском' in stuck['steps'][-1]['text']
        assert c.post(url + '/retry', headers=h).json()['status'] == 'approved'
    with TestClient(create_app(settings)) as c:  # завершённые заявки перезапуск не трогает
        assert c.get(url, headers=auth(c)).json()['status'] == 'approved'
        assert len([s for s in rows(c, PipelineStep) if s.step == 'interrupted']) == 1


def test_retry_is_a_noop_when_nothing_failed(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        url = create(c, h)
        assert c.post(url + '/retry', headers=h).status_code == 409
        done = c.post(url + '/submit', headers=h, json=CONSENT).json()
        assert c.post(url + '/retry', headers=h).json() == done


def test_preliminary_offers_use_turnover_only(settings):
    integrations, calls, _ = spy_integrations(settings)
    catalog = Catalog(f'{settings.data_dir}/products.csv')
    with TestClient(create_app(settings, integrations=integrations)) as c:
        offers = c.get('/me/offers', headers=auth(c)).json()
        assert [o['product_id'] for o in offers] == list(catalog.products) and all(o['basis'] for o in offers)
        assert {name for name, *_ in calls} == {'crm', 'abs_turnover'}  # реестры и БКИ не запрашиваются
        monthly = Decimal(str(sum(m['credit'] for m in integrations.abs_turnover.fetch(PAYLOAD['inn'])['months']))) / 12
        for o in offers:
            product = catalog.products[o['product_id']]
            assert o['eligible'] and o['reason'] is None
            amount = Decimal(o['available_amount'])
            assert Decimal(product['min_amount']) <= amount <= Decimal(product['max_amount']) and amount % 1000 == 0
            assert annuity(amount, catalog.rate(o['product_id']), o['reference_term_months']) <= Decimal('0.4') * monthly
            assert annuity(amount + 1000, catalog.rate(o['product_id']), o['reference_term_months']) > Decimal('0.4') * monthly \
                or amount == Decimal(product['max_amount'])
        young = c.get('/me/offers', headers=auth(c, PERSONAS['young_ip']['login'])).json()
        refused = {o['product_id']: o for o in young if not o['eligible']}
        assert refused and all(o['available_amount'] is None and o['reason'] for o in refused.values())
        assert c.get('/me/offers', headers=auth(c, MANAGER)).status_code == 403
