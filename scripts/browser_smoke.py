"""Optional rendered browser smoke test against a running local server.

Install playwright and a Chromium browser first. This does not invoke hosted inference.
"""
import os,shutil
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    binary=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or shutil.which('chromium') or None
    browser=p.chromium.launch(executable_path=binary,headless=True,args=['--no-sandbox'] if binary else [])
    page=browser.new_page(viewport={'width':1366,'height':768})
    errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:8000/',wait_until='domcontentloaded')
    page.get_by_text('AC-001',exact=True).first.wait_for(timeout=30000)
    assert page.locator('tbody tr').count()==50
    page.get_by_text('AC-001',exact=True).first.click()
    page.get_by_text('ENG-001',exact=True).first.wait_for(timeout=15000)
    page.get_by_text('ENG-001',exact=True).first.click()
    page.get_by_text('matching events').first.wait_for(timeout=20000)
    page.locator('tbody tr').first.click()
    page.get_by_text('EXECUTABLE RULE EXPRESSION').wait_for(timeout=15000)
    page.get_by_text('Back to events').click()
    page.get_by_role('button',name='Telemetry',exact=True).click()
    page.locator('canvas').first.wait_for(timeout=15000)
    page.locator('select').last.select_option('trend')
    page.get_by_text('completed flights',exact=False).first.wait_for(timeout=15000)
    page.get_by_role('button',name='Maintenance',exact=True).click()
    page.get_by_text('Record type:').first.wait_for(timeout=15000)
    page.get_by_role('button',name='Documentation',exact=True).click()
    page.get_by_text('FIM-77-024').first.wait_for(timeout=15000)
    page.get_by_text('FIM-77-024').first.click()
    assert page.locator('.markdown').count()==1
    assert not errors,errors
    print('Browser smoke passed: fleet, aircraft, engine, event, charts, maintenance and manuals; no page errors.')
    browser.close()
