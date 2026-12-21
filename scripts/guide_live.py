"""Run a synthetic goal through the pilot UI and real loopback Ollama."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import sys

base="http://127.0.0.1:3000"
api="http://127.0.0.1:8000/api/v1/pilot/guide"
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={"width":390,"height":844})
    events=[]
    page.on("request",lambda r: events.append(r.post_data_json["action"]) if r.url.endswith("/pilot/guide") else None)
    page.goto(base)
    panel=page.get_by_test_id("task-guide")
    goal=panel.locator("textarea")
    action=panel.locator('button[type="submit"],form button')
    assert action.is_disabled()
    goal.fill("Örnek ürün için yazılım test planı")
    with page.expect_response(lambda r:r.url.endswith("/pilot/guide")) as pending:
        action.click()
    first=pending.value.json()
    assert len(first["team"])==3
    panel.get_by_text("Hedefi düzenle").click()
    goal.fill("Hayali bir kahve dükkânı için üç günlük açılış pazarlama planı hazırla. Her gün için bir kısa eylem yaz.")
    with page.expect_response(lambda r:r.url.endswith("/pilot/guide") and r.request.post_data_json["action"]=="plan") as pending:
        action.click()
    plan=pending.value.json()
    assert plan["key"]!=first["key"] and plan["team"]!=first["team"]
    print('CHECK goal-specific team',plan['team'])
    panel.get_by_text("Onaya geç →").click()
    assert 'approve' not in events
    request=dict(plan,action="approve",approved=True)
    assert page.request.post(api,data=dict(first,action="approve",approved=True)).status==410
    for invalid in [dict(request,goal="changed"),dict(request,approved=False),dict(request,team=[])]:
        assert page.request.post(api,data=invalid).status==409
    print("CHECK cancelled and invalid approval denied")
    assert page.evaluate('document.documentElement.scrollWidth')<=390
    page.set_viewport_size({"width":1440,"height":960})
    with page.expect_response(lambda r:r.url.endswith("/pilot/guide") and r.request.post_data_json["action"]=="approve",timeout=205000) as finished:
        panel.get_by_test_id("ceo-dispatch-button").click()
        panel.get_by_text("Ekip çalışıyor…").wait_for()
    reply=finished.value
    print("CHECK approval HTTP",reply.status)
    assert reply.status==200
    data=reply.json()
    assert events.count("approve")==1 and data["all_real_local_model"] and not data["any_mock_used"]
    assert [s["role"] for s in data["stages"]]==["researcher","analyst","reporter"]
    assert all(s["is_real_local_model"] and s["output_text"].strip() for s in data["stages"])
    assert data["qa_verdict"]["verdict"]=="PASS"
    result=panel.get_by_test_id("ceo-directive-result")
    result.wait_for()
    assert data["final_report"].strip() in result.inner_text()
    assert page.request.post(api,data=request).status==410
    print("CHECK real Ollama",data["model_name"],data["total_tokens"],"tokens",events.count("status"),"polls")
    print("CHECK synthetic report",data["final_report"][:260])
    import re
    for n in range(1,4):
        assert re.search(rf"(?:{n}[. ):-]*gün|gün[ :]*{n})",data["final_report"],re.I), "MISSING_DAY"
    print("CHECK all three days")
    result.locator("summary").click()
    assert result.locator("details p").count()==3
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate('document.documentElement.scrollWidth')<=390
    result.get_by_text("Yeni görev").click()
    assert goal.input_value()==""
    print("CHECK history reset and duplicate denied")
    browser.close()
