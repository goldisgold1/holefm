globalThis.crypto = require('crypto').webcrypto;

const { Stagehand } = require('@browserbasehq/stagehand');
const fs = require('fs');
const path = require('path');

const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const appRoot = path.join(process.env.APPDATA, 'hole-ai-desktop', 'automation');
const jobsDir = path.join(appRoot, 'jobs');
const workspaceRoot = path.join(appRoot, 'workspace');
const downloadsPath = path.join(appRoot, 'kling-downloads', 'manual-recovery');

function option(name, fallback = '') {
  const prefix = `${name}=`;
  const match = process.argv.find(arg => String(arg || '').startsWith(prefix));
  if (match) return match.slice(prefix.length);
  const index = process.argv.indexOf(name);
  return index >= 0 && process.argv[index + 1] ? process.argv[index + 1] : fallback;
}

function readJson(filePath, fallback = null) {
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8').replace(/^\uFEFF/, ''));
  } catch (_error) {
    return fallback;
  }
}

function writeJson(filePath, value) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, JSON.stringify(value, null, 2), 'utf8');
}

function safeFileName(value) {
  return String(value || '')
    .replace(/[<>:"/\\|?*\x00-\x1F]+/g, '_')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 160) || 'file';
}

function uniqueSavePath(folder, fileName) {
  fs.mkdirSync(folder, { recursive: true });
  const parsed = path.parse(fileName);
  let candidate = path.join(folder, fileName);
  let index = 1;
  while (fs.existsSync(candidate)) {
    candidate = path.join(folder, `${parsed.name}-${index}${parsed.ext}`);
    index += 1;
  }
  return candidate;
}

function listDownloads() {
  if (!fs.existsSync(downloadsPath)) return [];
  return fs.readdirSync(downloadsPath, { withFileTypes: true })
    .filter(entry => entry.isFile() && !/\.(crdownload|tmp|part)$/i.test(entry.name))
    .map(entry => {
      const filePath = path.join(downloadsPath, entry.name);
      const stat = fs.statSync(filePath);
      return { path: filePath, size: stat.size, mtimeMs: stat.mtimeMs };
    })
    .sort((left, right) => right.mtimeMs - left.mtimeMs);
}

function latestCompleteSnapshot(workspace) {
  if (!fs.existsSync(workspace)) return null;
  return fs.readdirSync(workspace)
    .filter(fileName => /^kling-(submit|check)-.*\.json$/i.test(fileName))
    .map(fileName => {
      const filePath = path.join(workspace, fileName);
      return { fileName, filePath, snapshot: readJson(filePath) };
    })
    .filter(item => item.snapshot?.preferred?.workId && item.snapshot?.preferred?.complete)
    .sort((left, right) => fs.statSync(right.filePath).mtimeMs - fs.statSync(left.filePath).mtimeMs)[0] || null;
}

function latestSubmittedJobSnapshot(workspace) {
  if (!fs.existsSync(workspace)) return null;
  return fs.readdirSync(workspace)
    .filter(fileName => /^kling-(submit|check)-.*\.json$/i.test(fileName))
    .map(fileName => {
      const filePath = path.join(workspace, fileName);
      return { fileName, filePath, snapshot: readJson(filePath) };
    })
    .filter(item => item.snapshot?.preferred?.workId)
    .sort((left, right) => fs.statSync(right.filePath).mtimeMs - fs.statSync(left.filePath).mtimeMs)[0] || null;
}

function findWorkspaceSource(workspace) {
  if (!fs.existsSync(workspace)) return '';
  const file = fs.readdirSync(workspace, { withFileTypes: true })
    .filter(entry => entry.isFile() && /\.(mp4|mov|m4v|webm)$/i.test(entry.name))
    .map(entry => path.join(workspace, entry.name))[0];
  return file || '';
}

function buildTargets(sessionId, limit) {
  const explicitMapPath = option('--map', '');
  if (explicitMapPath) {
    const entries = readJson(explicitMapPath, []);
    return entries.map(entry => {
      const jobDir = String(entry.jobDir || entry.jobId || '').trim();
      const workspace = path.isAbsolute(jobDir) ? jobDir : path.join(workspaceRoot, jobDir);
      const jobId = path.basename(workspace);
      const jobPath = path.join(jobsDir, `${jobId}.json`);
      const job = readJson(jobPath, { id: jobId });
      const sourcePath = entry.sourcePath && fs.existsSync(entry.sourcePath)
        ? entry.sourcePath
        : (job.sourcePath && fs.existsSync(job.sourcePath) ? job.sourcePath : findWorkspaceSource(workspace));
      return {
        jobPath: fs.existsSync(jobPath) ? jobPath : '',
        job,
        workspace,
        workId: String(entry.workId || '').trim(),
        sourcePath,
        originalSourcePath: entry.originalSourcePath || job.originalSourcePath || '',
        sourceName: entry.sourceName || job.sourceName || path.basename(sourcePath || 'reel.mp4'),
        snapshotPath: '',
        trace: entry
      };
    }).filter(target => target.workId && target.sourcePath);
  }
  const targets = [];
  const jobFiles = fs.existsSync(jobsDir) ? fs.readdirSync(jobsDir).filter(file => file.endsWith('.json')) : [];
  for (const jobFile of jobFiles) {
    const jobPath = path.join(jobsDir, jobFile);
    const job = readJson(jobPath);
    if (!job?.id || (sessionId && !String(job.id).startsWith(sessionId))) continue;
    if (job.state === 'kling_completed' && job.outputPath && fs.existsSync(job.outputPath) && job.reelFinisherBundle?.manifestPath && fs.existsSync(job.reelFinisherBundle.manifestPath)) continue;
    const workspace = path.join(workspaceRoot, job.id);
    const completeSnapshot = latestCompleteSnapshot(workspace);
    const submittedSnapshot = latestSubmittedJobSnapshot(workspace);
    const workId = String(
      completeSnapshot?.snapshot?.preferred?.workId
      || job.workId
      || job.klingElementResult?.workId
      || job.klingGenerationCardSnapshot?.preferred?.workId
      || ''
    ).trim();
    if (!workId) continue;
    const sourcePath = job.sourcePath && fs.existsSync(job.sourcePath) ? job.sourcePath : findWorkspaceSource(workspace);
    targets.push({
      jobPath,
      job,
      workspace,
      workId,
      sourcePath,
      originalSourcePath: job.originalSourcePath || '',
      sourceName: job.sourceName || path.basename(sourcePath || 'reel.mp4'),
      snapshotPath: completeSnapshot?.filePath || submittedSnapshot?.filePath || ''
    });
  }
  return targets
    .sort((left, right) => String(left.job.id).localeCompare(String(right.job.id)))
    .slice(0, Math.max(0, limit || targets.length));
}

async function findAndCenterWork(page, workId) {
  for (let attempt = 0; attempt < 90; attempt += 1) {
    const state = await page.evaluate((targetWorkId) => {
      const item = Array.from(document.querySelectorAll('.item-container[data-work-id]'))
        .find(element => String(element.getAttribute('data-work-id') || '').trim() === targetWorkId);
      const card = item?.closest('.creation-stream-item');
      if (card) {
        card.scrollIntoView({ block: 'center', inline: 'nearest' });
        return { found: true, count: document.querySelectorAll('.item-container[data-work-id]').length };
      }
      const scrollers = [
        document.scrollingElement,
        document.documentElement,
        document.body,
        ...Array.from(document.querySelectorAll('*')).filter(element => element.scrollHeight > element.clientHeight + 100)
      ].filter(Boolean);
      let moved = false;
      for (const scroller of scrollers.slice(0, 50)) {
        const before = scroller.scrollTop;
        scroller.scrollTop = before + Math.max(900, Math.floor((scroller.clientHeight || window.innerHeight) * 0.95));
        if (scroller.scrollTop !== before) moved = true;
      }
      return { found: false, moved, count: document.querySelectorAll('.item-container[data-work-id]').length };
    }, workId).catch(error => ({ found: false, moved: false, error: error?.message || String(error) }));
    if (state.found) {
      await wait(600);
      return true;
    }
    if (attempt > 1 && !state.moved) return false;
    await wait(800);
  }
  return false;
}

async function downloadWork(page, workId) {
  const before = new Set(listDownloads().map(file => file.path));
  const opened = await page.evaluate((targetWorkId) => {
    const visible = element => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return rect.width > 2 && rect.height > 2 && style.display !== 'none' && style.visibility !== 'hidden';
    };
    const iconUse = (root, name) => Array.from(root.querySelectorAll('use'))
      .find(use => [use.getAttribute('href'), use.getAttribute('xlink:href')].some(value => String(value || '') === name));
    const item = Array.from(document.querySelectorAll('.item-container[data-work-id]'))
      .find(element => String(element.getAttribute('data-work-id') || '').trim() === targetWorkId);
    const card = item?.closest('.creation-stream-item');
    if (!card) return false;
    card.scrollIntoView({ block: 'center', inline: 'nearest' });
    const use = iconUse(card, '#icon-download');
    let trigger = use?.closest('button, [role="button"], .el-tooltip__trigger')?.closest('[role="button"][aria-haspopup="menu"], .el-dropdown [role="button"]')
      || use?.closest('button, [role="button"], .el-tooltip__trigger');
    if (!trigger) {
      trigger = Array.from(card.querySelectorAll('[role="button"][aria-haspopup="menu"], button, .el-tooltip__trigger'))
        .filter(visible)
        .find(element => iconUse(element, '#icon-download') || /download/i.test(String(element.textContent || element.getAttribute('aria-label') || element.getAttribute('title') || '')));
    }
    if (!trigger) return false;
    trigger.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true, cancelable: true, composed: true }));
    trigger.dispatchEvent(new MouseEvent('mouseover', { bubbles: true, cancelable: true, composed: true }));
    trigger.click();
    return true;
  }, workId);
  if (!opened) throw new Error(`download trigger missing for ${workId}`);
  await wait(700);
  const picked = await page.evaluate(async () => {
    const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
    const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
    const checked = element => {
      const input = element?.matches?.('input[type="checkbox"]') ? element : element?.querySelector?.('input[type="checkbox"]');
      if (input) return !!input.checked || String(input.getAttribute('aria-checked') || '').toLowerCase() === 'true';
      const switchElement = element?.matches?.('[role="switch"]') ? element : element?.querySelector?.('[role="switch"]');
      if (switchElement) return String(switchElement.getAttribute('aria-checked') || '').toLowerCase() === 'true';
      return /\bis-checked\b|\bchecked\b/i.test(String(element?.className || ''));
    };
    let menu = null;
    for (let attempt = 0; attempt < 12; attempt += 1) {
      menu = Array.from(document.querySelectorAll('ul.download-dropdown[role="menu"], .download-dropdown[role="menu"]'))
        .find(element => {
          const rect = element.getBoundingClientRect();
          const style = getComputedStyle(element);
          const popper = element.closest('.el-popper, .el-dropdown__popper');
          const popperStyle = popper ? getComputedStyle(popper) : null;
          return rect.width > 0 && rect.height > 0 && style.display !== 'none' && style.visibility !== 'hidden'
            && (!popperStyle || (popperStyle.display !== 'none' && popperStyle.visibility !== 'hidden'));
        });
      if (menu) break;
      await wait(250);
    }
    const root = menu || document;
    const watermark = Array.from(root.querySelectorAll('li[role="menuitem"], .download-option-item-wrapper, div, label'))
      .find(element => /Without\s+Watermark/i.test(clean(element.textContent || element.innerText || '')));
    if (watermark && watermark.getAttribute('aria-disabled') !== 'true') {
      const switchTarget = watermark.querySelector('[role="switch"], input[type="checkbox"], .el-switch, .el-switch__core')
        || watermark.closest('[role="menuitem"]')
        || watermark;
      if (!checked(watermark) && !checked(switchTarget)) {
        switchTarget.click();
        await wait(300);
      }
    }
    const video = Array.from(root.querySelectorAll('.download-option-item-wrapper[role="menuitem"], li[role="menuitem"], .download-option-item-wrapper'))
      .find(element => {
        const text = clean(element.textContent || '');
        const lower = text.toLowerCase();
        return lower.includes('video') && lower.includes('mp4') && !/Before\s*&\s*After/i.test(text);
      });
    if (!video || video.getAttribute('aria-disabled') === 'true') {
      const candidates = Array.from(root.querySelectorAll('*'))
        .filter(element => /Video|MP4|MOV|Watermark|Template/i.test(clean(element.textContent || '')))
        .slice(0, 25)
        .map(element => ({
          tag: element.tagName,
          cls: String(element.className || '').slice(0, 120),
          role: element.getAttribute('role') || '',
          disabled: element.getAttribute('aria-disabled') || '',
          text: clean(element.textContent || '').slice(0, 160)
        }));
      return { ok: false, text: clean(root.textContent || '').slice(0, 300), watermark: !!watermark, watermarkChecked: watermark ? checked(watermark) : null, candidates };
    }
    video.scrollIntoView({ block: 'center', inline: 'center' });
    const rect = video.getBoundingClientRect();
    return {
      ok: true,
      click: { x: Math.round(rect.left + rect.width / 2), y: Math.round(rect.top + rect.height / 2) },
      watermark: !!watermark,
      watermarkChecked: watermark ? checked(watermark) : null
    };
  });
  if (!picked.ok) throw new Error(`MP4 menu missing: ${JSON.stringify(picked)}`);
  if (picked.click) {
    await page.click(picked.click.x, picked.click.y);
  }
  const deadline = Date.now() + 240000;
  while (Date.now() < deadline) {
    const downloaded = listDownloads().find(file => !before.has(file.path) && file.size > 0);
    if (downloaded) return downloaded.path;
    await wait(700);
  }
  throw new Error(`download timeout for ${workId}`);
}

function stageBundle(target, downloadedPath) {
  const settings = readJson(path.join(appRoot, 'settings.json'), {});
  const reviewFolder = String(target.trace?.reviewFolder || settings.reviewFolder || '').trim() || path.join(appRoot, 'reel-finisher-inbox', 'human-review');
  const approvedInboxFolder = String(settings.reelFinisherInboxFolder || '').trim() || path.join(appRoot, 'reel-finisher-inbox');
  const sourceBase = safeFileName(path.basename(target.sourceName, path.extname(target.sourceName))) || 'reel';
  const sourcePath = target.sourcePath && fs.existsSync(target.sourcePath) ? target.sourcePath : '';
  const originalPath = target.originalSourcePath && fs.existsSync(target.originalSourcePath) ? target.originalSourcePath : sourcePath;
  if (!originalPath || !fs.existsSync(originalPath)) throw new Error(`original source missing for ${target.job.id}`);
  const resultFolder = path.join(target.workspace, 'kling-results');
  fs.mkdirSync(resultFolder, { recursive: true });
  const outputPath = uniqueSavePath(resultFolder, `${sourceBase}-kling-recovered-${target.workId}.mp4`);
  fs.copyFileSync(downloadedPath, outputPath);
  const bundleDir = uniqueSavePath(reviewFolder, `${sourceBase}_${String(target.job.id || Date.now()).slice(-18).replace(/[^a-z0-9-]+/gi, '')}`);
  fs.mkdirSync(bundleDir, { recursive: true });
  const toEditName = `${sourceBase}_toedit.mp4`;
  const originalName = `${sourceBase}_original${path.extname(originalPath) || '.mp4'}`;
  const toEditPath = path.join(bundleDir, toEditName);
  const captionSourcePath = path.join(bundleDir, originalName);
  fs.copyFileSync(outputPath, toEditPath);
  fs.copyFileSync(originalPath, captionSourcePath);
  const manifest = {
    schema: 'holeai.reelFinisher.bundle.v1',
    id: path.basename(bundleDir),
    createdAt: new Date().toISOString(),
    createdBy: 'kling_manual_recovery',
    reviewState: 'pending_human_review',
    reviewInstruction: `Move this whole folder into ${approvedInboxFolder} after the final reel and original caption source pass review.`,
    automationJobId: target.job.id || '',
    sourceName: target.sourceName,
    workId: target.workId,
    originalSourcePath: originalPath,
    generatedVideoPath: outputPath,
    trace: target.trace || null,
    toEdit: toEditName,
    captionSource: originalName,
    toEditPath,
    captionSourcePath
  };
  writeJson(path.join(bundleDir, 'manifest.json'), manifest);
  if (target.jobPath && fs.existsSync(target.jobPath)) {
    writeJson(target.jobPath, {
      ...target.job,
      state: 'kling_completed',
      checkedAt: Date.now(),
      completedAt: Date.now(),
      workId: target.workId,
      downloadedPath,
      outputPath,
      klingOutputPath: outputPath,
      reelFinisherBundle: { ...manifest, bundleDir, manifestPath: path.join(bundleDir, 'manifest.json'), reviewPath: reviewFolder, approvedInboxPath: approvedInboxFolder },
      error: null,
      klingLastError: null,
      updatedAt: Date.now()
    });
  }
  return { outputPath, bundleDir, manifestPath: path.join(bundleDir, 'manifest.json') };
}

async function main() {
  const sessionId = option('--session', '');
  const limit = Number(option('--limit', '0')) || 0;
  const targets = buildTargets(sessionId, limit);
  const report = { startedAt: new Date().toISOString(), sessionId, targetCount: targets.length, completed: [], failed: [] };
  if (!targets.length) {
    console.log(JSON.stringify({ ...report, note: 'No recoverable targets with saved work IDs were found.' }, null, 2));
    return;
  }
  fs.mkdirSync(downloadsPath, { recursive: true });
  const profileDir = path.join(appRoot, 'kling-stagehand-edge-profile');
  const stagehand = new Stagehand({
    env: 'LOCAL',
    keepAlive: false,
    model: { modelName: 'openai/gpt-5.4-mini', apiKey: 'unused' },
    localBrowserLaunchOptions: {
      headless: false,
      executablePath: 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
      userDataDir: profileDir,
      preserveUserDataDir: true,
      downloadsPath,
      viewport: { width: 1440, height: 1000 }
    }
  });
  try {
    await stagehand.init();
    const context = stagehand.context;
    const page = context.activePage() || context.pages()[0] || await context.newPage('https://kling.ai/app/video-motion-control/new');
    await page.goto('https://kling.ai/app/video-motion-control/new');
    await wait(5000);
    const bodyText = await page.evaluate(() => document.body?.innerText || '').catch(() => '');
    if (/Log in to Kling|Sign in/i.test(bodyText) && !/Motion Control/i.test(bodyText)) throw new Error('Kling login/session required in recovery browser');
    for (const target of targets) {
      try {
        console.log(`RECOVER ${target.job.id} ${target.workId} ${target.sourceName}`);
        await page.goto('https://kling.ai/app/video-motion-control/new').catch(() => {});
        await wait(2500);
        const found = await findAndCenterWork(page, target.workId);
        if (!found) throw new Error(`work id not found: ${target.workId}`);
        const downloadedPath = await downloadWork(page, target.workId);
        const staged = stageBundle(target, downloadedPath);
        report.completed.push({ jobId: target.job.id, workId: target.workId, downloadedPath, ...staged });
        console.log(`DONE ${target.job.id} ${staged.bundleDir}`);
      } catch (error) {
        const message = error?.message || String(error);
        report.failed.push({ jobId: target.job.id, workId: target.workId, sourceName: target.sourceName, error: message });
        console.error(`FAIL ${target.job.id} ${message}`);
      }
    }
  } finally {
    await stagehand.close({ force: true }).catch(() => {});
  }
  const reportPath = path.join(appRoot, 'logs', `kling-download-recovery-${Date.now()}.json`);
  writeJson(reportPath, { ...report, finishedAt: new Date().toISOString() });
  console.log(JSON.stringify({ ...report, reportPath }, null, 2));
}

main().catch(error => {
  console.error(error?.stack || error?.message || String(error));
  process.exit(1);
});
