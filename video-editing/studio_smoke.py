"""FrameFlow 工作台真实浏览器回归（需安装 playwright 并设置 CHROME_PATH）。"""
import os
import shutil
import subprocess
import threading
from unittest.mock import patch
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from ridecut.common import close_logging
from ridecut.studio import server


def main():
    parent = Path(__file__).resolve().parent.parent / 'FrameFlowFiles'
    parent.mkdir(exist_ok=True)
    base_dir = Path(tempfile.mkdtemp(prefix='smoke-browser-', dir=parent))
    try:
        with server(0) as http, sync_playwright() as pw:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                browser = pw.chromium.launch(executable_path=os.getenv('CHROME_PATH'))
                try:
                    run_smoke(browser.new_page(viewport={'width': 1440, 'height': 870}), http, base_dir)
                finally:
                    browser.close()
            finally:
                http.shutdown()
                close_logging()
    finally:
        close_logging()
        shutil.rmtree(base_dir, ignore_errors=True)


def run_smoke(p, http, base):
    p.set_default_timeout(20000)
    js_errors = []

    def poll(expression):
        for _ in range(150):
            if p.evaluate(expression):
                return
            p.wait_for_timeout(100)
        raise AssertionError(expression)

    def on_console(m):
        if m.type == 'error' and 'favicon' not in m.text:
            js_errors.append(f'{m.text} @ {m.location}')

    p.on('pageerror', lambda e: js_errors.append(str(e)))
    p.on('console', on_console)
    p.goto('http://' + http.host + http.prefix)
    p.wait_for_selector('#busy', state='hidden')
    if os.getenv('SCREENSHOT'):
        p.screenshot(path=os.environ['SCREENSHOT'])

    root = base / 'raw'
    root.mkdir()
    src = root / '测试 01.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    'testsrc2=s=320x180:r=30:d=4', '-c:v', 'libx264', str(src)], check=True)
    click = lambda i: p.locator('#' + i).click()
    fill = lambda i, s: p.fill('#' + i, str(s))

    def done():
        try:
            p.wait_for_selector('#busy', state='visible', timeout=400)
        except Exception:
            pass
        p.wait_for_selector('#busy', state='hidden', timeout=120000)
        p.wait_for_timeout(120)
        print(p.locator('#status').inner_text(), flush=True)

    # 新建单片项目不要求配置或逐片确认。仅替代系统文件选择框，走真实导出。
    direct = base / '一键成片.mp4'
    with patch('ridecut.studio.WORK_ROOT', base / '新建项目'), patch(
            'ridecut.studio.choose', return_value=str(direct)):
        p.click('#empty button')
        fill('source', src)
        assert p.input_value('#work') == ''
        assert not p.locator('#step').is_visible()
        click('oneClickModal')
        p.wait_for_selector('#draftVideo', timeout=120000)
        poll("document.querySelector('#draftVideo').readyState>=2")
        assert not p.locator('#adjustPanel').is_visible()
        assert not p.locator('#exportSettings').evaluate('el=>el.open')
        assert p.input_value('#draftFps') == '60'
        click('draftExport')
        done()
        assert direct.stat().st_size > 0
        p.keyboard.press('Escape')
        click('resumeDraft')
        p.wait_for_selector('#draftVideo')
        p.keyboard.press('Escape')
        p.evaluate('localStorage.clear()')
        p.reload()
        p.wait_for_selector('#busy', state='hidden')
    p.click('#empty button')
    fill('source', src)
    fill('work', root.parent / 'work')
    assert not p.locator('#step').is_visible()
    p.click('#advancedImport summary')
    fill('step', 1)
    click('peek')
    poll("document.querySelector('#originalTrack img')?.naturalWidth>0")
    assert p.locator('#originalTrack button').count() == 2
    assert not (root.parent / 'work' / 'catalog.sqlite').exists()
    p.locator('#originalTrack button').last.click()
    poll("document.querySelector('#draftVideo').currentTime >= 3")
    click('backDraft')
    p.wait_for_selector('#draftBox', state='hidden')
    click('scan')
    p.wait_for_selector('.plus')
    done()
    for _ in [0, 2, 3]:
        p.locator('.plus').nth(0).click()
    click('left')
    click('undo')
    click('redo')
    fill('start', .1)
    fill('end', .9)
    click('apply')
    done()
    assert '2.80' in p.inner_text('#summary')
    click('check')
    done()
    click('play')
    done()
    poll('document.getElementById("video").readyState>=2')
    click('export')
    fill('output', root / '成片.mp4')
    click('render')
    done()
    assert (root / '成片.mp4').stat().st_size > 0
    click('export')
    click('render')
    done()
    assert '已存在' in p.inner_text('#status')
    p.keyboard.press('Escape')
    p.click('[data-dialog="assistant"]')
    click('brief')
    done()
    assert '候选长度' in p.input_value('#prompt')
    p.keyboard.press('Escape')
    p.click('[data-dialog="planBox"]')
    original = p.input_value('#json')
    fill('json', '{"clips":[{"id":88,"duration":1}]}')
    click('load')
    done()
    assert '88' in p.inner_text('#status')
    fill('json', original)
    click('load')
    done()
    p.click('.add')
    click('reference')
    done()
    assert p.locator('.plus').count() == 0
    p.reload()
    p.click('#empty button')
    p.click('#advancedImport summary')
    click('open')
    done()
    assert p.locator('#track button').count() == 3
    p.set_viewport_size({'width': 390, 'height': 844})
    assert p.evaluate('document.documentElement.scrollWidth <= 390')
    p.set_viewport_size({'width': 1366, 'height': 820})

    # 自动拉片 + 60fps 导出
    p.click('.add')
    fill('source', root)
    fill('work', root.parent / 'auto-work')
    click('selects')
    p.wait_for_selector('#reel', timeout=30000)
    done()
    assert p.locator('#track button').count() > 0
    poll("document.querySelector('.thumb img')?.naturalWidth>0")
    p.select_option('#fps', '60')
    click('export')
    fill('output', root / '60.mp4')
    click('render')
    done()
    assert subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
        'stream=r_frame_rate', '-of', 'csv=p=0', str(root / '60.mp4')]).strip() == b'60/1'

    # 环境自检 + 一键粗剪 + 草稿版本化编辑 + 补找 + 刷新恢复 + 1080P60 正式导出
    click('envCheck')
    poll('document.querySelector("#envInfo").textContent.includes("ffmpeg version")')
    p.keyboard.press('Escape')
    p.click('.add')
    fill('source', root)
    fill('work', root.parent / 'smoke-work')
    fill('targetSeconds', 12)
    click('oneClickModal')
    p.wait_for_selector('#draftVideo', timeout=120000)
    done()
    poll("document.querySelector('#draftVideo').readyState>=2")
    assert not p.locator('#draftTrack').is_visible()
    assert not p.locator('#draftCodec').is_visible()
    p.locator('#draftVideo').evaluate('v=>{v.pause();v.currentTime=0.4}')
    click('original')
    p.wait_for_selector('#originalTrack button')
    click('backDraft')
    poll("Math.abs(document.querySelector('#draftVideo').currentTime-0.4)<0.08")
    click('adjustHere')
    assert '草稿修订' in p.inner_text('#draftInfo')
    p.locator('#draftTrack button').first.click()
    poll("document.querySelector('#draftTrack img')?.naturalWidth>0")
    click('original')
    poll("document.querySelector('#originalTrack img')?.naturalWidth>0")
    rev = p.inner_text('#draftInfo')
    p.locator('#originalTrack button').last.click()
    poll("document.querySelector('#draftVideo').readyState>=2")
    assert p.inner_text('#draftInfo') == rev
    if os.getenv('SCREENSHOT_STRIP'):
        p.screenshot(path=os.environ['SCREENSHOT_STRIP'])
    click('useOriginal')
    done()
    assert p.inner_text('#draftInfo') != rev
    click('draftUndo')
    done()
    click('adjustHere')
    p.locator('#draftTrack button').first.click()
    click('dLock')
    done()
    click('draftUndo')
    done()
    click('draftRedo')
    done()
    click('adjustHere')
    p.locator('#draftTrack button').first.click()
    click('original')
    p.locator('#originalTrack button').first.click()
    assert p.locator('#useOriginal').is_disabled()
    click('backDraft')
    # 左侧候选已同步且带草稿替换/插入按钮
    p.keyboard.press('Escape')
    assert p.locator('#cards .card').count() > 0
    p.click('#openDraft')
    p.wait_for_selector('#draftVideo')
    click('adjustHere')
    p.locator('#draftTrack button').first.click()
    click('draftFind')
    done()
    assert '附近补找' in p.inner_text('#findList')
    # 草稿序列拖拽排序走同一 move 接口
    rev_before = p.inner_text('#draftInfo')
    moved = p.locator('#draftTrack button').nth(1).inner_text().split()[0]
    p.locator('#draftTrack button').nth(1).drag_to(p.locator('#draftTrack button').nth(0))
    done()
    assert p.inner_text('#draftInfo') != rev_before
    assert p.locator('#draftTrack .selected').inner_text().split()[0] == moved
    assert p.locator('#draftVideo').is_visible()
    p.locator('#draftTrack button').first.click()
    rev_before = p.inner_text('#draftInfo')
    p.locator('#findList .bar button.lime').first.click()
    done()
    assert p.inner_text('#draftInfo') != rev_before

    # 项目管理：最近项目与素材根目录列表
    p.keyboard.press('Escape')
    click('openProjectBox')
    fill('projWork', root.parent / 'smoke-work')
    click('projOpen')
    done()
    poll('document.querySelectorAll("#rootList button").length >= 1')
    assert 'smoke-work' in p.inner_text('#recentWorks')
    p.keyboard.press('Escape')
    p.click('#openDraft')
    p.wait_for_selector('#draftVideo')

    info_before = p.inner_text('#draftInfo')
    p.reload()
    p.click('#openDraft')
    poll('document.querySelector("#draftInfo").textContent.includes("草稿修订")')
    assert p.inner_text('#draftInfo') == info_before
    p.wait_for_selector('#draftVideo')
    poll("document.querySelector('#draftVideo').readyState>=2")
    if os.getenv('SCREENSHOT_DRAFT'):
        p.screenshot(path=os.environ['SCREENSHOT_DRAFT'])
    p.wait_for_selector('#draftVideo')
    poll("document.querySelector('#draftVideo').readyState>=2")
    p.click('#exportSettings summary')
    p.select_option('#draftSize', '1920×1080')
    p.select_option('#draftFps', '60')
    fill('draftOutput', root / '草稿成片60.mp4')
    click('draftExport')
    done()
    assert (root / '草稿成片60.mp4').stat().st_size > 0
    assert subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
        'stream=r_frame_rate', '-of', 'csv=p=0', str(root / '草稿成片60.mp4')]).strip() == b'60/1'
    assert not js_errors, f'浏览器脚本错误: {js_errors}'
    print('SMOKE_OK: 浏览器全流程、1080P60 导出与控制台检查通过', flush=True)


if __name__ == '__main__':
    main()
