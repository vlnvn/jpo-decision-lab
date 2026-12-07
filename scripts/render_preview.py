"""Render the exact HTML and CSS with the real local geography API payload.
Online tiles are unavailable in this renderer; previews show the labeled local vector fallback."""
from pathlib import Path
import re,json,os,shutil
from playwright.sync_api import sync_playwright
from fastapi.testclient import TestClient
from api.index import app
ROOT=Path(__file__).resolve().parents[1]
# Buang referensi eksternal, lalu sisipkan CSS dan JS repo langsung agar preview offline dapat direproduksi.
html=re.sub(r'<(?:script|style)[^>]*>.*?</(?:script|style)>','',re.sub(r'<link[^>]+rel="stylesheet"[^>]*>','',(ROOT/'web/index.html').read_text(encoding='utf-8')),flags=re.S)
css = "\n".join((ROOT/p).read_text(encoding='utf-8') for p in ('web/styles/base.css','web/map/map.css'))
js = "\n".join((ROOT/'web'/p).read_text(encoding='utf-8') for p in re.findall(r'<script src="/assets/([^"]+)"', (ROOT/'web/index.html').read_text(encoding='utf-8')))
folder=ROOT/'preview';folder.mkdir(exist_ok=True)
with TestClient(app) as c:
    data=c.get('/api/workspace').json();geo=c.get('/api/geography/jatinangor').json()
with sync_playwright() as p:
    executable=os.environ.get('CHROMIUM_PATH') or shutil.which('chromium')
    browser=p.chromium.launch(headless=True,args=['--no-sandbox'],**({'executable_path':executable} if executable else {}))
    for width,height in [(1920,1080),(390,844)]:
        page=browser.new_page(viewport={'width':width,'height':height},device_scale_factor=1)
        page.set_content(html)
        page.add_style_tag(content=css)
        # Stub fetch dengan payload TestClient; hanya menguji render offline, bukan konektivitas tile atau browser production.
        page.evaluate('([data,geo]) => {window.fetch = async url=>({ok:true,status:200,json:async()=>String(url).includes("geography/jatinangor")?geo:data})}',[data,geo])
        page.add_script_tag(content=js)
        page.locator('.district-illustration').wait_for()
        page.screenshot(path=str(folder/f'geo_{width}.png'),full_page=True)
        print(width,'refs',page.locator('.reference-fallback').count(),'boundary',page.locator('.district-illustration').count(),'scroll',page.evaluate('document.documentElement.scrollWidth'), 'viewport',width)
        page.close()
    browser.close()