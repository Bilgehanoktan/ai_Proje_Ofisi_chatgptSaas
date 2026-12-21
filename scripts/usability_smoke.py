"""Read-only Chromium smoke check for the loopback pilot."""
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
 b=p.chromium.launch()
 for w in (1440,390):
  t=b.new_page(viewport={'width':w,'height':900},reduced_motion="reduce")
  t.set_default_timeout(7000)
  def report(page):
   t.wait_for_timeout(350)
   assert t.evaluate("document.documentElement.scrollWidth") <= w
   print('CHECK',page,w,t.evaluate('document.documentElement.scrollWidth'),t.evaluate("""Array.from(document.querySelectorAll('main h2')).filter(e=>e.checkVisibility()).length"""))
  t.goto('http://127.0.0.1:3000/')
  t.get_by_test_id('ceo-directive-input').wait_for()
  t.locator('.simple-nav').wait_for()
  report('main')
  assert t.locator('.simple-nav > *').count()==5
  t.locator('.simple-nav button').nth(1).click()
  t.get_by_test_id('catalog-18-departments').wait_for()
  report('team')
  buttons=t.locator('.simple-nav button')
  buttons.nth(2).click()
  t.locator('.simple-tabs button').nth(1).click()
  report('finance')
  buttons.nth(3).click()
  report('system')
  assert t.locator('main details.legacy-drawer').count()==7
  assert t.locator('main details.legacy-drawer[open]').count()==0
  t.locator('main details.legacy-drawer summary').first.click()
  assert t.locator('main details.legacy-drawer').first.get_attribute('open') is not None
  buttons.first.click()
  assert t.get_by_test_id('ceo-directive-input').input_value()==''
  t.locator('.simple-nav a').click()
  by=t.get_by_test_id
  by('office-3d-canvas').wait_for()
  report('office')
  assert t.locator('body').evaluate("e=>!e.innerText.includes('JOIN_HOLD')")
  assert t.get_by_test_id('multi-agent-runner-box').count()==0
  by('multi-floor-search-input').fill('kat 2')
  by('multi-floor-search-results').locator('button').first.click()
  assert by('floor-tab-floor-2').get_attribute('aria-pressed')=='true'
  by('toggle-2d-office-btn').click()
  by('multi-floor-svg-map').wait_for()
  print('CHECK search plan OK')
  t.close()
 b.close()
