from fastapi.testclient import TestClient
from app.api import app


def test_english_claim_has_english_report_without_modifying_source_json():
    body = TestClient(app).get('/api/claims/CLM-SYN-001').json()
    display = body['report_display']
    assert display['language'] == 'en'
    assert 'The collision claim is covered' in display['decision']['explanation']
    assert '1550 EUR' in display['decision']['explanation']
    assert 'not proof of fraud' in display['decision']['fraud_signals'][-1]
    assert display['decision']['decision'] == body['decision']['decision']
    assert set(display['evidence_text']) == {item['evidence_id'] for item in body['evidence_store']['evidences']}
    for item in body['evidence_store']['evidences']:
        if item['source_type'] == 'contract':
            assert display['evidence_text'][item['evidence_id']]['claim'] == item['claim']
    assert not any('La date du sinistre' in item['claim'] for item in display['evidence_text'].values())


def test_photo_report_omits_coordinate_list_but_keeps_overlay():
    js = TestClient(app).get('/static/app.js').text
    assert 'class="damage-photo-coordinates"' not in js
    assert 'measured from the top-left' not in js
    assert 'vector-effect="non-scaling-stroke"' in js
