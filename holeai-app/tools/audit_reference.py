"""Read every captured HTML page; preserve a searchable settings inventory."""
from pathlib import Path
from html.parser import HTMLParser
import json, hashlib, re

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT.parent / 'output/playwright/whalechat-demo-2026-10-10'

class ReadDOM(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ignore = 0
        self.text = []
        self.controls = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('script', 'style'):
            self.ignore += 1
        if tag in ('input','select','textarea') or attrs.get('role') in ('switch','slider','radio'):
            self.controls.append({'tag':tag, **attrs})
    def handle_endtag(self, tag):
        if tag in ('script','style'):
            self.ignore = max(0, self.ignore - 1)
    def handle_data(self, data):
        if not self.ignore and data.strip():
            self.text.append(data.strip())

def run():
    pages = []
    settings = []
    for file in sorted((REF / 'snapshots').glob('*.html')):
        raw = file.read_bytes()
        dom = ReadDOM()
        dom.feed(raw.decode('utf-8'))
        entry = {'file':str(file.relative_to(REF)).replace('\\','/'),
                 'sha256':hashlib.sha256(raw).hexdigest(), 'bytes':len(raw),
                 'controls':dom.controls}
        pages.append(entry)
        name = file.stem
        if (re.match(r'(010|02[0-8]|04[0-9]|06[0-9]|08[0-6])-', name)
            or re.match(r'other-(script|agency|employee)', name)):
            captured = REF / 'data' / (name + '.json')
            paired_text = REF / 'data' / (name + '.txt')
            text = json.loads(captured.read_text('utf-8-sig')).get('text','') if captured.exists() else (paired_text.read_text('utf-8-sig') if paired_text.exists() else '\n'.join(dom.text))
            controls_json = REF / 'data' / (name + '-controls.json')
            controls = json.loads(controls_json.read_text('utf-8-sig')) if controls_json.exists() else []
            settings.append({**entry, 'name':name,'text':text,
                'pairedControls':[c for c in controls if c.get('tag') in ('INPUT','SELECT','TEXTAREA') or c.get('role') in ('switch','slider')]})
    (ROOT / 'docs').mkdir(parents=True, exist_ok=True)
    out = {'source':str(REF),'htmlPagesRead':len(pages),'settingsStatesRead':len(settings),
           'note':'Public frontend evidence only; no production server algorithm is disclosed.',
           'pages':pages,'settings':settings}
    (ROOT / 'docs/reference-inventory.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),'utf-8')
    print(json.dumps({'htmlPagesRead':len(pages),'settingsStatesRead':len(settings),
        'settingsNames':[s['name'] for s in settings]},indent=2))

if __name__ == '__main__':
    run()
