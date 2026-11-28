"""Exercise the complete local dashboard against a disposable demo database."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import httpx
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
PORT=8019
URL=f'http://127.0.0.1:{PORT}'


def main():
    (ROOT / 'data').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / 'data') as directory:
        env=dict(os.environ,IA_DATABASE_PATH=directory+'/db.sqlite',IA_ARTIFACT_PATH=directory+'/models',
                 ENVIRONMENT='development',API_ACCESS_TOKEN='',IA_TENANT_KEYS_JSON='',GROQ_API_KEY='',
                 IA_DEMO_MODE='1', IA_AUTO_TRAIN='0', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1',
                 TEMP=directory, TMP=directory)
        import sys
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--app-dir','backend','--host','127.0.0.1','--port',str(PORT)],cwd=ROOT,env=env)
        try:
            for _ in range(180):
                try:
                    if httpx.get(URL+'/api/health',timeout=1).status_code==200:break
                except httpx.RequestError:time.sleep(.2)
            else:raise RuntimeError('Server did not become healthy')
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch(headless=True, executable_path=os.getenv('IA_BROWSER_EXECUTABLE'))
                page=browser.new_page(viewport={'width':1440,'height':1000})
                errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                network=[]
                page.on('requestfailed', lambda request: network.append(request.url))
                page.on('response', lambda response: network.append(f'{response.status} {response.url}') if response.status >= 400 else None)
                page.on('dialog',lambda dialog:dialog.accept())
                page.goto(URL+'/',wait_until='networkidle')
                page.get_by_role('heading', name='AI Operations Brief').wait_for()
                assert '360 executions across 12 agents' in page.locator('#briefSummary').inner_text()
                assert page.locator('aside nav button').count() == 6
                page.get_by_role('button', name='Investigate incident', exact=True).click()
                page.get_by_role('heading', name='Incident investigation').wait_for()
                page.get_by_role('button', name='Investigate with configured provider').click()
                page.get_by_text('Similar incidents and verified fixes', exact=True).wait_for()
                groups = {
                    'incidents': ['graph', 'reliability', 'cost', 'incidents'],
                    'learning': ['jobs', 'behavior', 'learning'],
                    'twin': ['proposals', 'regressions', 'releases', 'safety'],
                    'provider': ['ingest', 'settings', 'provider'],
                }
                for section, tabs in groups.items():
                    page.locator(f'aside button[data-page={section}]').click()
                    for name in tabs:
                        page.locator(f'#sectionTabs button[data-go={name}]').click()
                        page.wait_for_selector('#content h2')
                        assert not page.get_by_role('heading', name='Workspace data unavailable').count(), name
                        assert not page.locator('#notice').inner_text(), name
                page.locator('aside button[data-page=twin]').click()
                page.locator('#sectionTabs button[data-go=safety]').click()
                page.locator('#runSafety').click()
                page.get_by_text('PASS', exact=True).first.wait_for()
                page.locator('aside button[data-page=copilot]').click()
                page.locator('#question').fill('What happens if we cap retries at two?')
                page.locator('#ask').click()
                page.get_by_text('Offline replay of', exact=False).wait_for()
                page.set_viewport_size({'width': 390, 'height': 844})
                page.locator('#mobileMenu').click()
                page.locator('aside button[data-page=overview]').click()
                page.get_by_role('heading', name='AI Operations Brief').wait_for()
                assert page.evaluate('document.documentElement.scrollWidth === innerWidth')
                assert not errors,errors
                assert not network,network
                page.route('**/api/analytics?*', lambda route: route.abort())
                page.locator('#refresh').click()
                page.get_by_role('heading', name='Workspace data unavailable').wait_for()
                assert page.locator('#connection').get_attribute('data-state') == 'offline'
                page.unroute('**/api/analytics?*')
                page.locator('#retry').click()
                page.get_by_role('heading', name='AI Operations Brief').wait_for()
                assert page.locator('#connection').get_attribute('data-state') == 'online'
                browser.close()
                print('Browser smoke passed on desktop and mobile.')
        finally:
            server.terminate();server.wait(timeout=15)

if __name__=='__main__':main()
