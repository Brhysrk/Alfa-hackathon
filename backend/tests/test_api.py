from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.main import create_app
from app.config import Settings
from app.catalog import Catalog, annuity
from app.models import Evaluation, Application, Event, ScoringResult, ApplicationInfo, Base
from app.scoring import ScorecardAdapter, CompanyData, ScoringUnavailable, FEATURES

PAYLOAD = {"inn": "1699900019", "product_id": "OBOR", "amount": "10000000.00", "term_months": 24, "purpose": "Закупка материалов"}

@pytest.fixture
def settings(tmp_path):
    return Settings(f"sqlite:///{tmp_path}/test.db", "s" * 40, "test-password-long")


def auth(client, username="demo01@alfa-demo.test"):
    response = client.post("/auth/login", json={"username": username, "password": "test-password-long"})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def create(client, headers, payload=PAYLOAD):
    response = client.post("/applications", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return f"/applications/{response.json()['id']}"


def submit(client, headers, payload=PAYLOAD):
    url = create(client, headers, payload)
    response = client.post(url + "/submit", headers=headers)
    assert response.status_code == 200, response.text
    return url, response.json()


def test_full_lifecycle_and_restart(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        url = create(c, h)
        assert c.patch(url, headers=h, json={"purpose": "Новая цель"}).status_code == 200
        result = c.post(url + "/submit", headers=h).json()
        assert result["status"] == "approved" and result["scoring"]["score"] == 648
        assert result["next_action"] == "accept_or_decline"
        assert result["decision"]["policy_status"] == "demo_draft"
        assert [e["status"] for e in result["events"]] == ["draft", "submitted", "scored", "approved"]
        assert c.post(url + "/submit", headers=h).json() == result
        assert c.patch(url, headers=h, json={"amount": "2000000"}).status_code == 409
        assert c.post(url + "/sign", headers=h, json={"code": "1234"}).status_code == 409
        accepted = c.post(url + "/accept", headers=h).json()
        assert accepted["status"] == "signing" and accepted["signing_code"] == "1234"
        assert c.post(url + "/accept", headers=h).json() == accepted
        assert c.post(url + "/decline", headers=h).status_code == 409
        assert c.post(url + "/sign", headers=h, json={"code": "1111"}).status_code == 422
        issued = c.post(url + "/sign", headers=h, json={"code": "1234"}).json()
        assert issued["status"] == "issued" and issued["next_action"] == "none"
        assert c.post(url + "/sign", headers=h, json={"code": "1234"}).json() == issued
        assert c.post(url + "/submit", headers=h).json() == issued
    with TestClient(create_app(settings)) as restarted:
        saved = restarted.get(url, headers=auth(restarted)).json()
        assert saved == issued and saved["purpose"] == "Новая цель"


def test_all_real_personas_and_catalog(settings):
    expected = {"ideal": "approved", "greedy": "counter_offer", "nodocs": "info_requested", "delinquent": "rejected",
        "liquidation": "rejected", "young_ip": "manual_review", "taxdebt": "approved", "investment": "approved",
        "seasonal": "manual_review", "shell": "rejected", "borderline": "manual_review", "inconsistent": "info_requested"}
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        assert {p["id"] for p in c.get('/products').json()} == {"OBOR", "INV", "OVD", "EXP"}
        clients = c.get('/demo/clients', headers=h).json()
        assert len(clients) == 12
        for persona in clients:
            url, result = submit(c, h, {k: persona[k] for k in PAYLOAD})
            assert result["status"] == expected[persona["key"]]
            assert result["decision"]["reasons"] and result["decision"]["next_steps"]
            if persona["key"] == "investment":
                assert c.get('/companies/0299900083', headers=h).json()["inn"] == "0299900083"
            if result["status"] == "counter_offer":
                d = result["decision"]
                assert Decimal(d["approved_amount"]) < Decimal(result["amount"])
                assert d["offer_features"]["pti"] <= .4 + 1e-12
                assert Decimal(d["monthly_payment"]) == annuity(d["approved_amount"], Decimal(str(d["rate"])) / 100, d["term_months"])
                assert d["offer_scoring"]["model_version"] == result["scoring"]["model_version"]
                cancelled = c.post(url+'/decline', headers=h).json()
                assert cancelled["status"] == "cancelled"
                assert c.post(url+'/decline', headers=h).json() == cancelled
                assert c.post(url+'/accept', headers=h).status_code == 409


def test_dynamic_amount_term_and_external_feature_parity(settings):
    catalog = Catalog(f'{settings.data_dir}/products.csv')
    adapter = ScorecardAdapter(settings, catalog, CompanyData(settings))
    app = SimpleNamespace(id='test', **{**PAYLOAD, 'amount': Decimal('5000000')})
    small, result = adapter.score(app)
    app.amount = Decimal('10000000')
    large, result2 = adapter.score(app)
    app.term_months = 36
    longer, _ = adapter.score(app)
    assert small['pti'] < large['pti'] and longer['pti'] < large['pti']
    assert small['new_payment'] != large['new_payment'] != longer['new_payment']
    assert result2['score'] == 648 and result['model_version'] != 'TEST-ONLY'
    import pandas as pd
    from app.scoring import load_module
    sub = adapter.data.subset(app.inn)
    sub['applications'] = pd.DataFrame([{'application_id':'direct','inn':app.inn,'app_date':settings.demo_date,
        'product_id':'OBOR','amount':float(app.amount),'term_m':36,'new_payment':float(annuity(app.amount, catalog.rate('OBOR'),36)),
        'has_bank_statement':True,'has_financial_statements':True}])
    row = load_module('direct_features', f'{settings.ml_scoring_dir}/features.py').build_features(sub).iloc[0]
    for name in FEATURES:
        assert longer[name] == pytest.approx(float(row[name]))


def test_info_reassessment_and_audit(settings):
    with TestClient(create_app(settings)) as c:
        h = auth(c)
        personas = {p['key']:p for p in c.get('/demo/clients',headers=h).json()}
        p = personas['nodocs']
        url, first = submit(c,h,{k:p[k] for k in PAYLOAD})
        assert first['info_request']['fields']
        assert c.post(url+'/info',headers=h,json={}).status_code == 422
        assert c.post(url+'/info',headers=h,json={'has_bank_statement':False,'has_financial_statements':True}).status_code == 422
        updated = c.post(url+'/info',headers=h,json={'has_bank_statement':True,'has_financial_statements':True})
        assert updated.status_code == 200, updated.text
        assert updated.json()['status'] != 'info_requested'
        with Session(c.app.state.engine) as session:
            evaluations = session.scalars(select(Evaluation).where(Evaluation.application_id==first['id']).order_by(Evaluation.id)).all()
            assert len(evaluations) == 2
            assert evaluations[0].features['account_margin'] is None
            assert evaluations[1].features['account_margin'] is not None
            assert evaluations[1].provided_info['has_bank_statement'] is True
        p = personas['inconsistent']
        url, result = submit(c,h,{k:p[k] for k in PAYLOAD})
        assert result['info_request']['fields'][0]['key'] == 'declared_revenue'
        with Session(c.app.state.engine) as session:
            revenue = session.scalar(select(Evaluation).where(Evaluation.application_id==result['id'])).features['monthly_revenue'] * 12
        r = c.post(url+'/info',headers=h,json={'declared_revenue':str(round(revenue,2))})
        assert r.status_code == 200 and r.json()['status'] != 'info_requested'


def test_access_isolation_all_routes(settings):
    with TestClient(create_app(settings)) as c:
        first, second = auth(c), auth(c,'demo02@alfa-demo.test')
        url=create(c,first)
        for suffix, body in [('/submit',None),('/accept',None),('/decline',None),('/sign',{'code':'1234'}),('/info',{})]:
            assert c.post(url+suffix,headers=second,json=body).status_code == 404
            assert c.post(url+suffix,json=body).status_code == 401
        assert c.get(url,headers=second).status_code == 404
        assert c.patch(url,headers=second,json={'purpose':'wrong'}).status_code == 404
        assert c.get('/applications',headers=second).json() == []
        assert c.get('/demo/clients').status_code == 401
        assert c.get(url,headers={'Authorization':'Bearer bad.token'}).status_code == 401


@pytest.mark.parametrize('changes',[{'inn':'7707083894'},{'inn':'7707083893'}, {'amount':'-1'},{'amount':'NaN'},
    {'amount':'0.001'},{'amount':'299999'},{'amount':'30000001'},{'term_months':0},{'term_months':True},
    {'term_months':37},{'product_id':'unknown'},{'owner_id':'intruder'},{'purpose':'   '},{'inn':'１２３４５６７８９０'}])
def test_input_validation(settings,changes):
    with TestClient(create_app(settings)) as c:
        assert c.post('/applications',headers=auth(c),json={**PAYLOAD,**changes}).status_code == 422


def test_patch_combined_terms_and_alias(settings):
    with TestClient(create_app(settings)) as c:
        h=auth(c);url=create(c,h,{**PAYLOAD,'product_id':'working_capital'})
        assert c.get(url,headers=h).json()['product_id']=='OBOR'
        assert c.patch(url,headers=h,json={'amount':None}).status_code==422
        assert c.patch(url,headers=h,json={'product_id':'EXP'}).status_code==422
        assert c.patch(url,headers=h,json={'product_id':'EXP','amount':'1000000'}).status_code==200
        assert c.post(url+'/info',headers=h,json={}).status_code==409


def test_missing_model_and_info_failure_are_atomic(settings,tmp_path):
    broken=replace(settings,ml_scoring_dir=str(tmp_path/'absent'))
    with TestClient(create_app(broken)) as c:
        h=auth(c);url=create(c,h)
        assert c.post(url+'/submit',headers=h).status_code==503
        item=c.get(url,headers=h).json()
        assert item['status']=='draft' and item['scoring'] is None and len(item['events'])==1
    class FailAfterFirst:
        def __init__(self):
            self.real=ScorecardAdapter(settings,Catalog(f'{settings.data_dir}/products.csv'),CompanyData(settings))
            self.calls=0
        def score(self,app):
            self.calls+=1
            if self.calls>1: raise ScoringUnavailable('test failure')
            return self.real.score(app)
    with TestClient(create_app(settings,FailAfterFirst())) as c:
        h=auth(c)
        url,first=submit(c,h,{**PAYLOAD,'inn':'5099900039'})
        assert first['status']=='info_requested'
        assert c.post(url+'/info',headers=h,json={'has_bank_statement':True,'has_financial_statements':True}).status_code==503
        assert c.get(url,headers=h).json()==first
        with Session(c.app.state.engine) as session:
            assert session.get(ApplicationInfo,first['id']) is None


def test_wrong_password_openapi_health_and_cors(settings):
    with TestClient(create_app(settings)) as c:
        assert c.get('/health').json()['database']=='ok'
        assert c.post('/auth/login',json={'username':'demo01@alfa-demo.test','password':'wrong'}).status_code==401
        schema=c.get('/openapi.json').json()
        for action in ('submit','info','accept','decline','sign'):
            assert '/applications/{application_id}/'+action in schema['paths']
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
        r=c.post(f'/applications/{application_id}/submit',headers=auth(c))
        assert r.status_code==200 and r.json()['status']=='approved'
        assert r.json()['decision'] is not None


def test_changed_requests_persist_current_features(settings):
    with TestClient(create_app(settings)) as c:
        h=auth(c)
        _, small=submit(c,h,{**PAYLOAD,'amount':'5000000'})
        _, large=submit(c,h,{**PAYLOAD,'amount':'10000000','term_months':12})
        with Session(c.app.state.engine) as session:
            a=session.scalar(select(Evaluation).where(Evaluation.application_id==small['id']))
            b=session.scalar(select(Evaluation).where(Evaluation.application_id==large['id']))
            assert a.features['pti'] < b.features['pti']
            assert Decimal(a.features['new_payment']) < Decimal(b.features['new_payment'])
        again=c.post('/applications/'+large['id']+'/submit',headers=h).json()
        assert again==large
        with Session(c.app.state.engine) as session:
            assert len(session.scalars(select(Evaluation).where(Evaluation.application_id==large['id'])).all())==1


def test_capacity_decline_and_bki_review_without_persona_exceptions(settings):
    from app.decisions import DecisionEngine
    catalog=Catalog(f'{settings.data_dir}/products.csv')
    adapter=ScorecardAdapter(settings,catalog,CompanyData(settings))
    rules=DecisionEngine(settings.policy_path,catalog)
    application=SimpleNamespace(id='boundary',**{**PAYLOAD,'amount':Decimal('300000')})
    f,r=adapter.score(application)
    # A strong score cannot override exhausted repayment capacity.
    f['bki_monthly_payment']=f['monthly_revenue']
    assert rules.decide(application,f,r,adapter)['outcome']=='rejected'
    # A thin credit file requires review even with the same strong score.
    f['bki_monthly_payment']=0
    f['thin_file']=True
    assert rules.decide(application,f,r,adapter)['outcome']=='manual_review'
