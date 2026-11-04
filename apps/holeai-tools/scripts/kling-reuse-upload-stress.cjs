const fs = require('fs');
const path = require('path');

const port = Number(process.env.KLING_CDP_PORT || 60000);
const avatarPath = process.env.KLING_STRESS_AVATAR || String.raw`C:\Users\Administrator\AppData\Roaming\hole-ai-desktop\automation\workspace\session-2026-06-16T14-27-18-618Z-job-001\premade-avatar.png`;
const videoRoots = (process.env.KLING_STRESS_VIDEO_ROOTS || [
  String.raw`C:\Users\Administrator\Desktop\Incoming\_HoleAI\Processing`,
  String.raw`C:\Users\Administrator\Desktop\New folder`,
  String.raw`C:\Users\Administrator\Downloads`
].join(path.delimiter)).split(path.delimiter).filter(Boolean);

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

class Cdp {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.ws.onmessage = event => {
      const message = JSON.parse(event.data);
      if (message.id && this.pending.has(message.id)) {
        const pending = this.pending.get(message.id);
        this.pending.delete(message.id);
        if (message.error) pending.reject(new Error(message.error.message));
        else pending.resolve(message.result);
      }
    };
  }

  async open() {
    if (this.ws.readyState === 1) return;
    await new Promise((resolve, reject) => {
      this.ws.onopen = resolve;
      this.ws.onerror = reject;
    });
  }

  send(method, params = {}) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }

  close() {
    try { this.ws.close(); } catch {}
  }
}

async function getJson(pathname) {
  const response = await fetch(`http://127.0.0.1:${port}${pathname}`);
  if (!response.ok) throw new Error(`CDP request failed ${response.status}: ${pathname}`);
  return response.json();
}

async function evalJs(page, expression, awaitPromise = false) {
  const result = await page.send('Runtime.evaluate', {
    expression,
    awaitPromise,
    returnByValue: true,
    userGesture: true
  });
  if (result.exceptionDetails) {
    throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text || 'Runtime.evaluate failed');
  }
  return result.result.value;
}

async function evalJson(page, expression) {
  const raw = await evalJs(page, `JSON.stringify(${expression})`, true);
  return JSON.parse(raw || 'null');
}

async function waitFor(page, expression, timeout = 60000) {
  const endAt = Date.now() + timeout;
  let last = null;
  while (Date.now() < endAt) {
    try {
      last = await evalJs(page, expression);
      if (last) return last;
    } catch (error) {
      last = error.message;
    }
    await sleep(500);
  }
  throw new Error(`Timed out waiting for ${expression}; last=${last}`);
}

async function queryAll(page, selector) {
  const document = await page.send('DOM.getDocument', { depth: -1, pierce: true });
  const result = await page.send('DOM.querySelectorAll', { nodeId: document.root.nodeId, selector });
  return result.nodeIds || [];
}

async function setFile(page, selector, filePath) {
  const nodeIds = await queryAll(page, selector);
  if (!nodeIds.length) throw new Error(`File input missing: ${selector}`);
  await page.send('DOM.setFileInputFiles', { nodeId: nodeIds[0], files: [filePath] });
}

function walkFiles(root, output = []) {
  if (!fs.existsSync(root)) return output;
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    const full = path.join(root, entry.name);
    if (entry.isDirectory()) walkFiles(full, output);
    else if (/\.(mp4|mov)$/i.test(entry.name)) output.push(full);
  }
  return output;
}

function chooseVideos() {
  const videos = videoRoots
    .flatMap(root => walkFiles(root))
    .map(file => ({ file, stat: fs.statSync(file) }))
    .filter(item => item.stat.size > 100000)
    .sort((left, right) => right.stat.mtimeMs - left.stat.mtimeMs);
  const unique = [];
  const seen = new Set();
  for (const item of videos) {
    const key = path.basename(item.file).replace(/-\d+(?=\.[^.]+$)/, '').toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    unique.push(item.file);
    if (unique.length >= 10) break;
  }
  if (unique.length < 10) throw new Error(`Need 10 real MP4/MOV files, found ${unique.length}.`);
  return unique;
}

async function uploadPair(page, videoPath) {
  await setFile(page, 'input.el-upload__input[type="file"][accept*=".mp4"]', videoPath);
  await setFile(page, 'input.el-upload__input[type="file"][accept*=".jpg"]', avatarPath);
  await waitFor(page, `!!document.querySelector('.motion-video-upload-wrapper .upload__placeholder__result, .motion-video-upload-wrapper video')
    && !!document.querySelector('.human-image-upload-wrapper img.preview-background, .human-image-upload-wrapper .result img')`, 45000);
  await sleep(1200);
}

async function uploadVideoOnly(page, videoPath) {
  await setFile(page, 'input.el-upload__input[type="file"][accept*=".mp4"]', videoPath);
  await waitFor(page, `!!document.querySelector('.motion-video-upload-wrapper .upload__placeholder__result, .motion-video-upload-wrapper video')
    && !!document.querySelector('.human-image-upload-wrapper img.preview-background, .human-image-upload-wrapper .result img')`, 45000);
  await sleep(1200);
}

async function clearSlot(page, selector) {
  const rect = await evalJs(page, `(() => {
    const wrapper = document.querySelector(${JSON.stringify(selector)});
    if (!wrapper) return null;
    wrapper.scrollIntoView({ block: 'center', inline: 'center' });
    const rect = wrapper.getBoundingClientRect();
    return { x: rect.left, y: rect.top, width: rect.width, height: rect.height };
  })()`, true);
  if (!rect) throw new Error(`Wrapper missing: ${selector}`);

  for (const [x, y] of [
    [rect.x + rect.width / 2, rect.y + Math.min(90, rect.height / 2)],
    [rect.x + rect.width - 24, rect.y + 24],
    [rect.x + rect.width - 32, rect.y + 24]
  ]) {
    await page.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y, button: 'none' });
    await sleep(220);
  }

  let result = await evalJs(page, `(() => {
    const wrapper = document.querySelector(${JSON.stringify(selector)});
    if (!wrapper) return { clicked: false, reason: 'missing' };
    for (const type of ['mouseenter', 'mouseover', 'mousemove']) {
      wrapper.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, composed: true }));
    }
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const wrapperRect = wrapper.getBoundingClientRect();
    const trashPathPattern = /M8\\.23328 1\\.40002|L6\\.62687 3\\.90002|V17\\.5C/i;
    const isDeleteControl = element => {
      const label = String((element.getAttribute('aria-label') || '') + ' ' + (element.getAttribute('title') || '') + ' ' + (element.className || ''));
      const uses = Array.from(element.querySelectorAll('use')).flatMap(use => [use.getAttribute('href'), use.getAttribute('xlink:href')]).filter(Boolean);
      const paths = Array.from(element.querySelectorAll('path')).map(path => path.getAttribute('d') || '').join(' ');
      return uses.includes('#icon-delete') || /delete|trash|remove/i.test(label) || trashPathPattern.test(paths);
    };
    const deleteUse = Array.from(wrapper.querySelectorAll('use'))
      .filter(use => [use.getAttribute('href'), use.getAttribute('xlink:href')].some(value => String(value || '') === '#icon-delete'))
      .pop();
    let deleteControl = deleteUse?.closest('a, button, [role="button"], [tabindex]');
    if (!deleteControl) {
      deleteControl = Array.from(wrapper.querySelectorAll('a, button, [role="button"], [tabindex], .el-tooltip__trigger'))
        .filter(element => visible(element) && isDeleteControl(element))
        .sort((left, right) => right.getBoundingClientRect().right - left.getBoundingClientRect().right)[0];
    }
    if (!deleteControl) {
      deleteControl = Array.from(wrapper.querySelectorAll('a, button, [role="button"], [tabindex], .el-tooltip__trigger'))
        .filter(element => {
          if (!visible(element)) return false;
          const rect = element.getBoundingClientRect();
          return rect.top <= wrapperRect.top + 72
            && rect.right >= wrapperRect.right - 96
            && Array.from(element.querySelectorAll('path')).some(path => trashPathPattern.test(path.getAttribute('d') || ''));
        })
        .sort((left, right) => right.getBoundingClientRect().right - left.getBoundingClientRect().right)[0];
    }
    if (!deleteControl) return { clicked: false, reason: 'delete-missing', html: wrapper.outerHTML.slice(0, 400) };
    const rect = deleteControl.getBoundingClientRect();
    deleteControl.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true, cancelable: true, composed: true }));
    deleteControl.click();
    return {
      clicked: true,
      rect: { x: Math.round(rect.x), y: Math.round(rect.y), width: Math.round(rect.width), height: Math.round(rect.height) },
      className: String(deleteControl.className || '')
    };
  })()`, true);
  await sleep(900);
  if (!result.clicked && selector === '.motion-video-upload-wrapper') {
    const x = rect.x + rect.width - 24;
    const y = rect.y + 24;
    await page.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y, button: 'none' });
    await sleep(120);
    await page.send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1 });
    await page.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1 });
    await sleep(900);
    const cleared = await evalJs(page, `(() => {
      const wrapper = document.querySelector('.motion-video-upload-wrapper');
      if (!wrapper) return false;
      const uploading = Array.from(wrapper.querySelectorAll('.uploading')).some(element => getComputedStyle(element).display !== 'none');
      const hasResult = !!wrapper.querySelector('.result video, video, .upload__placeholder__result');
      const hasPlaceholder = /Add video of character actions/i.test(String(wrapper.textContent || ''));
      return !uploading && (hasPlaceholder || !hasResult);
    })()`, true);
    result = cleared
      ? { clicked: true, fallback: 'coordinate_video_trash', rect: { x: Math.round(x), y: Math.round(y) } }
      : { ...result, fallback: 'coordinate_video_trash_failed' };
  }
  return result;
}

async function pageState(page) {
  return evalJson(page, `(() => ({
    bindReady: !!document.querySelector('.bind-subject__button'),
    generateReady: Array.from(document.querySelectorAll('button, [role="button"]')).some(element => /generate/i.test(String(element.innerText || element.textContent || '')) && !element.disabled),
    videoReady: !!document.querySelector('.motion-video-upload-wrapper .upload__placeholder__result, .motion-video-upload-wrapper video'),
    imageReady: !!document.querySelector('.human-image-upload-wrapper img.preview-background, .human-image-upload-wrapper .result img'),
    videoText: String(document.querySelector('.motion-video-upload-wrapper')?.innerText || '').slice(0, 100),
    imageText: String(document.querySelector('.human-image-upload-wrapper')?.innerText || '').slice(0, 100)
  }))()`);
}

async function main() {
  if (!fs.existsSync(avatarPath)) throw new Error(`Avatar image missing: ${avatarPath}`);
  const videos = chooseVideos();
  const browser = new Cdp((await getJson('/json/version')).webSocketDebuggerUrl);
  await browser.open();
  const created = await browser.send('Target.createTarget', {
    url: 'https://kling.ai/app/video-motion-control/new',
    newWindow: false
  });
  let pageInfo = null;
  for (let i = 0; i < 40; i += 1) {
    pageInfo = (await getJson('/json/list')).find(target => target.id === created.targetId);
    if (pageInfo?.webSocketDebuggerUrl) break;
    await sleep(250);
  }
  if (!pageInfo?.webSocketDebuggerUrl) throw new Error('Created Kling tab did not expose a debugger endpoint.');
  const page = new Cdp(pageInfo.webSocketDebuggerUrl);
  await page.open();
  await page.send('Runtime.enable');
  await page.send('Page.enable');
  await page.send('DOM.enable');

  const cycles = [];
  try {
    await waitFor(page, `document.querySelectorAll('input.el-upload__input[type="file"][accept*=".mp4"]').length
      && document.querySelectorAll('input.el-upload__input[type="file"][accept*=".jpg"]').length`, 90000);
    for (let index = 0; index < videos.length; index += 1) {
      const video = videos[index];
      let previousVideoDelete = null;
      if (index === 0) {
        await uploadPair(page, video);
      } else {
        try {
          await uploadVideoOnly(page, video);
          previousVideoDelete = { clicked: false, skipped: true, replacement: 'direct_file_input' };
        } catch (error) {
          previousVideoDelete = await clearSlot(page, '.motion-video-upload-wrapper');
          if (!previousVideoDelete.clicked) {
            throw new Error(`Previous motion video delete failed before cycle ${index + 1}: ${JSON.stringify(previousVideoDelete)}`);
          }
          await uploadVideoOnly(page, video);
        }
      }
      const beforeClear = await pageState(page);
      cycles.push({
        cycle: index + 1,
        video: path.basename(video),
        previousVideoDelete,
        beforeClear,
        imageStillPresent: beforeClear.imageReady
      });
      if (!beforeClear.videoReady || !beforeClear.imageReady) {
        throw new Error(`Delete failed on cycle ${index + 1}: ${JSON.stringify(cycles[cycles.length - 1])}`);
      }
    }
    const finalVideoDelete = await clearSlot(page, '.motion-video-upload-wrapper');
    if (!finalVideoDelete.clicked) throw new Error(`Final motion video delete failed: ${JSON.stringify(finalVideoDelete)}`);
    cycles.push({ cycle: 'cleanup', finalVideoDelete, afterCleanup: await pageState(page) });
  } finally {
    page.close();
    await browser.send('Target.closeTarget', { targetId: created.targetId }).catch(() => {});
    browser.close();
  }

  console.log(JSON.stringify({
    ok: true,
    avatar: avatarPath,
    count: cycles.length,
    videos,
    cycles: cycles.map(cycle => typeof cycle.cycle === 'number' ? ({
      cycle: cycle.cycle,
      video: cycle.video,
      bindReadyBeforeClear: cycle.beforeClear.bindReady,
      generateReadyBeforeClear: cycle.beforeClear.generateReady,
      previousVideoDeleted: cycle.previousVideoDelete ? cycle.previousVideoDelete.clicked : null,
      imageStillPresent: cycle.imageStillPresent
    }) : cycle)
  }, null, 2));
}

main().catch(error => {
  console.error(error.stack || error.message || String(error));
  process.exit(1);
});
