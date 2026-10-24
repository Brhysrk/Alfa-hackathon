from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.main import create_app
from app.catalog import Catalog, annuity
from app.models import Evaluation, Application, Event, ScoringResult, ApplicationInfo, SourceResponse, Base
from app.scoring import ScorecardAdapter, ScoringUnavailable, FEATURES, load_module
from golden_flow import PERSONAS, evaluations, info_answer
from helpers import PASSWORD, PAYLOAD, CONSENT, auth, create, submit, payload, as_persona, snapshot_for


def test_full_lifecycle_and_restart(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        url = create(c, h)
        assert c.patch(url, headers=h, json={"purpose": "Новая цель"}).status_code == 200
        result = c.post(url + "/submit", headers=h, json=CONSENT).json()
        assert result["status"] == "approved" and result["scoring"]["score"] == 648
        assert result["next_action"] == "accept_or_decline"
        assert result["decision"]["policy_status"] == "demo_draft"
        assert [e["status"] for e in result["events"]] == ["draft", "submitted", "checking", "enrichment", "scoring", "scored", "approved"]
        assert c.post(url + "/submit", headers=h).json() == result
        assert c.post(url + "/submit", headers=h, json=CONSENT).json() == result
        assert c.patch(url, headers=h, json={"amount": "2000000"}).status_code == 409
        assert c.post(url + "/sign", headers=h, json={"code": "1234"}).status_code == 409
        accepted = c.post(url + "/accept", headers=h).json()
        assert accepted["status"] == "signing" and accepted["signing_code"] == "1234"
        assert c.post(url + "/accept", headers=h).json() == accepted
        assert c.post(url + "/sign", headers=h, json={"code": "1111"}).status_code == 422
        issued = c.post(url + "/sign", headers=h, json={"code": "1234"}).json()
        assert issued["status"] == "issued" and issued["next_action"] == "none"
        assert c.post(url + "/decline", headers=h).status_code == 409  # после выдачи отказаться нельзя, до подписания можно
        assert c.post(url + "/sign", headers=h, json={"code": "1234"}).json() == issued
        assert c.post(url + "/submit", headers=h).json() == issued
    with TestClient(create_app(settings)) as restarted:
        saved = restarted.get(url, headers=auth(restarted)).json()
        assert saved == issued and saved["purpose"] == "Новая цель"


def test_all_real_personas_and_catalog(settings):
    # Исходы по политике demo-0.5.0 (запас покрытия потоком 1,2): ideal и investment просят больше, чем выдерживает
    # денежный поток, greedy и taxdebt не покрывают платёж даже минимальной суммой.
    expected = {"ideal": "counter_offer", "greedy": "rejected", "nodocs": "info_requested", "delinquent": "rejected",
        "liquidation": "rejected", "young_ip": "manual_review", "taxdebt": "rejected", "investment": "counter_offer",
        "seasonal": "manual_review", "shell": "rejected", "borderline": "manual_review", "inconsistent": "info_requested"}
    with TestClient(create_app(settings)) as c:
        assert {p["id"] for p in c.get('/products').json()} == {"OBOR", "INV", "OVD", "EXP"}
        assert set(expected) == set(PERSONAS)
        for key in PERSONAS:
            url, result, h = as_persona(c, key)
            assert result["status"] == expected[key], key
            assert result["decision"]["reasons"] and result["decision"]["next_steps"]
            if result["status"] == "counter_offer":
                d = result["decision"]
                assert Decimal(d["approved_amount"]) < Decimal(result["amount"])
                assert d["offer_features"]["pti"] <= .4 + 1e-12
                assert d["cashflow_coverage"] >= d["capacity"]["cashflow_cover_min"] - 1e-9  # покрытие потоком не ниже политики
                assert Decimal(d["monthly_payment"]) == annuity(d["approved_amount"], Decimal(str(d["rate"])) / 100, d["term_months"])
                assert d["offer_scoring"]["model_version"] == result["scoring"]["model_version"]
                cancelled = c.post(url+'/decline', headers=h).json()
                assert cancelled["status"] == "cancelled"
                assert c.post(url+'/decline', headers=h).json() == cancelled
                assert c.post(url+'/accept', headers=h).status_code == 409


def test_dynamic_amount_term_and_external_feature_parity(settings):
    """Признаки по снимку источников совпадают с расчётом build_features по исходным таблицам."""
    catalog = Catalog(f'{settings.data_dir}/products.csv')
    adapter = ScorecardAdapter(settings, catalog)
    snapshot = snapshot_for(settings, "ideal")
    app = SimpleNamespace(id='test', snapshot=snapshot, **{**PAYLOAD, 'amount': Decimal('5000000')})
    small, result = adapter.score(app)
    app.amount = Decimal('10000000')
    large, result2 = adapter.score(app)
    app.term_months = 36
    longer, _ = adapter.score(app)
    assert small['pti'] < large['pti'] and longer['pti'] < large['pti']
    assert small['new_payment'] != large['new_payment'] != longer['new_payment']
    assert result2['score'] == 648 and result['model_version'] != 'TEST-ONLY'
    import pandas as pd
    module = load_module('direct_features', f'{settings.ml_scoring_dir}/features.py')
    tables = {k: v[v.inn == app.inn].copy() for k, v in module.load_tables(module.SYN).items()}
    tables['applications'] = pd.DataFrame([{'application_id':'direct','inn':app.inn,'app_date':settings.demo_date,
        'product_id':'OBOR','amount':float(app.amount),'term_m':36,'new_payment':float(annuity(app.amount, catalog.rate('OBOR'),36)),
        'has_bank_statement':True,'has_financial_statements':True}])
    row = module.build_features(tables).iloc[0]
    for name in FEATURES:
        assert longer[name] == pytest.approx(float(row[name]))


def test_info_reassessment_and_audit(settings):
    with TestClient(create_app(settings)) as c:
        url, first, h = as_persona(c, 'nodocs')
        assert first['info_request']['fields']
        assert c.post(url+'/info',headers=h,json={}).status_code == 422
        assert c.post(url+'/info',headers=h,json={'has_bank_statement':False,'has_financial_statements':True}).status_code == 422
        updated = c.post(url+'/info',headers=h,json={'has_bank_statement':True,'has_financial_statements':True})
        assert updated.status_code == 200, updated.text
        assert updated.json()['status'] != 'info_requested'
        stored = evaluations(c, first['id'])
        assert len(stored) == 2
        assert stored[0]['features']['account_margin'] is None
        assert stored[1]['features']['account_margin'] is not None
        with Session(c.app.state.engine) as session:
            assert session.scalars(select(Evaluation).where(Evaluation.application_id==first['id']).order_by(Evaluation.id)).all()[1].provided_info['has_bank_statement'] is True
        url, result, h = as_persona(c, 'inconsistent')
        assert result['info_request']['fields'][0]['key'] == 'declared_revenue'
        revenue = evaluations(c, result['id'])[0]['features']['monthly_revenue'] * 12
        r = c.post(url+'/info',headers=h,json={'declared_revenue':str(round(revenue,2))})
        assert r.status_code == 200 and r.json()['status'] != 'info_requested'


def test_access_isolation_all_routes(settings):
    with TestClient(create_app(settings)) as c:
        first, second = auth(c), auth(c,'demo02@alfa-demo.test')
        url=create(c,first)
        for suffix, body in [('/submit',CONSENT),('/retry',None),('/accept',None),('/decline',None),('/sign',{'code':'1234'}),('/info',{})]:
            assert c.post(url+suffix,headers=second,json=body).status_code == 404
            assert c.post(url+suffix,json=body).status_code == 401
        assert c.get(url,headers=second).status_code == 404
        assert c.patch(url,headers=second,json={'purpose':'wrong'}).status_code == 404
        assert c.get('/applications',headers=second).json() == []
        for path in ('/me', '/me/offers'):
            assert c.get(path).status_code == 401
        assert c.get('/demo/clients',headers=first).status_code == 404
        assert c.get('/companies/1699900019',headers=first).status_code == 404
        assert c.get(url,headers={'Authorization':'Bearer bad.token'}).status_code == 401


@pytest.mark.parametrize('changes',[{'inn':'7707083894'}, {'amount':'-1'},{'amount':'NaN'},
    {'amount':'0.001'},{'amount':'299999'},{'amount':'30000001'},{'term_months':0},{'term_months':True},
    {'term_months':37},{'product_id':'unknown'},{'owner_id':'intruder'},{'purpose':'   '},{'inn':'１２３４５６７８９０'}])
def test_input_validation(settings,changes):
    with TestClient(create_app(settings)) as c:
        assert c.post('/applications',headers=auth(c),json={**PAYLOAD,**changes}).status_code == 422


def test_company_comes_from_login_not_from_the_form(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        for foreign in ('7707083893', PERSONAS['greedy']['payload']['inn']):  # неизвестная компания и компания другого клиента
            assert c.post('/applications',headers=h,json={**PAYLOAD,'inn':foreign}).status_code == 403
        without_inn = {k: v for k, v in PAYLOAD.items() if k != 'inn'}
        created = c.post('/applications',headers=h,json=without_inn)
        assert created.status_code == 201 and created.json()['inn'] == PAYLOAD['inn']
        assert c.patch('/applications/'+created.json()['id'],headers=h,json={'inn':PERSONAS['greedy']['payload']['inn']}).status_code == 422
        with Session(c.app.state.engine) as session:
            crm = session.scalars(select(SourceResponse).where(SourceResponse.application_id==created.json()['id'])).all()
            assert [(r.source, r.status) for r in crm] == [('crm','ok')]
            assert crm[0].response['company']['inn'] == PAYLOAD['inn']


def test_patch_combined_terms_and_alias(settings):
    with TestClient(create_app(settings)) as c:
        h=auth(c);url=create(c,h,{**PAYLOAD,'product_id':'working_capital'})
        assert c.get(url,headers=h).json()['product_id']=='OBOR'
        assert c.patch(url,headers=h,json={'amount':None}).status_code==422
        assert c.patch(url,headers=h,json={'product_id':'EXP'}).status_code==422
        assert c.patch(url,headers=h,json={'product_id':'EXP','amount':'1000000'}).status_code==200
        assert c.post(url+'/info',headers=h,json={}).status_code==409


def test_missing_model_stops_the_pipeline_and_retry_reuses_collected_data(settings, tmp_path):
    broken = replace(settings, ml_scoring_dir=str(tmp_path/'absent'))
    with TestClient(create_app(broken)) as c:
        h = auth(c); url = create(c, h)
        item = c.post(url+'/submit', headers=h, json=CONSENT).json()
        assert item['status'] == 'submitted' and item['next_action'] == 'retry_check'
        assert item['scoring'] is None and item['decision'] is None
        assert [(s['step'], s['status']) for s in item['steps']] == [('checking','ok'), ('enrichment','ok'), ('scoring','failed')]
        assert 'details' not in item['steps'][0] and 'Оценка временно недоступна' in item['steps'][-1]['text']
        assert [e['status'] for e in item['events']][-2:] == ['scoring', 'submitted']
        assert c.get(url, headers=h).json() == item
        again = c.post(url+'/retry', headers=h).json()  # модель по-прежнему недоступна
        assert again['status'] == 'submitted' and again['next_action'] == 'retry_check'
        with Session(c.app.state.engine) as session:
            assert len(session.scalars(select(Evaluation)).all()) == 0

    class FailsOnce:
        def __init__(self):
            self.real, self.calls = ScorecardAdapter(settings, Catalog(f'{settings.data_dir}/products.csv')), 0
        def score(self, app):
            self.calls += 1
            if self.calls == 1: raise ScoringUnavailable('test failure')
            return self.real.score(app)
    with TestClient(create_app(settings, FailsOnce())) as c:
        h = auth(c); url = create(c, h)
        failed = c.post(url+'/submit', headers=h, json=CONSENT).json()
        assert failed['next_action'] == 'retry_check'
        with Session(c.app.state.engine) as session:
            collected = len(session.scalars(select(SourceResponse)).all())
        done = c.post(url+'/retry', headers=h).json()
        assert done['status'] == 'approved' and done['next_action'] == 'accept_or_decline'
        assert [s['step'] for s in done['steps']] == ['checking', 'enrichment', 'scoring', 'decision']
        assert 'Использовали данные, полученные ранее' in done['steps'][1]['text']
        with Session(c.app.state.engine) as session:
            assert len(session.scalars(select(SourceResponse)).all()) == collected  # источники повторно не опрашивались
        assert c.post(url+'/retry', headers=h).json() == done


def test_info_failure_keeps_the_answer_and_can_be_retried(settings):
    class FailsOnSecond:
        def __init__(self):
            self.real, self.calls = ScorecardAdapter(settings, Catalog(f'{settings.data_dir}/products.csv')), 0
        def score(self, app):
            self.calls += 1
            if self.calls == 2: raise ScoringUnavailable('test failure')
            return self.real.score(app)
    with TestClient(create_app(settings, FailsOnSecond())) as c:
        url, first, h = as_persona(c, 'nodocs')
        assert first['status'] == 'info_requested'
        answer = c.post(url+'/info', headers=h, json={'has_bank_statement': True, 'has_financial_statements': True}).json()
        assert answer['status'] == 'submitted' and answer['next_action'] == 'retry_check'
        with Session(c.app.state.engine) as session:
            assert session.get(ApplicationInfo, first['id']).data['has_bank_statement'] is True
        finished = c.post(url+'/retry', headers=h).json()
        assert finished['status'] not in ('submitted', 'info_requested')
        assert len(evaluations(c, first['id'])) == 2


def test_wrong_password_openapi_health_and_cors(settings):
    with TestClient(create_app(settings)) as c:
        assert c.get('/health').json()['database']=='ok'
        assert c.post('/auth/login',json={'username':'demo01@alfa-demo.test','password':'wrong'}).status_code==401
        schema=c.get('/openapi.json').json()
        for action in ('submit','retry','info','accept','decline','sign'):
            assert '/applications/{application_id}/'+action in schema['paths']
        assert '/me' in schema['paths'] and '/me/offers' in schema['paths']
        assert '/demo/clients' not in schema['paths'] and '/companies/{inn}' not in schema['paths']
        assert c.get('/docs').status_code==200
        assert c.options('/applications',headers={'Origin':settings.cors_origin,'Access-Control-Request-Method':'POST'}).headers['access-control-allow-origin']==settings.cors_origin


def test_upgrade_existing_scored_database(settings):
    from sqlalchemy import create_engine
    engine=create_engine(settings.database_url)
    Base.metadata.create_all(engine,tables=[Application.__table__,Event.__table__,ScoringResult.__table__])
    with Session(engine) as s:
        item=Application(owner_id='demo01@alfa-demo.test',status='scored',**{**PAYLOAD,'amount':Decimal(PAYLOAD['amount'])})
        item.events=[Event(status='draft'),Event(status='scored')]
        s.add(item);s.commit();application_id=item.id
    engine.dispose()
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        assert c.post(f'/applications/{application_id}/submit',headers=h).status_code==422  # нужно согласие
        r=c.post(f'/applications/{application_id}/submit',headers=h,json=CONSENT)
        assert r.status_code==200 and r.json()['status']=='approved'
        assert r.json()['decision'] is not None
        with Session(c.app.state.engine) as session:  # досье клиента для старой заявки запрошено конвейером
            assert 'crm' in {x.source for x in session.scalars(select(SourceResponse)).all()}


def test_changed_requests_persist_current_features(settings):
    with TestClient(create_app(settings)) as c:
        h=auth(c)
        _, small=submit(c,h,{**PAYLOAD,'amount':'5000000'})
        _, large=submit(c,h,{**PAYLOAD,'amount':'10000000','term_months':12})
        a, b = evaluations(c, small['id'])[0], evaluations(c, large['id'])[0]
        assert a['features']['pti'] < b['features']['pti']
        assert Decimal(a['features']['new_payment']) < Decimal(b['features']['new_payment'])
        again=c.post('/applications/'+large['id']+'/submit',headers=h,json=CONSENT).json()
        assert again==large
        assert len(evaluations(c, large['id']))==1


def test_capacity_decline_and_bki_review_without_persona_exceptions(settings):
    from app.decisions import DecisionEngine
    catalog=Catalog(f'{settings.data_dir}/products.csv')
    adapter=ScorecardAdapter(settings,catalog)
    rules=DecisionEngine(settings.policy_path,catalog)
    application=SimpleNamespace(id='boundary',snapshot=snapshot_for(settings,'ideal'),**{**PAYLOAD,'amount':Decimal('300000')})
    f,r=adapter.score(application)
    # A strong score cannot override exhausted repayment capacity.
    f['bki_monthly_payment']=f['monthly_revenue']
    assert rules.decide(application,f,r,adapter)['outcome']=='rejected'
    # A thin credit file requires review even with the same strong score.
    f['bki_monthly_payment']=0
    f['thin_file']=True
    assert rules.decide(application,f,r,adapter)['outcome']=='manual_review'
