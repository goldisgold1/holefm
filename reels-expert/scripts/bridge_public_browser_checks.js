// Run with Playwright CLI against scripts/bridge_editor_preview.py only.
// Synthetic destinations are intercepted locally; native phone transitions are not simulated as successes.
async (page) => {
  const gateway = new URL(page.url()).origin;
  if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(gateway)) throw new Error('Use the isolated loopback preview');
  const status = await (await page.request.get(gateway + '/api/bridge/status')).json();
  if (status.preview !== true) throw new Error('Refusing a live dashboard');
  const config = await (await page.request.get(gateway + '/api/bridge/config')).json();
  if (config.pages[0]?.account_id !== 'preview-account-one') throw new Error('Refusing non-synthetic page state');
  config.pages = config.pages.filter(p => ['demo-one','demo-two'].includes(p.id));
  config.routes = config.routes.filter(r => ['demo-one','demo-two'].includes(r.page_id));
  const upstream = status.admin_url, checks = [], errors = [], contexts = [];
  const assert = (condition, label) => { if (!condition) throw new Error(label); checks.push(label); };
  const first = config.pages[0];
  first.deeplink.mode = 'off';
  const direct = structuredClone(first), escape = structuredClone(first);
  direct.id = 'demo-direct'; direct.deeplink.mode = 'direct';
  escape.id = 'demo-escape'; escape.deeplink.mode = 'immediate';
  config.pages.push(direct, escape);
  for (const [p, path] of [[direct, '/direct'], [escape, '/escape']]) {
    for (const host of ['127.0.0.1', 'localhost']) config.routes.push({host, path, page_id:p.id});
  }
  config.pages[1].protection.geo = {mode:'allow', countries:['AQ'], unknown:'block'};
  const saved = await page.request.post(gateway + '/api/bridge/config', {data:{config}});
  assert(saved.status() === 200, 'Only the isolated synthetic configuration is changed');
  async function newPage(options = {}) {
    // HeadlessChrome is intentionally classified as a crawler by the application.
    const context = await page.context().browser().newContext({userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',...options}); contexts.push(context);
    const p = await context.newPage();
    p.on('pageerror', error => errors.push(error.message));
    await p.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.hostname === 'destination.invalid') return route.fulfill({status:200, contentType:'text/html', body:'<h1>Synthetic destination intercepted</h1>'});
      if (['localhost','127.0.0.1'].includes(url.hostname)) return route.continue();
      return route.abort();
    });
    return p;
  }
  try {
    const p = await newPage({viewport:{width:390,height:844}});
    assert((await p.goto(upstream)).status() === 200, 'Normal public profile renders');
    await p.getByRole('heading', {name:'Demo creator',exact:true}).waitFor();
    assert(!(await p.content()).includes('https://destination.invalid'), 'Verified profile HTML does not disclose destinations');
    assert(await p.getByRole('link',{name:'Latest updates',exact:true}).isVisible(), 'Normal destination card is available');
    await p.getByRole('link',{name:/Members page/}).click();
    const sheet = p.getByRole('dialog',{name:'Adults only'});
    await sheet.waitFor();
    assert(await sheet.isVisible(), 'Adult card opens its client confirmation sheet');
    await sheet.getByRole('button',{name:'Go back',exact:true}).click();
    await sheet.waitFor({state:'hidden'});
    assert(await p.getByRole('heading',{name:'Demo creator',exact:true}).isVisible(), 'Cancelling confirmation keeps the profile');
    await p.getByRole('link',{name:/Members page/}).click();
    await sheet.getByRole('link',{name:'I’m 18 or older, continue',exact:true}).click();
    await p.getByRole('heading',{name:'Synthetic destination intercepted'}).waitFor();
    assert(new URL(p.url()).pathname === '/members', 'Confirmed adult card uses its own protected redirect');
    await p.goto(upstream);
    await p.getByRole('link',{name:'Latest updates',exact:true}).click();
    await p.getByRole('heading',{name:'Synthetic destination intercepted'}).waitFor();
    assert(new URL(p.url()).pathname === '/updates', 'Ordinary card uses its own protected redirect');
    await p.goto(upstream + '/direct');
    await p.getByRole('heading',{name:'Adults only',exact:true}).waitFor();
    assert(!(await p.getByRole('heading',{name:'Demo creator',exact:true}).count()), 'Direct mode shows confirmation before the profile');
    assert(!(await p.content()).includes('https://destination.invalid'), 'Direct confirmation does not disclose the destination');
    await p.getByRole('link',{name:'I’m 18 or older, continue',exact:true}).click();
    await p.getByRole('heading',{name:'Synthetic destination intercepted'}).waitFor();
    assert(new URL(p.url()).pathname === '/updates', 'Direct mode reaches the configured primary card');

    // Desktop Instagram UA exercises the unsupported-native-browser fallback without launching any OS protocol handler.
    const fallback = await newPage({userAgent:'Mozilla/5.0 Instagram 400.0',viewport:{width:390,height:844}});
    await fallback.goto(upstream + '/escape');
    await fallback.getByRole('heading',{name:'Opening your browser…',exact:true}).waitFor();
    assert(!(await fallback.content()).includes('Latest updates'), 'Immediate handoff screen contains no profile cards');
    assert(await fallback.getByRole('link',{name:'Continue in this app',exact:true}).isVisible(), 'Immediate handoff provides manual continuation');
    await fallback.screenshot({path:'output/playwright/bridge-escape-manual.png'});
    await fallback.getByRole('button',{name:'Open browser',exact:true}).click();
    await fallback.getByRole('heading',{name:'Demo creator',exact:true}).waitFor();
    assert(new URL(fallback.url()).searchParams.get('bridge_open') === '1', 'Unsupported native handoff falls back through the same-origin handoff');
    await fallback.reload();
    assert(await fallback.getByRole('heading',{name:'Demo creator',exact:true}).isVisible(), 'Continuation marker prevents another immediate handoff loop');
    await fallback.goto(upstream + '/escape');
    await fallback.getByRole('link',{name:'Continue in this app',exact:true}).click();
    await fallback.getByRole('heading',{name:'Demo creator',exact:true}).waitFor();
    assert(new URL(fallback.url()).searchParams.get('bridge_open') === '1', 'Explicit in-app continuation also avoids a handoff loop');
    await fallback.setViewportSize({width:320,height:700});
    assert(await fallback.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Public profile fits a 320px viewport');

    const noJS = await newPage({javaScriptEnabled:false,viewport:{width:390,height:844}});
    await noJS.goto(upstream);
    await noJS.getByRole('link',{name:/Members page/}).click();
    await noJS.getByRole('heading',{name:'Adults only',exact:true}).waitFor();
    assert(new URL(noJS.url()).searchParams.get('confirm') === 'members', 'Adult confirmation works without JavaScript');
    await noJS.getByRole('link',{name:'Go back',exact:true}).click();
    assert(await noJS.getByRole('heading',{name:'Demo creator',exact:true}).isVisible(), 'No-JavaScript confirmation can be cancelled');
    const denied = await noJS.goto(upstream + '/second');
    assert(denied.status() === 403, 'Country allowlist denial works in the browser');
    assert(await noJS.getByRole('heading',{name:'Page unavailable',exact:true}).isVisible(), 'Country denial has a readable error page');
    const crawler = await newPage({userAgent:'facebookexternalhit/1.1'});
    const preview = await crawler.goto(upstream);
    assert(preview.status() === 200, 'Crawler front door stays readable');
    assert(!(await crawler.content()).includes('Latest updates'), 'Crawler browser gets no protected cards');
    assert(errors.length === 0, 'Public flows raised no JavaScript exceptions');
    return {passed:checks.length,checks,native_phone_transition:'Not tested; owner phone required',external_requests:'Only loopback; synthetic destination intercepted'};
  } catch (error) {
    const state = [];
    for (const context of contexts) for (const p of context.pages()) {
      state.push({path:new URL(p.url()).pathname, text:(await p.locator('body').innerText().catch(() => '')).slice(0,400)});
    }
    throw new Error(JSON.stringify({error:error.message,completed_checks:checks,state}));
  } finally {
    for (const context of contexts) await context.close();
  }
}
