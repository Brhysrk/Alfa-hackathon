import json
from decimal import Decimal
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, inspect, create_engine
from sqlalchemy.orm import Session
from app.main import create_app
from app.catalog import Catalog, annuity
from app.decisions import DecisionEngine
from app.integrations.mock_base import MockStore
from app.models import Base, BankReview, Evaluation
from app.scoring import ScorecardAdapter, ScoringUnavailable
from golden_flow import PERSONAS
from helpers import MANAGER, PAYLOAD, auth, create, submit, payload, as_persona, snapshot_for, spy_integrations

# Ручное одобрение ограничено допустимой нагрузкой по денежному потоку (см. docs/decision-policy.md), поэтому для
# проверок решений сотрудника нужна заявка, которую поток действительно выдерживает: ИП младше года на 150 000 ₽.
REVIEW_LOGIN = PERSONAS["young_ip"]["login"]
REVIEW = payload("young_ip", amount="150000.00")  # грейд D: уходит на ручной разбор при любой сумме
APPROVE = {"outcome": "approved", "approved_amount": "150000.00", "term_months": 12,
           "rate": 28, "reasons": ["Сведения проверены кредитным специалистом"],
           "comment": "Внутренняя проверка оборота завершена"}
INFO = {"message": "Подтвердите выписку", "fields": [
    {"key": "has_bank_statement", "label": "Выписка за 12 месяцев", "type": "boolean", "required": True}]}


def test_roles_and_route_isolation(settings):
    with TestClient(create_app(settings)) as c:
        client, bank = auth(c, REVIEW_LOGIN), auth(c, MANAGER)
        for username, role in [("demo01@alfa-demo.test", "client"), (MANAGER, "bank")]:
            assert c.post('/auth/login', json={'username': username, 'password': 'test-password-long'}).json()['role'] == role
        assert c.post('/auth/login', json={'username': MANAGER, 'password': 'wrong'}).status_code == 401
        assert c.post('/auth/login', json={'username': 'demo01@alfa-demo.test', 'password': 'test-password-long', 'role': 'bank'}).status_code == 422
        url, item = submit(c, client, REVIEW)
        bank_url = '/bank' + url
        for path, method, body in [('/bank/applications', 'GET', None), (bank_url, 'GET', None),
                                   (bank_url + '/decision', 'POST', APPROVE)]:
            assert c.request(method, path, headers=client, json=body).status_code == 403
            assert c.request(method, path, json=body).status_code == 401
        assert c.get('/applications', headers=bank).status_code == 403
        assert c.get(url, headers=bank).status_code == 403
        assert c.patch(url, headers=bank, json={'purpose': 'wrong'}).status_code == 403
        assert c.post('/applications', headers=bank, json=PAYLOAD).status_code == 403
        for action, body in [('submit', None), ('info', {}), ('accept', None), ('decline', None), ('sign', {'code': '1234'})]:
            assert c.post(url + '/' + action, headers=bank, json=body).status_code == 403
        assert c.get('/bank/applications/missing', headers=bank).status_code == 404
        assert c.post('/bank/applications/missing/decision', headers=bank, json=APPROVE).status_code == 404


def test_queue_filters_pagination_and_enrichment(settings):
    with TestClient(create_app(settings)) as c:
        bank = auth(c, MANAGER)
        draft = create(c, auth(c))
        review_url, review, _ = as_persona(c, 'borderline')
        _, approved, first = as_persona(c, 'investment')
        queue = c.get('/bank/applications', headers=bank).json()
        assert [a['id'] for a in queue] == [approved['id'], review['id']]  # черновик банку не виден
        assert queue[0]['inn'] == PERSONAS['investment']['payload']['inn'] and queue[0]['client_name'] == 'ООО «Техно Маш»'
        drafts = c.get('/bank/applications?status=draft', headers=bank).json()
        assert [a['id'] for a in drafts] == [draft.split('/')[-1]] and drafts[0]['grade'] is None
        filtered = c.get('/bank/applications?status=manual_review,counter_offer', headers=bank).json()
        assert {a['id'] for a in filtered} == {review['id'], approved['id']}
        assert c.get('/bank/applications?limit=1&offset=1', headers=bank).json() == [queue[1]]
        for query in ['status=made_up', 'status=', 'status=manual_review,', 'limit=0', 'limit=101', 'offset=-1']:
            assert c.get('/bank/applications?' + query, headers=bank).status_code == 422
        detail = c.get('/bank' + review_url, headers=bank).json()
        inn = PERSONAS['borderline']['payload']['inn']
        assert detail['client']['inn'] == inn and detail['client']['type'] == 'OOO'
        raw = MockStore(settings.data_dir)
        assert Decimal(detail['enrichment']['fns']['revenue_last_year']) == Decimal(str(raw.row('financials', inn).revenue))
        assert detail['enrichment']['bki']['requests_30d'] == int(raw.row('bki', inn).inquiries_30d)
        assert detail['reviews'] == [] and detail['updated_at'] >= detail['created_at']
        assert c.get('/applications/' + approved['id'], headers=auth(c, REVIEW_LOGIN)).status_code == 404


def test_card_shows_the_stored_snapshot_pipeline_log_and_consent(settings):
    integrations, calls, _ = spy_integrations(settings)
    with TestClient(create_app(settings, integrations=integrations)) as c:
        url, item, _ = as_persona(c, 'seasonal')
        made = len(calls)
        bank = auth(c, MANAGER)
        detail = c.get('/bank' + url, headers=bank).json()
        again = c.get('/bank' + url, headers=bank).json()
        assert len(calls) == made and again == detail  # карточка читает снимок и не ходит в источники
        assert detail['enrichment']['egrul']['okved'] == '01.11'
        assert [s['source'] for s in detail['sources']] == ['crm', 'egrul', 'fns', 'courts', 'abs_turnover', 'bki']
        assert all(s['attempts'][-1]['status'] == 'ok' and s['response'] for s in detail['sources'])
        assert [s['step'] for s in detail['steps']] == ['checking', 'enrichment', 'scoring', 'decision']
        assert all(isinstance(s['details'], dict) for s in detail['steps'])
        assert detail['steps'][1]['details']['sources'][0]['source'] == 'crm'
        assert detail['steps'][2]['details']['grade'] == item['scoring']['grade']
        assert detail['consents'][0]['kind'] == 'bki_request' and detail['consents'][0]['text_version']
        public = c.get(url, headers=auth(c, PERSONAS['seasonal']['login'])).json()
        assert all('details' not in s for s in public['steps'])


@pytest.mark.parametrize('outcome', ['approved', 'counter_offer', 'info_requested', 'rejected'])
def test_bank_decisions_client_visibility_and_restart(settings, outcome):
    with TestClient(create_app(settings)) as c:
        client, bank = auth(c, REVIEW_LOGIN), auth(c, MANAGER)
        url, original = submit(c, client, REVIEW)
        body = {**APPROVE, 'outcome': outcome}
        if outcome == 'counter_offer':
            body.update(approved_amount='100000.00', term_months=12, rate=26)
        elif outcome in ('info_requested', 'rejected'):
            body = {k: v for k, v in body.items() if k not in ('approved_amount', 'term_months', 'rate')}
            if outcome == 'info_requested': body['info_request'] = INFO
        response = c.post('/bank' + url + '/decision', headers=bank, json=body)
        assert response.status_code == 200, response.text
        detail = response.json()
        public = c.get(url, headers=client).json()
        assert detail['status'] == public['status'] == outcome
        assert public['decision']['source'] == 'bank' and public['decision']['manual_policy_version'] == 'manual-0.5.0'
        assert public['decision']['reasons'] == body['reasons']
        assert body['comment'] not in json.dumps(public, ensure_ascii=False)
        assert 'reviews' not in public and 'employee_id' not in json.dumps(public)
        assert detail['reviews'][0]['comment'] == body['comment'] and detail['reviews'][0]['employee_id'] == MANAGER
        assert public['amount'] == original['amount'] and public['term_months'] == original['term_months']
        assert c.post('/bank' + url + '/decision', headers=bank, json=body).status_code == 409
        with Session(c.app.state.engine) as session:
            evaluations = session.scalars(select(Evaluation).where(Evaluation.application_id == original['id']).order_by(Evaluation.id)).all()
            assert len(evaluations) == 2
            assert session.scalar(select(BankReview)).evaluation_id == evaluations[-1].id
            if outcome in ('approved', 'counter_offer'):
                f = evaluations[-1].features
                expected_payment = annuity(Decimal(body['approved_amount']), Decimal(str(body['rate'])) / 100, body['term_months'])
                assert public['decision']['monthly_payment'] == str(expected_payment)
                assert Decimal(f['new_payment']) == expected_payment
                assert f['requested_rate'] == body['rate'] / 100
                assert public['scoring'] == public['decision']['offer_scoring'] == evaluations[-1].result
                if outcome == 'counter_offer': assert f['pti'] < evaluations[0].features['pti']
        if outcome in ('approved', 'counter_offer'):
            assert c.post(url + '/accept', headers=client).json()['status'] == 'signing'
            assert c.post(url + '/sign', headers=client, json={'code': '1234'}).json()['status'] == 'issued'
        elif outcome == 'info_requested':
            assert c.post(url + '/info', headers=client, json={'has_bank_statement': True}).json()['status'] == 'manual_review'
            reject = {'outcome': 'rejected', 'reasons': ['После проверки принято решение об отказе'], 'comment': 'Повторный разбор'}
            assert c.post('/bank' + url + '/decision', headers=auth(c, 'manager02@alfa-demo.test'), json=reject).status_code == 200
        else:
            assert c.post(url + '/accept', headers=client).status_code == 409
        final = c.get(url, headers=client).json()
    with TestClient(create_app(settings)) as c:
        assert c.get(url, headers=auth(c, REVIEW_LOGIN)).json() == final
        assert c.get('/bank' + url, headers=auth(c, MANAGER)).json()['reviews'][0]['comment'] == APPROVE['comment']


@pytest.mark.parametrize('changes', [
    {'approved_amount': None}, {'approved_amount': 'NaN'}, {'approved_amount': '5000000'},
    {'approved_amount': '2000000'}, {'term_months': True}, {'term_months': 120},
    {'rate': 18}, {'rate': 30}, {'rate': 20}, {'monthly_payment': '1'}, {'comment': '   '},
    {'reasons': []}, {'reasons': [' ']}, {'outcome': 'issued'},
    {'outcome': 'counter_offer'}, {'outcome': 'rejected'}, {'info_request': INFO},
])
def test_invalid_bank_decisions_leave_no_trace(settings, changes):
    with TestClient(create_app(settings)) as c:
        client, bank = auth(c, REVIEW_LOGIN), auth(c, MANAGER)
        url, original = submit(c, client, REVIEW)
        r = c.post('/bank' + url + '/decision', headers=bank, json={**APPROVE, **changes})
        assert r.status_code == 422, r.text
        assert c.get(url, headers=client).json() == original
        assert c.get('/bank' + url, headers=bank).json()['reviews'] == []
        with Session(c.app.state.engine) as session:
            assert len(session.scalars(select(Evaluation)).all()) == 1


@pytest.mark.parametrize('field', [
    {'key': 'passport', 'label': 'Паспорт', 'type': 'file'},
    {'key': 'has_bank_statement', 'label': 'Выписка', 'type': 'number'},
    {'key': 'declared_revenue', 'label': 'Выручка', 'type': 'number', 'required': False},
])
def test_info_request_rejects_unsupported_fields(settings, field):
    with TestClient(create_app(settings)) as c:
        client, bank = auth(c, REVIEW_LOGIN), auth(c, MANAGER)
        url, _ = submit(c, client, REVIEW)
        body = {'outcome': 'info_requested', 'comment': 'Запрошены сведения', 'reasons': ['Нужно уточнение'],
                'info_request': {'message': 'Предоставьте данные', 'fields': [field]}}
        assert c.post('/bank' + url + '/decision', headers=bank, json=body).status_code == 422


def test_bank_model_failure_rolls_back(settings):
    class FailAfterFirst:
        def __init__(self):
            self.real = ScorecardAdapter(settings, Catalog(f'{settings.data_dir}/products.csv'))
            self.calls = 0
        def score(self, request):
            self.calls += 1
            if self.calls > 1: raise ScoringUnavailable('Test failure')
            return self.real.score(request)
    with TestClient(create_app(settings, FailAfterFirst())) as c:
        client, bank = auth(c, REVIEW_LOGIN), auth(c, MANAGER)
        url, original = submit(c, client, REVIEW)
        assert c.post('/bank' + url + '/decision', headers=bank, json=APPROVE).status_code == 503
        assert c.get(url, headers=client).json() == original
        assert c.get('/bank' + url, headers=bank).json()['reviews'] == []


@pytest.mark.parametrize('change', ['hard_stop', 'overdue', 'documents', 'age', 'revenue', 'grade', 'pti'])
def test_manual_approval_cannot_bypass_risk_limits(settings, change):
    catalog = Catalog(f'{settings.data_dir}/products.csv')
    adapter = ScorecardAdapter(settings, catalog)
    request = SimpleNamespace(id='manual-limit', snapshot=snapshot_for(settings, 'young_ip'), **{**REVIEW, 'amount': Decimal(REVIEW['amount'])})
    features, result = adapter.score(request)
    if change == 'hard_stop': features['in_liquidation'] = True
    if change == 'overdue': features['dpd90_count'] = 1
    if change == 'documents': features['has_bank_statement'] = False
    if change == 'age': features['business_age_years'] = 0
    if change == 'revenue': features['monthly_revenue'] = 0
    if change == 'grade': result['grade'] = 'F'
    if change == 'pti': features['bki_monthly_payment'] = features['monthly_revenue']
    with pytest.raises(ValueError):
        DecisionEngine(settings.policy_path, catalog).validate_manual_offer(request, features, result)


def test_additive_bank_table_upgrade_and_non_review_conflict(settings):
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name != 'bank_reviews'])
    assert 'bank_reviews' not in inspect(engine).get_table_names()
    engine.dispose()
    with TestClient(create_app(settings)) as c:
        assert 'bank_reviews' in inspect(c.app.state.engine).get_table_names()
        client, bank = auth(c), auth(c, MANAGER)
        url, original = submit(c, client)
        assert c.post('/bank' + url + '/decision', headers=bank, json=APPROVE).status_code == 409
        assert c.get(url, headers=client).json() == original
