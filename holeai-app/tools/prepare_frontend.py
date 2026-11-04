"""Create HoleAI local copies. Original evidence is never edited."""
from pathlib import Path
import hashlib, json, re, shutil

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT.parent / 'output/playwright/whalechat-demo-2026-10-10'
PUBLIC = ROOT / 'public'

def branded(text):
    return re.sub(r'(?<![A-Za-z])Whale\s?Chat(?![A-Za-z.])', 'HoleAI', text, flags=re.I)

def saved_screen(text):
    # A captured screen must retain its captured state rather than boot another SPA.
    text=re.sub(r'<script\b[^>]*>[\s\S]*?</script\s*>', '', text, flags=re.I)
    text=re.sub(r'<link\b[^>]*(?:fonts\.googleapis\.com|fonts\.gstatic\.com)[^>]*>', '', text, flags=re.I)
    text=re.sub(r'https://(?:www\.)?trywhalechat\.com/(?=(?:demo-app/assets|art|fonts|_next)/)', '/', text)
    text=re.sub(r'((?:src|href)\s*=\s*[\"\'])\./assets/', r'\1/demo-app/assets/', text)
    return text

def main():
    PUBLIC.mkdir(exist_ok=True)
    source_hashes=[]
    for file in (REF / 'offline').rglob('*'):
        if not file.is_file() or file.suffix.lower() not in ('.html','.js','.css','.svg','.png','.jpg','.jpeg','.webp','.avif','.woff','.woff2','.ico'):
            continue
        target = PUBLIC / file.relative_to(REF / 'offline')
        target.parent.mkdir(parents=True,exist_ok=True)
        raw=file.read_bytes()
        source_hashes.append({'source':str(file.relative_to(REF)).replace('\\','/'),'sha256':hashlib.sha256(raw).hexdigest()})
        if file.suffix in ('.html','.js','.css','.svg'):
            text=branded(raw.decode('utf-8'))
            if file.relative_to(REF/'offline').as_posix()=='demo-app/assets/index-DjzBP_OQ.js':
                text=text.replace('"Never admits to being an AI or a bot"','"Identifies AI assistance honestly when asked"')
                text=text.replace('messages.",soon:!0}', 'messages.",soon:!1}')
                text=text.replace('Saved now, used later. The engine stores list settings today and starts applying them in a later release. Until then every fan gets the page settings.','Saved list settings apply to HoleAI drafts immediately. If a fan belongs to several customized lists, the first matching list in the saved order applies.')
                text=text.replace('"Rolling out"','"Local rules"')
            if file.suffix=='.html':
                text=re.sub(r'<script[^>]+offline-guard[^>]*></script>','',text)
                if file.relative_to(REF/'offline').as_posix()=='demo-app/index.html':
                    text=text.replace('<head>','<head><link rel="icon" href="/holeai-mark.svg"><script src="/holeai-bridge.js"></script>')
            target.write_text(text,encoding='utf-8')
        else:
            target.write_bytes(raw)
    html_manifest=[]
    for folder in ('snapshots','html'):
        for file in (REF/folder).rglob('*'):
            if not file.is_file() or file.suffix not in ('.html','.css'):
                continue
            target=PUBLIC/'reference'/file.relative_to(REF)
            target.parent.mkdir(parents=True,exist_ok=True)
            text=branded(file.read_text('utf-8'))
            if file.suffix=='.html':text=saved_screen(text)
            target.write_text(text,encoding='utf-8')
            if file.suffix=='.html':
                html_manifest.append({'source':str(file.relative_to(REF)).replace('\\','/'),'copy':str(target.relative_to(PUBLIC)).replace('\\','/'),'sourceSha256':hashlib.sha256(file.read_bytes()).hexdigest()})
    # Frozen pages already use local /source assets; mirror those resources as well.
    for file in (REF/'source').rglob('*'):
        if file.is_file() and file.suffix.lower() not in ('.html','.js'):
            target=PUBLIC/'reference'/'source'/file.relative_to(REF/'source')
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(file,target)
    rows=''.join(f'<li><a href="/{r["copy"]}">{r["source"]}</a></li>' for r in html_manifest)
    (PUBLIC/'reference/index.html').write_text('<!doctype html><html><head><meta charset="utf-8"><title>HoleAI HTML library</title><style>body{background:#121217;color:#ddd;font:15px system-ui;padding:32px}a{color:#b69aff}li{margin:9px}h1{color:white}</style></head><body><h1>HoleAI HTML library</h1><p>All captured HTML retained as branded local copies. Original evidence is preserved separately.</p><ul>'+rows+'</ul></body></html>',encoding='utf-8')
    (ROOT/'docs/frontend-provenance.json').write_text(json.dumps({'originalEvidence':str(REF),'runtimeSources':source_hashes,'htmlCopies':html_manifest},indent=2),encoding='utf-8')
    print(json.dumps({'runtimeFiles':len(source_hashes),'htmlCopies':len(html_manifest),'originalEvidenceModified':False}))

if __name__=='__main__': main()
