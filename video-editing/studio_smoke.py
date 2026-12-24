from ridecut.studio import server
import os
from playwright.sync_api import sync_playwright
import subprocess,threading,tempfile
from pathlib import Path
with server(0) as http, sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
    threading.Thread(target=http.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(executable_path=os.getenv('CHROME_PATH'))
    p=browser.new_page(viewport={'width':1440,'height':870})
    p.set_default_timeout(45000)
    def poll(expression):
        for i in range(150):
            if p.evaluate(expression):
                return
            p.wait_for_timeout(100)
        raise AssertionError(expression)
    p.on('pageerror',lambda e:print('ERROR',e))
    p.on('console',lambda m:print(m.text))
    p.goto('http://'+http.host+http.prefix)
    if os.getenv('SCREENSHOT'): p.screenshot(path=os.environ['SCREENSHOT'])
    root=Path(tmp) / 'raw';root.mkdir()
    src=root/'测试 01.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=4','-c:v','libx264',src],check=True)
    click=lambda i:p.locator('#'+i).click()
    fill=lambda i,s:p.fill('#'+i,str(s))
    def done():
        p.wait_for_selector('#busy',state='hidden')
        print(p.locator('#status').inner_text())
    p.click('#empty button')
    fill('source',src);fill('work',root.parent/'work');fill('step',1)
    click('scan');p.wait_for_selector('.plus');done()
    for i in [0,2,3]:p.locator('.plus').nth(i).click()
    click('left');click('undo');click('redo')
    fill('start',.1);fill('end',.9);click('apply');done()
    assert '2.80' in p.inner_text('#summary')
    click('check');done();click('play');done()
    poll('document.getElementById("video").readyState>=2')
    click('export');fill('output',root/'成片.mp4');click('render');done()
    assert (root/'成片.mp4').stat().st_size>0
    click('export');click('render');done()
    assert '已存在' in p.inner_text('#status')
    p.keyboard.press('Escape')
    p.click('[data-dialog="assistant"]');click('brief');done()
    assert '候选长度' in p.input_value('#prompt')
    p.keyboard.press('Escape')
    p.click('[data-dialog="planBox"]')
    original=p.input_value('#json')
    fill('json','{"clips":[{"id":88,"duration":1}]}')
    click('load');done()
    assert '88' in p.inner_text('#status')
    fill('json',original);click('load');done()
    p.click('.add');click('reference');done()
    assert p.locator('.plus').count()==0
    p.reload();p.click('.add');click('open');done()
    assert p.locator('#track button').count()==3
    p.set_viewport_size({'width':390,'height':844})
    assert p.evaluate('document.documentElement.scrollWidth <= 390')
    p.set_viewport_size({"width":1366,"height":820})
    p.click(".add");fill("source",root);fill("work",root.parent/"auto-work")
    click("selects");done()
    p.wait_for_selector("#reel",timeout=30000)
    assert p.locator("#track button").count()>0
    poll("document.querySelector('.thumb img').naturalWidth>0")
    p.select_option("#fps","60");click("export");fill("output",root/"60.mp4");click("render");done()
    assert subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=r_frame_rate","-of","csv=p=0",root/"60.mp4"]).strip()==b"60/1"
    browser.close();http.shutdown()
