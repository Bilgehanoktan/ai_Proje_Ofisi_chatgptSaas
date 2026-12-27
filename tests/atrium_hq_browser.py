"""Isolated HQ regression. Requires a local production build and Playwright with Chrome.
Uses a loopback server, blocks remote requests and substitutes test-only company fixtures.
"""
import os,sys,pathlib,urllib.parse,traceback
from playwright.sync_api import sync_playwright
import socket,subprocess,time,shutil,json,re
os.chdir(pathlib.Path(__file__).resolve().parents[1]/'product'/'ai-company-os-frontend')
def log(label,data):
    print(json.dumps([label,data],ensure_ascii=True),flush=True)
with socket.socket() as s:
 s.bind(('127.0.0.1',0));port=s.getsockname()[1]
env={k:os.environ[k] for k in ('SystemRoot','PATH','TEMP','TMP','WINDIR','ComSpec','USERPROFILE') if k in os.environ}
env.update(NEXT_TELEMETRY_DISABLED='1',NODE_ENV='production')
server=subprocess.Popen([shutil.which('node'),'node_modules/next/dist/bin/next','start','-H','127.0.0.1','-p',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
try:
 for i in range(60):
    if server.poll() is not None:raise Exception('no server')
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=.2):break
    except:time.sleep(.12)
 with sync_playwright() as p:
    b=p.chromium.launch(channel='chrome',headless=True,args=['--disable-background-networking'],timeout=16000)
    ctx=b.new_context(service_workers='block',viewport={'width':1440,'height':900})
    blocked=[]
    def allow(r):
        u=urllib.parse.urlsplit(r.request.url)
        if u.netloc=='127.0.0.1:'+str(port) and r.request.method=='GET' and (u.path in ['/office','/office/atrium','/atelier-preview.json'] or u.path.startswith('/_next/static/')):return r.continue_()
        if u.path.startswith('/api/'):blocked.append(r.request.method+' '+u.path)
        return r.abort()
    ctx.route('**/*',allow)
    page=ctx.new_page()
    errs=[]
    page.on('pageerror',lambda e:errs.append(re.sub(r'https?://[^ ]+','[url]',str(e))[:115]))
    page.set_default_timeout(10000)
    def enter(path='/office?preview=atrium3d'):
        res=page.goto('http://127.0.0.1:'+str(port)+path,wait_until='domcontentloaded')
        page.wait_for_timeout(1800)
        return res.status

    def check(label,ok):
        log(label, bool(ok))
        assert ok,label
    def setup(path):
        check('page',enter(path)==200)
        h=page.frames[-1]
        h.locator('#canvas-container canvas').first.wait_for(timeout=12000)
        return h
    h=setup('/office')
    def by(s):return h.locator('#'+s)
    def click(s):by(s).click(timeout=4000)
    def txt(s):return by(s).text_content().strip()
    def zone():return by('inspector-panel').get_attribute('data-zone')
    def search(q):
        by("search-input").fill(q)
        by("search-input").press("Enter")
    def totals():
        return sum(int(txt('st-'+i)) for i in ['running','handoff','meeting','approval','error','blocked'])
    check('start',zone()=='ceo' and totals()==50 and by('lyr-flows').is_checked() and txt('st-meeting')=='8' and txt('approval-count-label')=='Onay (3)')
    log('labels',txt('hud-labels'))

    h.locator('.float-label:visible').first.click()
    check('label',by('inspector-panel').is_visible())
    click('btn-zoom-company')
    check('all rooms',by('map-go').locator('option').count()==24)
    click('btn-pause')
    click('btn-scale')
    check('267',totals()==267)
    search('hq-sim-ag-150')
    check('agent id',by('agent-card').get_attribute('data-agent-id')=='hq-sim-ag-150')
    click('btn-follow-agent')
    click('btn-scale')
    check('8',totals()==8 and not by('follow-banner').is_visible() and not by('agent-card').is_visible())
    click('btn-scale')
    click('btn-mode-cyber')
    click('btn-mode-top')
    click('btn-zoom-company')
    page.wait_for_timeout(900)
    h.locator('[data-wing="east"]').click()
    check('east',txt('approval-count-label')=='Onay (2)' and totals()<50 and by('map-go').locator('option').count()==10)
    by('search-input').fill('testing')
    check('filtered',by('search-results').locator('button').count()==0)
    by('search-input').press('Escape')
    click('btn-approvals')
    check('queue',zone()=='ceo' and txt('ap-id')=='REQ-421')
    click('btn-ap-reject')
    check('reject','DENIED' in txt('ac-terminal') and txt('st-blocked')=='1' and txt('approval-count-label')=='Onay (1)')
    click('btn-approvals')
    click('btn-ap-approve')
    check('approve',zone()=='mtg_se' and 'ALLOWED' in txt('ac-terminal') and txt('approval-count-label')=='Onay (0)')
    h.locator('[data-wing="all"]').click()
    search('ERR_TIMEOUT')
    click('btn-retry-agent')
    check('retry',txt('st-error')=='1' and not by('btn-retry-agent').is_visible())
    click('lyr-agents')
    check('hidden',totals()==0 and not by('agent-card').is_visible())
    click('lyr-agents')
    click('btn-heatmap')
    by('map-go').select_option('engineering')
    check('map',zone()=='engineering' and txt('insp-backlog')=='14' and by('lyr-heatmap').is_checked())
    click('btn-toggle-log')
    check('log',by('event-log-drawer').locator('div').count()>=5)
    click('btn-toggle-log')
    click('btn-mode-atelier')
    click('btn-zoom-company')
    page.set_viewport_size(dict(width=390,height=844))
    page.wait_for_timeout(900)

    click('tools-open')
    click('lyr-heatmap')
    h.locator('[data-wing="north"]').click()
    search('Testing')
    check('mobile',zone()=='testing' and by('inspector-panel').is_visible())

    click('close-detail')
    h.evaluate("window.dispatchEvent(new Event('online'));document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_timeout(500)
    check('offline sample',not blocked and not errs)
    h=setup('/office?view=company')
    check('company missing', 'Veri' in txt('source') and txt('insp-runs')=='—' and totals()==0 and not by('approval-card').is_visible())
    check('no page errors', not errs)
    log('company routes',blocked[:6])

    page.set_viewport_size(dict(width=1366,height=768))
    def fixture(r):
        u=urllib.parse.urlsplit(r.request.url)
        assert r.request.method=='GET'
        assert u.netloc=='127.0.0.1:'+str(port)
        if u.path=='/api/office/world/overview':
            return r.fulfill(json=dict(active_revision='r1',world_id='hq',floors=[dict(floor_id='floor-0')],zone_metrics=[dict(zone_id='testing',slo_percent=96.5,backlog=9,active_runs=0,pending_approvals=2)]))
        if u.path=='/api/office/floors/floor-0/snapshot':
            return r.fulfill(json=dict(layout_revision='r1',world_id='hq',floor=dict(floor_id='floor-0'),freshness='FRESH',rooms=[dict(room_id='qa',department_slug='testing')],agents=[dict(agent_instance_id='qa-test',role='QA',room_id='qa',display_name='<b>QA</b>',operational_state='RUNNING')]))
        return r.abort()
    page.route('**/api/office/**',fixture)
    h=setup('/office?view=company')
    log('source',txt('source'))
    check('company fixture',totals()==1 and txt('insp-runs')=='—' and 'REQ' not in by('inspector-panel').inner_text())
    search('qa-test')
    check('safe inspector',zone()=='testing' and txt('insp-slo')=='96.5%' and txt('insp-runs')=='0' and txt('ac-name')=='<b>QA</b>' and by('ac-name').locator('b').count()==0)
    page.unroute('**/api/office/**',fixture)
    blocked.clear()

    enter('/office?preview=atelier')
    page.wait_for_timeout(1200)
    log("atelier", [errs,blocked[:4]])
    blocked.clear()
    errs.clear()
    enter('/office/atrium')
    page.wait_for_timeout(900)
    check('no false live when blocked',not errs and 'CANLI' not in page.locator('body').inner_text())
    blocked.clear()
    errs.clear()
    page.add_init_script("""const orig=HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext=function(k,...args){return k.startsWith('webgl') ? null:orig.call(this,k,...args)};""")
    enter("/office?preview=atrium3d")
    h=page.frames[-1]
    log('fallback',[h.locator('#source').text_content(),errs,blocked])
    h.locator('#map-go').select_option('testing')
    log('2dselection',h.locator('#insp-title').text_content())

    check('2d selection',h.locator('#inspector-panel').get_attribute('data-zone')=='testing' and not errs and not blocked)
    b.close()
finally:
 server.terminate()
 server.wait(timeout=6)
