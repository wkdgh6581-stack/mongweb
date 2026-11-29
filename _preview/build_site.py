# -*- coding: utf-8 -*-
"""공개 홈페이지를 정적 HTML 로 떠서 GitHub Pages 용 미리보기 폴더를 만든다.

홈페이지는 PHP(CI4)로 도는 프로그램이라 GitHub Pages 에 그대로 올릴 수 없다.
그래서 로컬 서버에서 각 화면의 HTML 을 받아 오고, 주소를 상대 경로로 바꿔
'눌러서 돌아다닐 수 있는' 화면 미리보기를 만든다.
문의 전송·관리자·게시판 같은 서버 기능은 동작하지 않는다.

    python -I _preview/build_site.py [서버주소]

로컬 서버가 떠 있어야 한다(기본 http://localhost:8080). 뜨는 동안만 .env 를
운영 모드로 바꿨다가 되돌린다 — 개발 모드면 디버그 도구가 화면에 섞여 들어온다.
"""
import os
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding='utf-8')

ROOT   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT    = os.path.join(ROOT, '_preview', 'dist', 'site')
SERVER = (sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:8080').rstrip('/')

# 화면 안에 박혀 나오는 주소(.env 의 app.baseURL). 서버 포트와 다를 수 있다.
BASE_URLS = ['http://localhost:8080', SERVER]

# 복사할 자산 폴더·파일 (관리자·편집기용 파일은 뺀다)
ASSET_DIRS  = ['assets', 'css', 'js', 'images']
ASSET_FILES = ['favicon.ico']
SKIP_ASSETS = {'admin.css', 'admin.js', 'editor.css', 'editor.js', 'editor-shell.css', 'editor-shell.js'}

# 미리보기라서 검색엔진에 잡히지 않게 하고, 폼 전송은 안내만 띄운다.
HEAD_ADD = '<meta name="robots" content="noindex, nofollow">\n'
BODY_ADD = """<script>
/* 정적 미리보기: 서버가 없어 폼 전송이 되지 않는다 */
document.addEventListener('submit', function (e) {
  e.preventDefault();
  e.stopImmediatePropagation();
  alert('미리보기 화면에서는 문의 전송이 동작하지 않습니다.');
}, true);
</script>
"""


def fetch(path):
    req = urllib.request.Request(SERVER + path, headers={'User-Agent': 'site-snapshot'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode('utf-8')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


def out_name(path):
    """주소 → 저장할 파일 경로.  /  → index.html,  /en/ → en/index.html,  /news/view/3 → news/view/3/index.html"""
    p = path.lstrip('/')
    if p == '' or p.endswith('/'):
        return p + 'index.html'
    if os.path.splitext(p)[1] == '':
        return p + '/index.html'
    return p


def prefix_for(name):
    return '../' * name.count('/')


def links_in(html, page_path):
    """화면 안에서 같은 사이트의 다른 화면으로 가는 주소를 모은다."""
    found = set()
    for m in re.finditer(r'<a\b[^>]*?\shref="([^"]*)"', html):
        href = m.group(1).split('#')[0].split('?')[0]
        if not href or re.match(r'^(mailto:|tel:|javascript:|data:)', href):
            continue
        for b in BASE_URLS:
            if href.startswith(b):
                href = href[len(b):] or '/'
                break
        if re.match(r'^(https?:)?//', href):
            continue
        path = urllib.parse.urljoin(page_path, href)
        if path.startswith('/admin') or path.startswith('/api'):
            continue
        ext = os.path.splitext(path)[1].lower()
        if ext in ('', '.html'):
            found.add(path)
    return found


def rewrite(html, name):
    """절대 주소를 상대 경로로 바꾸고, 서버가 필요한 동작을 막는다."""
    pre = prefix_for(name)
    for b in BASE_URLS:
        # 홈으로 가는 링크
        html = re.sub(r'(["\'])' + re.escape(b) + r'/?\1', lambda m: m.group(1) + pre + 'index.html' + m.group(1), html)
        # 그 밖의 주소(자산·다른 화면)
        html = html.replace(b + '/', pre)
    # 확장자 없는 화면 주소(예: news/view/3)는 폴더로 저장했으므로 그대로 열린다.
    html = re.sub(r'<form([^>]*?)\saction="[^"]*"', r'<form\1 action="#"', html)
    # 요청마다 새로 발급되는 CSRF 값은 미리보기에 필요 없다
    html = re.sub(r'<input type="hidden" name="csrf_test_name"[^>]*>', '', html)
    html = html.replace('</head>', HEAD_ADD + '</head>', 1)
    html = html.replace('</body>', BODY_ADD + '</body>', 1)
    return html


def save(name, text):
    full = os.path.join(OUT, name.replace('/', os.sep))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def set_env(mode):
    """CI4 는 요청마다 .env 를 읽는다. 뜨는 동안만 운영 모드로 바꾼다. 바꾸기 전 값을 돌려준다."""
    p = os.path.join(ROOT, '.env')
    s = open(p, encoding='utf-8').read()
    m = re.search(r'^CI_ENVIRONMENT = (.*)$', s, flags=re.M)
    if not m:
        raise SystemExit('.env 에 CI_ENVIRONMENT 줄이 없습니다.')
    s = re.sub(r'^CI_ENVIRONMENT = .*$', 'CI_ENVIRONMENT = ' + mode, s, flags=re.M)
    open(p, 'w', encoding='utf-8', newline='').write(s)
    return m.group(1).strip()


def main():
    before = set_env('production')   # 디버그 도구가 붙지 않도록
    try:
        build()
    finally:
        set_env(before)


def build():
    status, home = fetch('/')
    if status != 200:
        raise SystemExit('서버가 응답하지 않습니다: ' + SERVER)
    if 'debugbar' in home:
        raise SystemExit('디버그 도구가 화면에 섞여 있습니다. 서버 설정을 확인하세요.')

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)

    # 홈에서 시작해 링크를 따라가며 화면을 모은다
    queue, seen, pages = ['/'], {'/'}, []
    while queue:
        path = queue.pop(0)
        status, html = fetch(path)
        if status != 200:
            print('건너뜀(%d): %s' % (status, path))
            continue
        name = out_name(path)
        for nxt in sorted(links_in(html, path)):
            # /index.html 과 / 는 같은 화면이다
            key = '/' + out_name(nxt)
            if key not in seen and nxt not in seen:
                seen.update((nxt, key))
                queue.append(nxt)
        if name in [n for n, _ in pages]:
            continue
        pages.append((name, path))
        save(name, rewrite(html, name))
        print('만듦:', name)

    # 없는 주소용 화면. 어느 깊이에서 뜰지 몰라 자산 주소를 저장소 경로 기준 절대 주소로 둔다.
    status, html = fetch('/__not-found__.html')
    if status == 404:
        html = rewrite(html, '404.html')
        html = re.sub(r'((?:href|src)=")(?!https?:|//|#|mailto:|tel:|data:|/)', r'\1/mongweb/', html)
        save('404.html', html)
        print('만듦: 404.html')

    # 자산 복사
    for folder in ASSET_DIRS:
        src = os.path.join(ROOT, 'public', folder)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(OUT, folder),
                            ignore=lambda _d, names: [n for n in names if n in SKIP_ASSETS or n == '.gitignore'])
    for name in ASSET_FILES:
        src = os.path.join(ROOT, 'public', name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(OUT, name))
    # 밑줄로 시작하는 파일도 그대로 내보내도록 (Jekyll 처리 끔)
    open(os.path.join(OUT, '.nojekyll'), 'w').close()
    print('자산 복사 완료')

    # 점검: 남은 localhost 주소, 화면이 가리키는데 없는 파일
    left, missing = 0, set()
    for name, _ in pages:
        text = open(os.path.join(OUT, name.replace('/', os.sep)), encoding='utf-8').read()
        left += text.count('localhost')
        for m in re.finditer(r'(?:href|src)="([^"#?]+)', text):
            ref = m.group(1)
            if re.match(r'^(https?:|//|mailto:|tel:|data:|javascript:)', ref):
                continue
            target = os.path.normpath(os.path.join(OUT, os.path.dirname(name), ref))
            if os.path.isdir(target):
                target = os.path.join(target, 'index.html')
            if not os.path.exists(target):
                missing.add(name + ' → ' + ref)
    print('\n화면 %d개 · 남은 localhost 주소 %d개 · 없는 파일을 가리키는 링크 %d개' % (len(pages), left, len(missing)))
    for line in sorted(missing):
        print('  없음:', line)


if __name__ == '__main__':
    main()
