// Run with playwright-cli run-code --filename against scripts/bridge_editor_preview.py.
// Synthetic UI/API integration checks; no real account configuration is read or changed.
async (page) => {
  const checks=[],errors=[];
  const assert=(value,label)=>{if(!value)throw new Error(label);checks.push(label);};
  const root=page.locator('#hfBridge');
  const pages=root.getByRole('listbox',{name:'Bridge pages',exact:true});
  const url=path=>new URL(path,page.url()).href;
  const saved=async()=>await(await page.request.get(url('/api/bridge/config'))).json();
  const publish=async()=>{await root.getByRole('button',{name:/^Publish/}).click();await root.locator('.hfb-savebar').waitFor({state:'detached'});};
  const tab=async name=>{await root.getByRole('tab',{name,exact:true}).click();};
  page.on('pageerror',error=>errors.push(error.message));
  await page.setViewportSize({width:1440,height:1000});
  if(await root.locator('[data-act="discard"]').count()){
    await root.getByRole('button',{name:'Discard',exact:true}).click();
    await root.getByRole('dialog').getByRole('button',{name:'Discard changes',exact:true}).click();
  }
  await page.reload();
  await root.getByRole('textbox',{name:'Display name',exact:true}).waitFor();
  assert(await pages.getByRole('option').count()===2,'Two account pages load from the real bridge admin proxy');
  const initial=await saved();
  assert(initial.schema_version==='bridge-pages.v2','Multi-link configuration loads as v2');
  await root.getByRole('textbox',{name:'Display name',exact:true}).fill('Edited creator');
  assert(await root.locator('.hfb-phone-profile h2').textContent()==='Edited creator','Typing updates the phone preview');
  assert((await saved()).pages[0].name==='Demo creator','Draft typing does not mutate saved configuration');

  const fixture=await(await page.request.get(url('/__preview/fixture'))).json();
  await page.route('**/api/bridge/media',async route=>{await new Promise(resolve=>setTimeout(resolve,350));await route.continue();});
  // The Upload banner button's native chooser is also checked with the CLI upload command.
  // Direct input selection keeps this batch running without the CLI's modal pause.
  await root.locator('#hfbFile').evaluate(input=>{input.dataset.target='banner';});
  const uploadResponse=page.waitForResponse(r=>r.url().endsWith('/api/bridge/media')&&r.request().method()==='POST');
  await root.locator('#hfbFile').setInputFiles(fixture.upload);
  await pages.getByRole('option',{name:/Second creator/}).click();
  assert((await uploadResponse).status()===200,'Image upload reaches the real protected media API');
  await page.unroute('**/api/bridge/media');
  await pages.getByRole('option',{name:/Edited creator/}).click();
  await root.locator('.hfb-banner>img').waitFor();
  assert(await root.locator('.hfb-banner>img').getAttribute('src').then(src=>src.includes('%2Fmedia%2F')),'Uploaded image uses the authenticated dashboard image proxy');
  assert(await root.locator('.hfb-banner>img').evaluate(async img=>{await img.decode();return img.naturalWidth>0;}),'Uploaded image decodes in the browser');
  await pages.getByRole('option',{name:/Second creator/}).click();
  assert(await root.locator('.hfb-banner>img').count()===0,'Switching accounts during upload does not attach the image to the wrong page');
  await pages.getByRole('option',{name:/Edited creator/}).click();

  await root.getByRole('button',{name:'Add social profile',exact:true}).click();
  let social=root.locator('[data-item="social"]').last();
  await social.getByRole('textbox',{name:'Profile URL or @handle'}).fill('@draft.creator');
  await social.getByRole('textbox',{name:'Profile URL or @handle'}).press('Tab');
  assert(await social.getByRole('textbox',{name:'Profile URL or @handle'}).inputValue()==='https://www.tiktok.com/@draft.creator','Social handles normalise to HTTPS platform URLs');
  await social.getByRole('spinbutton',{name:'Followers'}).fill('900');
  assert((await root.locator('.hfb-phone-followers summary').textContent()).includes('3.5K'),'Follower totals reflect visible social profiles');
  await root.getByRole('button',{name:'Move TikTok up',exact:true}).click();
  assert(await root.locator('[data-item="social"]').nth(1).getByRole('combobox',{name:'Platform'}).inputValue()==='tiktok','Social profiles can be reordered with keyboard-accessible buttons');
  await root.getByRole('button',{name:'Hide Instagram',exact:true}).click();
  assert(await root.locator('.hfb-phone-socials [title="Instagram"]').count()===0,'Hidden socials disappear from the preview');
  await root.getByRole('button',{name:'Show Instagram',exact:true}).click();
  await page.screenshot({path:'output/bridge-editor/desktop-profile.png',fullPage:false});

  await tab('Links');
  await root.getByRole('button',{name:'Add link',exact:true}).click();
  let card=root.locator('[data-item="link"]').last();
  await card.getByRole('textbox',{name:'Link title',exact:true}).fill('QA news');
  await card.getByRole('textbox',{name:'Destination URL',exact:true}).fill('https://destination.invalid/news');
  await card.getByRole('switch',{name:'18+ confirmation',exact:true}).click();
  await root.getByRole('button',{name:'Move QA news up',exact:true}).click();
  assert(await root.locator('[data-item="link"]').nth(1).getByRole('textbox',{name:'Link title'}).inputValue()==='QA news','Destination cards can be reordered');
  await root.getByRole('button',{name:'Hide QA news',exact:true}).click();
  assert(await root.locator('.hfb-phone-link').count()===2,'Hidden destination cards disappear from the preview');
  await root.getByRole('button',{name:'Show QA news',exact:true}).click();
  await root.getByRole('button',{name:'Remove QA news',exact:true}).click();
  await root.getByRole('button',{name:'Undo',exact:true}).click();
  assert(await root.locator('[data-item="link"]').count()===3,'Removing a link can be undone without losing its settings');
  await root.locator('.hfb-phone-link[data-adult="true"]').first().click();
  assert(await root.getByRole('dialog',{name:'Adults only'}).isVisible(),'Adult cards provide a confirmation preview');
  await root.getByRole('dialog').getByRole('button',{name:'Close dialog'}).click();
  await page.screenshot({path:'output/bridge-editor/desktop-links.png',fullPage:false});

  await tab('Style');
  await root.getByRole('group',{name:'Page theme',exact:true}).getByRole('button',{name:'Dark',exact:true}).click();
  await root.getByRole('button',{name:'Pink',exact:true}).click();
  assert(await root.locator('.hfb-phone').getAttribute('data-theme')==='dark','Creator theme changes independently of the Marketing editor');
  assert((await root.locator('.hfb-phone').getAttribute('style')).includes('#db2777'),'Accent colour updates the phone preview');
  await root.getByRole('textbox',{name:'Hex colour',exact:true}).fill('bad');
  await root.getByRole('button',{name:/^Publish/}).click();
  assert(await root.locator('.hfb-errors').isVisible(),'Invalid edits show an actionable validation summary');
  assert((await saved()).revision===initial.revision,'Invalid edits never reach saved configuration');
  await root.getByRole('textbox',{name:'Hex colour',exact:true}).fill('#db2777');

  await tab('Protection');
  await root.getByRole('group',{name:'Country access',exact:true}).getByRole('button',{name:'Block countries',exact:true}).click();
  await root.getByText('Edit country codes',{exact:true}).click();
  await root.getByRole('textbox',{name:'Country codes',exact:true}).fill('vn, cn');
  await root.getByRole('group',{name:'Unknown country',exact:true}).getByRole('button',{name:'Block',exact:true}).click();
  await root.getByRole('group',{name:'IP Check',exact:true}).getByRole('button',{name:'Standard',exact:true}).click();
  await root.getByText('IP rules',{exact:true}).click();
  await root.getByRole('textbox',{name:'IP blocklist',exact:true}).fill('192.0.2.0/24');
  await root.getByRole('button',{name:/Open browser first/}).click();
  await root.getByRole('textbox',{name:'Preview title',exact:true}).fill('Public preview sample');
  await root.getByRole('button',{name:'Add address',exact:true}).click();
  await root.getByRole('textbox',{name:'Domain',exact:true}).last().fill('links.preview.invalid');
  await root.getByRole('textbox',{name:'Path',exact:true}).last().fill('/creator');
  await root.getByRole('button',{name:'Crawler',exact:true}).click();
  const crawlerText=await root.locator('.hfb-phone-screen').textContent();
  assert(crawlerText.includes('Public preview sample')&&!crawlerText.includes('QA news'),'Crawler preview contains public metadata without destination cards');
  await page.screenshot({path:'output/bridge-editor/desktop-protection.png',fullPage:false});
  await publish();
  const published=await saved(),first=published.pages.find(p=>p.id==='demo-one');
  assert(published.revision===initial.revision+1,'Publish advances the real service revision');
  assert(first.name==='Edited creator'&&first.links.length===3&&first.socials.length===3,'Profile, multiple links and socials persist together');
  assert(first.links[1].adult&&first.links[1].destination_url==='https://destination.invalid/news','18+ settings and destination survive publication');
  assert(first.banner_path.startsWith('/media/')&&!published.pages[1].banner_path,'Uploaded image persists only on its original page');
  assert(first.protection.geo.countries.join(',')==='VN,CN'&&first.protection.geo.unknown==='block','Country policy persists with normalised codes');
  assert(first.protection.ip_check==='standard'&&first.protection.ip_rules.block_cidrs[0]==='192.0.2.0/24','IP policy persists');
  assert(published.routes.some(r=>r.host==='links.preview.invalid'&&r.path==='/creator'),'Host/path mapping persists');
  assert(first.style.theme==='dark'&&first.style.accent==='#db2777'&&first.deeplink.mode==='immediate','Style and browser-escape settings persist');

  await tab('Insights');
  await root.locator('.hfb-metrics').waitFor();
  assert((await root.locator('.hfb-metrics').textContent()).includes('75%'),'Stats read real synthetic country aggregates through the stats token');
  assert((await root.getByRole('table',{name:'Link performance',exact:true}).textContent()).includes('Latest updates'),'Per-link click totals render with link titles');
  await page.screenshot({path:'output/bridge-editor/desktop-stats.png',fullPage:false});
  await pages.getByRole('option',{name:/Second creator/}).click();
  await root.getByText('No activity recorded for this page in this period.',{exact:true}).waitFor();
  assert(await root.locator('.hfb-metrics b').first().textContent()==='0','Stats remain isolated between accounts');
  await pages.getByRole('option',{name:/Edited creator/}).click();
  await tab('Profile');
  await root.getByRole('textbox',{name:'Bio',exact:true}).fill('Pending unsaved edit');
  const conflict=await page.request.post(url('/__preview/conflict'));
  assert(conflict.ok(),'A second synthetic editor saves a newer revision');
  await root.getByRole('button',{name:/^Publish/}).click();
  await root.getByText('Someone published these pages after you opened them.',{exact:true}).waitFor();
  assert(await root.getByRole('textbox',{name:'Bio',exact:true}).inputValue()==='Pending unsaved edit','409 conflicts preserve the current draft');
  assert(await root.getByRole('button',{name:/^Publish/}).isDisabled(),'A conflict prevents repeated stale publication');
  await root.getByRole('button',{name:'Load latest',exact:true}).click();
  await root.getByRole('dialog').getByRole('button',{name:'Load latest',exact:true}).click();
  await root.getByRole('textbox',{name:'Bio',exact:true}).waitFor();
  await page.waitForFunction(()=>!document.querySelector('#hfBridge .hfb-banner-msg.is-warn'));
  assert(await root.getByRole('textbox',{name:'Bio',exact:true}).inputValue()!=='Pending unsaved edit','Loading latest explicitly resolves the version conflict');

  await root.getByRole('button',{name:'New page',exact:true}).click();
  const dialog=root.getByRole('dialog',{name:'Create a bridge page'});
  await dialog.getByRole('textbox',{name:'Display name',exact:true}).fill('Third creator');
  await dialog.getByRole('button',{name:'Create page',exact:true}).click();
  assert(await pages.getByRole('option').count()===3,'A new account page is created as a draft');
  await root.getByRole('button',{name:'Discard',exact:true}).click();
  await root.getByRole('dialog').getByRole('button',{name:'Discard changes',exact:true}).click();
  assert(await pages.getByRole('option').count()===2,'Discard removes unpublished pages and restores saved data');

  await page.setViewportSize({width:390,height:844});
  await root.getByRole('button',{name:'Preview',exact:true}).click();
  await root.getByRole('dialog',{name:'Page preview'}).waitFor();
  assert(await root.getByRole('dialog').locator('.hfb-phone').isVisible(),'Mobile preview opens in an accessible dialog');
  await page.screenshot({path:'output/bridge-editor/mobile-preview.png',fullPage:false});
  await page.keyboard.press('Escape');
  await tab('Links');
  await page.screenshot({path:'output/bridge-editor/mobile-links.png',fullPage:false});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),'Editor fits a 390px phone viewport without horizontal overflow');
  await root.getByRole('tab',{name:'Links',exact:true}).focus();
  await page.keyboard.press('ArrowRight');
  assert(await root.getByRole('tab',{name:'Style',exact:true}).getAttribute('aria-selected')==='true','Editor tabs support keyboard navigation');
  assert(errors.length===0,'No JavaScript exceptions occur through the editor flows');
  return {passed:checks.length,checks,screenshots:'output/bridge-editor/'};
}
