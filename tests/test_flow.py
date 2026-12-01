"""기능 간 연동 확인: 근로자 신고 → 관리자 현황, 점검표 이상 → 알림, 확인 테스트 → 약한 단계,
개정 → 재이수 필요 → 미이수 목록, 승인 → 공개, 보고서 내려받기.  실행: py tests/test_flow.py"""
import http.cookiejar, json, os, subprocess, sys, tempfile, time, urllib.error, urllib.request

B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp(); port = 8897; U = f'http://127.0.0.1:{port}'
srv = subprocess.Popen([sys.executable, os.path.join(B, 'server.py')], env=dict(os.environ, PORT=str(port), DATA_DIR=tmp, ADMIN_PASSWORD='Test-pass-1', PYTHONUTF8='1'),
                       cwd=B, stdout=subprocess.DEVNULL)
n = 0
SIG = 'data:image/png;base64,iVBORw0KGgo='


def ok(c, m):
    global n
    n += 1
    if not c:
        print('FAIL', m); srv.kill(); sys.exit(1)


class S:
    def __init__(s):
        s.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def r(s, path, data=None, method=None):
        body = json.dumps(data).encode() if data is not None else None
        try:
            with s.op.open(urllib.request.Request(U + path, body, {'Content-Type': 'application/json'} if body else {}, method=method), timeout=120) as x:
                return x.status, x.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def j(s, path, data=None, method=None, want=200):
        c, b = s.r(path, data, method)
        ok(c == want, f'{method or ("POST" if data is not None else "GET")} {path} -> {c} {b[:200]}')
        return json.loads(b) if b[:1] in (b'{', b'[') else b


try:
    for _ in range(50):
        try:
            urllib.request.urlopen(U + '/', timeout=1); break
        except Exception:
            time.sleep(.2)
    a = S(); a.j('/api/login', dict(user='admin', password='Test-pass-1'))
    r = a.j('/api/users', dict(users=[dict(login='fw', name='근로자', dept='생산'), dict(login='fm', name='반장', role='manager')]))
    pw = {x['login']: x['password'] for x in r['created']}; ids = {x['login']: x['id'] for x in r['created']}
    w, m = S(), S()
    for s_, who, new in ((w, 'fw', 'Worker-pass-1'), (m, 'fm', 'Manager-pass-1')):
        s_.j('/api/login', dict(user=who, password=pw[who])); s_.j('/api/me/password', dict(old=pw[who], new=new)); s_.j('/api/login', dict(user=who, password=new))
    d0 = a.j('/api/dashboard')

    # 1) 근로자 위험요인 신고 → 관리자 현황 타일·목록
    w.j('/api/records', dict(kind='hazard', data=dict(title='개구부 덮개 없음', place='3층')))
    d1 = a.j('/api/dashboard'); ok(d1['hazards'] == d0['hazards'] + 1, 'hazard -> dashboard tile')
    ok(any(x['data']['title'] == '개구부 덮개 없음' and x['name'] == '근로자' for x in m.j('/api/records?kind=hazard')['rows']), 'hazard -> manager list')
    w.j('/api/dashboard', want=403)
    rid = a.j('/api/records?kind=hazard')['rows'][0]['id']
    m.j(f'/api/records/{rid}', dict(status='done', action='덮개 설치'), 'PUT'); ok(a.j('/api/dashboard')['hazards'] == d0['hazards'], 'hazard done -> tile clears')

    # 2) 점검표 이상 판정 → 알림 → 처리
    fid = a.j('/api/forms', dict(title='비계 점검', schema=[dict(label='난간 설치', type='check'), dict(label='풍속', type='number', max=10)]))['id']
    ok(not w.j(f'/api/forms/{fid}/submit', dict(values={'0': True, '1': 5}))['abnormal'], 'normal submit')
    ok(a.j('/api/dashboard')['alerts'] == d0['alerts'], 'normal -> no alert')
    bad = w.j(f'/api/forms/{fid}/submit', dict(values={'0': False, '1': 14}))['abnormal']; ok(len(bad) == 2, 'abnormal judged')
    ok(a.j('/api/dashboard')['alerts'] == d0['alerts'] + 1, 'abnormal -> alert tile')
    al = [x for x in m.j('/api/alerts')['rows'] if '비계 점검' in x['message']]; ok(al and '근로자' in al[0]['message'], 'alert message')
    m.j(f"/api/alerts/{al[0]['id']}/done", {}); ok(a.j('/api/dashboard')['alerts'] == d0['alerts'], 'alert done')
    c, b = a.r(f'/api/forms/{fid}/report.xlsx'); ok(c == 200 and b[:2] == b'PK', 'form xlsx')

    # 3) 매뉴얼 → 단계 연결 확인 테스트 → 약한 단계 → 재응시 이수
    mid = a.j('/api/manuals', dict(title='비계 해체', kind='doc'))['id']; v1 = a.j(f'/api/manuals/{mid}')['current_version']
    a.j(f'/api/versions/{v1}/steps', dict(steps=[dict(title='안전대 체결'), dict(title='위에서부터 해체')]), 'PUT')
    a.j(f'/api/manuals/{mid}/quiz', dict(quiz=[dict(question='안전대는?', options=['체결', '생략'], answer=0, step_ord=0),
                                               dict(question='해체 순서는?', options=['아래부터', '위부터'], answer=1, step_ord=1)]), 'PUT')
    a.j(f'/api/manuals/{mid}', dict(status='published'), 'PUT'); a.j(f'/api/manuals/{mid}/assign', dict(user_ids=[ids['fw']]))
    ok(any(x['id'] == mid for x in w.j('/api/my')['assigned']), 'assigned -> my list')
    qz = w.j(f'/api/manuals/{mid}')['quiz']; q0, q1 = qz[0]['id'], qz[1]['id']
    w.j(f'/api/versions/{v1}/progress', dict(pct=100))
    r1 = w.j(f'/api/manuals/{mid}/complete', dict(signature=SIG, answers={str(q0): 0, str(q1): 0}))
    ok(not r1['passed'] and r1['steps'] == {'0': 100, '1': 0}, f'weak step {r1}')
    ok(w.j(f'/api/manuals/{mid}/complete', dict(signature=SIG, answers={str(q0): 0, str(q1): 1}))['passed'], 'retake passes')
    rp = a.j(f'/api/manuals/{mid}/report'); ok(rp['done'] == 1 and rp['total'] == 1, f'manual report {rp}')

    # 4) 개정 → 기존 이수자 재이수 필요 → 미이수 목록·엑셀
    a.j(f'/api/manuals/{mid}/docversion', dict(reason='해체 순서 보강'))
    st = [x for x in w.j('/api/my')['assigned'] if x['id'] == mid][0]['st']; ok(st == 'outdated', f'revision -> outdated {st}')
    ok(any(x['name'] == '근로자' and x['title'] == '비계 해체' and x['st'] == '재이수 필요' for x in a.j('/api/unfinished')['rows']), 'outdated -> unfinished list')
    c, b = a.r('/api/unfinished.xlsx'); ok(c == 200 and b[:2] == b'PK', 'unfinished xlsx')

    # 5) 승인 요청 → 반장 승인 → 공개 → 근로자 목록
    aid = a.j('/api/manuals', dict(title='작업발판 설치', kind='doc', scope='생산'))['id']
    a.j(f'/api/manuals/{aid}/approval', dict(approver_ids=[ids['fm']]))
    ok(all(x['id'] != aid for x in w.j('/api/manuals')['manuals']), 'review hidden from worker')
    ap = m.j('/api/approvals')['rows'][0]; ok(m.j(f"/api/approvals/{ap['id']}", dict(ok=True))['published'], 'approve publishes')
    ok(any(x['id'] == aid for x in w.j('/api/manuals')['manuals']), 'published -> worker list')

    # 6) 보고서 내려받기·권한
    c, b = a.r('/api/report.pdf?from=2020-01-01&to=2030-12-31'); ok(c == 200 and b[:5] == b'%PDF-', f'report pdf {c}')
    c, b = a.r('/api/report.xlsx?from=2020-01-01&to=2030-12-31'); ok(c == 200 and b[:2] == b'PK', f'report xlsx {c}')
    c, b = a.r('/api/safety/report.xlsx'); ok(c == 200 and b[:2] == b'PK', f'safety xlsx {c}')
    ok(w.r('/api/report.pdf')[0] == 403 and w.r('/api/leads')[0] == 403 and S().r('/api/leads')[0] == 401, 'worker 403 / anon 401 (no forced logout)')
    print(f'PASS {n} checks')
finally:
    srv.kill()
