// Run with Playwright installed and CHROME_BIN pointing to a Chrome executable.
const {chromium} = require('playwright');
const {spawn, spawnSync} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const net = require('node:net');
const assert = require('node:assert/strict');

const root = path.resolve(__dirname, '..');
const python = path.join(root, '.venv/bin/python');
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'm10-ui-'));
const renderLog = path.join(temporary, 'renders.jsonl');
const screenshots = process.env.M10_SCREENSHOTS;
const fixture = spawnSync(python, ['-c', `
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, 'tests')
from dicom_fixtures import write_slice
from pydicom.uid import generate_uid
root = Path(sys.argv[1]) / 'patient-a'
uid = generate_uid()
y, x = np.indices((48, 48))
for z in range(16):
    radius = 9 + 5 * np.sin(z * np.pi / 15)
    pixels = np.where((x - 24)**2 + (y - 24)**2 < radius**2, 1400, 0).astype(np.int16)
    write_slice(root, str(z), uid, position=(0, 0, z * 2), pixels=pixels)
`, temporary], {cwd:root, encoding:'utf8'});
if (fixture.status !== 0) throw Error(fixture.stderr);

const counts = () => {
  const result = {axial:0, coronal:0, sagittal:0, volume:0};
  for (const line of fs.readFileSync(renderLog, 'utf8').split('\n').filter(Boolean)) result[JSON.parse(line)]++;
  return result;
};
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function freePort() {
  const socket = net.createServer();
  await new Promise(resolve => socket.listen(0, '127.0.0.1', resolve));
  const port = socket.address().port;
  await new Promise(resolve => socket.close(resolve));
  return port;
}

(async () => {
  let server, browser, page, logs = '';
  const errors=[];
  try {
    const port = await freePort();
    server = spawn(python, ['-u', '-c', `
import json, sys
from pathlib import Path
from medical_viewer.app import MedicalViewerApp
from medical_viewer.config import AppConfig
log = open(sys.argv[3], 'w', buffering=1)
app = MedicalViewerApp(AppConfig(data_dir=Path(sys.argv[1]), port=int(sys.argv[2]), open_browser=False))
for name, viewer in {**app.mpr.viewers, 'volume': app.volume_renderer}.items():
    viewer.scene.render_window.AddObserver('StartEvent', lambda obj, event, name=name: log.write(json.dumps(name) + '\\n'))
app.start()
`, temporary, String(port), renderLog], {cwd:root, stdio:['ignore', 'pipe', 'pipe']});
    server.stdout.on('data', b => logs += b);
    server.stderr.on('data', b => logs += b);
    const url = `http://127.0.0.1:${port}`;
    let ready = false;
    for (let i=0; i<100; i++) {
      if(server.exitCode !== null) throw Error(logs);
      try {if((await fetch(url, {signal:AbortSignal.timeout(500)})).ok) {ready=true; break;}} catch {}
      await pause(100);
    }
    assert(ready, 'Server startup timed out');
    browser = await chromium.launch({headless:true, executablePath:process.env.CHROME_BIN, args:['--no-sandbox']});
    page = await browser.newPage({viewport:{width:1440,height:1000}, deviceScaleFactor:process.env.M11_UI === '1' ? 2 : 1});
    page.setDefaultTimeout(12000);
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(url);
    await page.getByRole('cell', {name:'patient-a',exact:true}).waitFor();
    assert.deepEqual(counts(), {axial:0,coronal:0,sagittal:0,volume:0}, 'Landing page rendered images');
    await page.getByRole('cell', {name:'patient-a',exact:true}).dblclick();
    await page.getByRole('tab',{name:'2D Viewer',exact:true}).waitFor();
    await page.waitForFunction(() => document.querySelectorAll('.image-viewport canvas').length === 3);
    await pause(500);
    assert.equal(counts().volume, 0, 'Hidden 3D viewport rendered in 2D overview');
    assert(await page.getByRole('region',{name:'Khung ảnh Axial'}).isVisible());
    assert(await page.getByRole('region',{name:'Khung ảnh Coronal'}).isVisible());
    assert(await page.getByRole('region',{name:'Khung ảnh Sagittal'}).isVisible());
    assert.equal(await page.evaluate(() => document.documentElement.scrollHeight > innerHeight + 1), false, 'Desktop overview scrolls');
    const shot = async name => {if(screenshots) {
      await pause(500);
      fs.mkdirSync(screenshots,{recursive:true});
      await page.screenshot({path:path.join(screenshots,name+'.png')});
    }};
    await shot('2d-overview');
    await page.getByRole('button',{name:'Phóng to Axial',exact:true}).click();
    await page.getByRole('button',{name:'Phóng lớn Axial',exact:true}).click();
    await page.waitForFunction(() => document.querySelectorAll('.image-viewport canvas').length === 1);
    await page.getByRole('button',{name:'Window/Level',exact:true}).click();
    const width = page.getByRole('slider',{name:'Window Width (WW)',exact:true});
    await width.press('ArrowRight');
    await pause(500);
    const widthValue = await width.getAttribute('aria-valuenow');
    const before2d = counts();
    await width.press('ArrowRight');
    await pause(500);
    const after2d = counts();
    assert(after2d.axial > before2d.axial);
    for (const name of ['coronal','sagittal','volume']) assert.equal(after2d[name], before2d[name], `Hidden ${name} rendered`);
    const savedWidth = await width.getAttribute('aria-valuenow');
    assert.notEqual(savedWidth, widthValue);
    await shot('2d-expanded');
    await page.getByRole('tab',{name:'3D Viewer',exact:true}).click();
    await page.getByRole('region',{name:'Khung Volume 3D',exact:true}).waitFor();
    await page.waitForFunction(() => document.querySelectorAll('.image-viewport canvas').length === 1);
    await page.getByRole('button',{name:'Hiển thị 3D',exact:true}).click();
    const opacity = page.getByRole('slider',{name:'Độ đục 3D',exact:true});
    await opacity.press('ArrowLeft');
    await pause(500);
    const savedOpacity = await opacity.getAttribute('aria-valuenow');
    const before3d = counts();
    await page.getByRole('button',{name:'Phóng to 3D',exact:true}).click();
    await pause(500);
    const after3d = counts();
    assert(after3d.volume > before3d.volume);
    for (const name of ['axial','coronal','sagittal']) assert.equal(after3d[name], before3d[name], `Hidden ${name} rendered in 3D`);
    await page.getByRole('button',{name:'Clipping',exact:true}).click();
    await page.getByRole('button',{name:'Remove Outside',exact:true}).click();
    await shot('3d-clipping');
    await page.getByRole('tab',{name:'2D Viewer',exact:true}).click();
    await width.waitFor();
    assert.equal(await width.getAttribute('aria-valuenow'), savedWidth, '2D W/L reset on tab switch');
    assert.equal(await page.getByRole('region',{name:'Khung ảnh Coronal'}).isVisible(), false, 'Expanded plane reset');
    assert(await page.locator('.plane-axial .image-readout').first().innerText() === '120%');
    await page.getByRole('button',{name:'Overview',exact:true}).click();
    await page.waitForFunction(() => document.querySelectorAll('.image-viewport canvas').length === 3);
    await page.getByRole('tab',{name:'3D Viewer',exact:true}).click();
    await page.getByRole('button',{name:'Remove Outside',exact:true}).waitFor();
    assert.equal(await page.getByRole('button',{name:'Remove Outside',exact:true}).getAttribute('aria-pressed'), 'true', '3D clipping operation reset');
    assert.equal(await page.locator('.volume-card .image-readout').innerText(), 'Zoom 120%');
    await page.getByRole('button',{name:'Hiển thị 3D',exact:true}).click();
    assert.equal(await opacity.getAttribute('aria-valuenow'), savedOpacity, '3D opacity reset');
    await page.setViewportSize({width:960,height:800});
    await page.getByRole('tab',{name:'2D Viewer',exact:true}).click();
    await page.getByRole('button',{name:'Đóng cài đặt 2D',exact:true}).click();
    await shot('2d-compact');
    if (process.env.M11_UI === '1') await require('./check_m11_lasso.cjs')({page,counts,shot});
    await page.getByRole('button',{name:'Danh sách bệnh nhân',exact:true}).click();
    await page.getByRole('heading',{name:'Danh sách bệnh nhân',exact:true}).waitFor();
    await page.waitForFunction(() => document.querySelectorAll('.image-viewport canvas').length === 0);
    assert.deepEqual(errors, [], 'Browser JavaScript errors');
    console.log('PASS M10: overview, expand/restore, 2D/3D tools, context panels, saved state, responsive layout, no hidden GPU renders.');
    console.log(JSON.stringify({before2d,after2d,before3d,after3d}));
  } catch(error) {
    console.error(error);
    console.error('Browser errors:', errors);
    if(page && !page.isClosed()) {
      console.error((await page.locator('body').innerText()).slice(0,3000));
      if(screenshots) await page.screenshot({path:path.join(screenshots,'failure.png')});
    }
    console.error(logs);
    process.exitCode=1;
  } finally {
    if(browser) await browser.close();
    if(server) {
      server.kill('SIGTERM');
      await Promise.race([new Promise(resolve => server.once('exit', resolve)), pause(2000)]);
      if(server.exitCode === null) server.kill('SIGKILL');
    }
    fs.rmSync(temporary,{recursive:true,force:true});
  }
})();
