"""Optional local DOM check: requires Python playwright and Chromium. No real VMs."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import os
root=Path(__file__).resolve().parent
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000}); errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content((root/'index.html').read_text())
    assert page.locator('#metricFork').inner_text()=='8'
    assert page.locator('#canvas .node').count()==10
    assert page.locator('#connect').is_disabled()
    page.locator('#canvas .node').nth(1).click(); assert 'NOT SELECTED' in page.locator('#inspect').inner_text() or 'REJECTED' in page.locator('#inspect').inner_text()
    page.locator('#restart').click(); assert page.locator('#metricFork').inner_text()=='0'
    page.locator('#play').click(); page.wait_for_timeout(1150); page.locator('#play').click(); assert page.locator('#metricGen').inner_text()=='1 / 5'
    page.locator('[data-view=bench]').click(); assert page.locator('#benchRows tr').count()==9; assert page.locator('#scaleRows tr').count()==5
    page.locator('[data-view=lab]').click();page.locator('#dataset').select_option(value='2');page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    browser.close()
print('PASS: embedded replay, node inspector, playback, benchmarks, offline guard, responsive layout. DOM injection only; live browser navigation not tested.')
