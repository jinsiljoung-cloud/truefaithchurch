"""새 설교가 올라오면 검색용 정보, 말씀 목록, sitemap.xml, rss.xml을 자동으로 맞춘다.
사용: python seo_update.py            파일 갱신
      python seo_update.py notify     배포를 기다렸다가 네이버(IndexNow)에 새 주소 알림
"""
import datetime, email.utils, glob, html, json, os, re, sys, time, urllib.error, urllib.request

BASE = 'https://truefaithchurch.co.kr/'
SENT = '.github/indexnow-sent.txt'
MENU = {
 'worship.html': ('10분 온라인 예배 드리기 | 바른믿음교회', '언제 어디서든 딱 10분, 바른믿음교회 온라인 예배를 드리세요. 찬양·기도·말씀·신앙고백·축도까지 스마트폰으로 함께합니다.'),
 'sermons.html': ('말씀 목록 — 주일·수요 예배 설교 | 바른믿음교회', '바른믿음교회 주일 아침·수요 저녁 예배 설교 모음입니다. 글로 읽고 음성으로 들으며 매주 새로운 말씀을 만나보세요.'),
}

def read(f): return open(f, encoding='utf-8', newline='').read()
def write(f, t):
    if os.path.exists(f) and read(f) == t: return
    open(f, 'w', encoding='utf-8', newline='').write(t); print('갱신:', f)
def text(s): return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()
def attr(s): return html.escape(s, quote=True)
def cut(s, n=115): return s if len(s) <= n else s[:n - 1].rsplit(' ', 1)[0] + '…'
def first(pats, s):
    for p in pats:
        m = re.search(p, s, re.S)
        if m and text(m[1]): return text(m[1])
    return ''
def canonical(t):
    m = re.search(r'<link[^>]*rel="canonical"[^>]*href="([^"]+)"', t); return m[1] if m else ''

def sermon(f):
    t = read(f)
    b = re.sub(r'<(script|style).*?</\1>', '', t[t.find('<body'):], flags=re.S)
    plain = text(b)
    d = re.search(r'(20\d\d)\s*[년.·-]\s*(\d{1,2})\s*[월.·-]\s*(\d{1,2})', plain)
    date = datetime.date(int(d[1]), int(d[2]), int(d[3])).isoformat()
    end = r'(.*?)</(?:div|p|blockquote|cite)>'
    s = dict(file=f, html=t, date=date, h1=first([r'<h1[^>]*>(.*?)</h1>'], b),
        sub=first([r'class="[^"]*subtitle[^"]*"[^>]*>' + end], b),
        verse=first([r'class="(?:hero-verse-text|hero-verse|verse-text)"[^>]*>' + end, r'<blockquote[^>]*>' + end], b).strip('"“” '),
        ref=first([r'class="(?:hero-verse-ref|hero-ref|verse-ref)"[^>]*>' + end, r'<cite[^>]*>' + end], b).strip('— '),
        desc=html.unescape(m[1]) if (m := re.search(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', t)) else '')
    if not s['h1']: raise ValueError('제목(h1)을 찾지 못함')
    s['wed'] = '수요' in plain[:400]
    s['day'] = '수요 저녁' if s['wed'] else '주일 아침'
    return s

def seo_head(t, title, desc, url, kind, ld=None):
    t = re.sub(r'\s*<meta[^>]*name="(?:description|robots|twitter:card)"[^>]*>|\s*<meta[^>]*property="og:[^>]*>', '', t)
    t = re.sub(r'<title>.*?</title>', lambda m: '<title>' + html.escape(title, quote=False) + '</title>', t, count=1, flags=re.S)
    b = f'''
<!-- SEO -->
<meta name="description" content="{attr(desc)}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{url}">
<meta property="og:type" content="{kind}">
<meta property="og:site_name" content="바른믿음교회">
<meta property="og:locale" content="ko_KR">
<meta property="og:title" content="{attr(title)}">
<meta property="og:description" content="{attr(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}og-image.jpg">
<meta name="twitter:card" content="summary_large_image">'''
    if ld: b += '\n<script type="application/ld+json">\n' + json.dumps(ld, ensure_ascii=False, indent=1).replace('</', '<\\/') + '\n</script>'
    return t.replace('</title>', '</title>' + b, 1)

def card(s):
    n = s['file'][7:-5]; icon, badge, kind = ('🌙', 'badge-wed', 'wednesday') if s['wed'] else ('☀️', 'badge-sun', 'sunday')
    y, m, d = s['date'].split('-'); q = lambda x: html.escape(x, quote=False)
    verse = f'"{q(s["verse"])}" — {q(s["ref"])}' if s['verse'] else q(s['ref'])
    return f'''
    <!-- sermon-{n}: {s['day']} {y}.{m}.{d} (자동 추가) -->
    <div class="sermon-card {kind}" data-type="{kind}">
      <div class="sc-left">
        <div class="sc-badges"><span class="sc-badge {badge}">{icon} {s['day']}</span><span class="sc-date">{y} · {m} · {d}</span></div>
        <div class="sc-title">{q(s['h1'])}</div>
        <div class="sc-verse">{verse}</div>
        <div class="sc-summary">{q(s['sub'] or s['desc'])}</div>
        <a href="/{s['file']}" class="sc-read-btn">말씀 읽기 →</a>
      </div>
      <div class="sc-right"><div class="sc-icon">{icon}</div><div class="sc-num">{n}</div><div class="sc-schedule">{s['day']}</div></div>
    </div>
'''

def update():
    items, bad = [], []
    lst = read('sermons.html')
    summary = {}
    for c in re.findall(r'<div class="sermon-card.*?sc-read-btn', lst, re.S):
        u, x = re.search(r'href="/(sermon-[^"]+)"', c), re.search(r'sc-summary">(.*?)</div>', c, re.S)
        if u and x: summary[u[1]] = text(x[1])
    for f in sorted(glob.glob('sermon-*.html')):
        try: s = sermon(f)
        except Exception as e: bad.append(f'{f}: {e}'); continue
        t, url = s['html'], BASE + f
        if not canonical(t):
            old = re.sub(r'^True Faith Church\s*—\s*|\s*[—|]\s*바른믿음교회$', '', first([r'<title>(.*?)</title>'], t)) or s['h1']
            has_ref = s['ref'] and s['ref'].split()[0] not in old
            title = old + (f" ({s['ref']})" if has_ref else '') + ' | 바른믿음교회'
            s['desc'] = s['desc'] or cut(f"{s['ref']} 말씀. {summary.get(f) or s['sub'] or s['h1']} — {s['day']} 예배")
            t = seo_head(t, title, s['desc'], url, 'article', {"@context": "https://schema.org", "@type": "Article",
                "headline": s['h1'], "description": s['desc'], "datePublished": s['date'], "inLanguage": "ko",
                "image": BASE + 'og-image.jpg', "mainEntityOfPage": url,
                "author": {"@type": "Person", "name": "Daniel Joung", "url": BASE + 'about.html'},
                "publisher": {"@type": "Organization", "name": "바른믿음교회", "url": BASE}})
            t = re.sub(r'(<audio[^>]*)preload="auto"', r'\1preload="metadata"', t)
            write(f, t)
        if canonical(t) == url: items.append(s)      # 다른 글의 사본은 제외
    if not items: sys.exit('설교를 하나도 읽지 못해 중단합니다')
    items.sort(key=lambda s: (s['date'], s['file']), reverse=True)

    missing = [s for s in items if '/' + s['file'] not in lst]
    grid = re.search(r'<div class="sermons-grid" id="sermonsGrid">', lst)
    if missing and grid:
        lst = lst[:grid.end()] + ''.join(card(s) for s in missing) + lst[grid.end():]
        write('sermons.html', lst)
        print('목록에 추가:', ', '.join(s['file'] for s in missing))
    for f, (a, b) in MENU.items():
        t = read(f)
        if not canonical(t): write(f, seo_head(t, a, b, BASE + f, 'website'))

    prev = dict(re.findall(r'<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>', read('sitemap.xml'))) if os.path.exists('sitemap.xml') else {}
    top, today = items[0]['date'], datetime.date.today().isoformat()
    urls = [('', top), ('worship.html', top), ('sermons.html', top)]
    urls += [(f, prev.get(BASE + f, today)) for f in ('praise.html', 'community.html', 'about.html', 'sermon.html') if os.path.exists(f)]
    urls += [(s['file'], s['date']) for s in items]
    write('sitemap.xml', '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + ''.join(f'  <url><loc>{BASE}{u}</loc><lastmod>{d}</lastmod></url>\n' for u, d in urls) + '</urlset>\n')
    rfc = lambda d: email.utils.format_datetime(datetime.datetime.fromisoformat(d + 'T11:00:00+09:00'))
    write('rss.xml', '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>\n<title>바른믿음교회 말씀</title>\n<link>' + BASE
        + '</link>\n<description>바른믿음교회 주일·수요 예배 말씀</description>\n<language>ko</language>\n'
        + ''.join(f"<item><title>{html.escape(s['h1'])}</title><link>{BASE}{s['file']}</link><guid>{BASE}{s['file']}</guid><pubDate>{rfc(s['date'])}</pubDate><description>{html.escape(s['desc'])}</description></item>\n" for s in items[:50])
        + '</channel></rss>\n')
    print(f'설교 {len(items)}편, 주소 {len(urls)}개')
    for b in bad: print(f'::warning::건너뜀 {b}')

def get(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'truefaith-seo', 'Cache-Control': 'no-cache'}), timeout=30) as r: return r.read().decode('utf-8', 'replace')
    except (urllib.error.URLError, TimeoutError): return ''

def notify():
    key = next(f[:-4] for f in glob.glob('*.txt') if re.fullmatch(r'[0-9a-f]{32}\.txt', f))
    sent = set(read(SENT).split()) if os.path.exists(SENT) else set()
    new = [u for u in re.findall(r'<loc>([^<]+)</loc>', read('sitemap.xml')) if u not in sent]
    if not new: print('새 주소 없음'); return
    for _ in range(60):                              # 배포가 끝날 때까지 최대 30분
        if get(BASE + key + '.txt').strip() == key and all(u in get(BASE + 'sitemap.xml') for u in new[-1:]) and get(new[-1]): break
        time.sleep(30)
    else: sys.exit('홈페이지 배포를 확인하지 못했습니다. 다음 실행 때 다시 알립니다.')
    urls = list(dict.fromkeys(new + [BASE, BASE + 'sermons.html']))
    body = json.dumps({'host': 'truefaithchurch.co.kr', 'key': key, 'keyLocation': BASE + key + '.txt', 'urlList': urls}).encode()
    ok = {}
    for name, ep in (('네이버', 'https://searchadvisor.naver.com/indexnow'), ('Bing', 'https://api.indexnow.org/indexnow')):
        try:
            with urllib.request.urlopen(urllib.request.Request(ep, body, {'Content-Type': 'application/json; charset=utf-8'}), timeout=60) as r: code = r.status
        except urllib.error.HTTPError as e: code = f'{e.code} {e.read()[:200]!r}'
        except (urllib.error.URLError, TimeoutError) as e: code = str(e)
        ok[name] = code in (200, 202); print(f'{name}: {code} ({len(urls)}개)')
    if not ok['네이버']: sys.exit('네이버 알림 실패. 다음 실행 때 다시 알립니다.')
    write(SENT, '\n'.join(sorted(sent | set(new))) + '\n')

if __name__ == '__main__': notify() if sys.argv[1:] == ['notify'] else update()
