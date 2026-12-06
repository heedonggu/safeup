"""AI 없이 도는 단위 확인: 빈 번역 거절 등.  실행: py tests/test_gaps.py"""
import os, sys, tempfile
os.environ['DATA_DIR'] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import product, extra  # noqa: E402
from db import one, x  # noqa: E402

mid = x("insert into manuals(title) values('t')"); vid = x('insert into versions(manual_id,no,state) values(?,1,"ready")', (mid,))
x("insert into subs(version_id,lang,ord,start,end,text,confirmed) values(?,'ko',0,0,1,'안전모',1)", (vid,))
x("insert into steps(version_id,ord,title,note) values(?,0,'보호구','턱끈')", (vid,))


def state(k):
    return one('select state from subjobs where version_id=? and lang=?', (vid, k))['state']


def n(t):
    return one(f'select count(*) n from {t} where version_id=? and lang="en"', (vid,))['n']


product.ollama = extra.ollama = lambda p: ''
product.trans_job(vid, 'en'); assert state('en') == 'failed' and n('subs') == 0, 'empty subtitle translation rejected'
extra.steps_trans_job(vid, 'en'); assert state('steps-en') == 'failed' and n('step_i18n') == 0, 'empty step translation rejected'
product.ollama = extra.ollama = lambda p: 'Hello'
product.trans_job(vid, 'en'); assert state('en') == 'done' and n('subs') == 1
extra.steps_trans_job(vid, 'en'); assert state('steps-en') == 'done' and n('step_i18n') == 1
# 자동 번역을 다시 돌리면 덮기 전 자막이 이력에 남는다
product.ollama = lambda p: 'Hi'
product.trans_job(vid, 'en'); rev = one("select id from revisions where version_id=? and kind='subs:en'", (vid,)); assert rev, 'translate snapshot'


class C:
    u = {'id': None, 'role': 'admin', 'perms': ''}
    d = {}

    def log(*a):
        pass


# 자막 이력을 되돌리면 그 언어 음성은 낡음 처리
x("insert into narrations(version_id,lang,file,stale) values(?,'en','a.m4a',0)", (vid,))
extra.restore(C(), rev['id'])
assert one("select text from subs where version_id=? and lang='en'", (vid,))['text'] == 'Hello', 'restore subs'
assert one("select stale from narrations where version_id=? and lang='en'", (vid,))['stale'] == 1, 'restore marks narration stale'
# 퀴즈 덮어쓰기도 이력, 되돌리기 가능
x('update manuals set current_version=? where id=?', (vid, mid))
x("insert into quiz(manual_id,ord,question,options,answer) values(?,0,'첫 문제','[\"가\",\"나\"]',0)", (mid,))
C.d = {'quiz': [{'question': '바뀐 문제', 'options': ['가', '나'], 'answer': 1}]}; product.quiz_put(C(), mid)
qr = one("select id from revisions where version_id=? and kind='quiz'", (vid,)); assert qr, 'quiz snapshot'
extra.restore(C(), qr['id']); assert one('select question from quiz where manual_id=?', (mid,))['question'] == '첫 문제', 'quiz restore'
# 내보낸 영상에 원은 원으로, 화살표는 선으로 그려진다(사각형이 아니다)
import shutil, subprocess  # noqa: E402
if extra.FONT and shutil.which('ffmpeg'):
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'sample.mp4'), os.path.join(product.VIDEOS, 's.mp4'))
    ev = x("insert into versions(manual_id,no,state,file) values(?,2,'ready','s.mp4')", (mid,))
    for k, gx, gy, col in (('circle', .1, .1, '#ff0000'), ('arrow', .6, .6, '#00ff00')):
        x('insert into annotations(version_id,start,end,kind,x,y,w,h,color,text) values(?,0,100,?,?,?,.3,.3,?,"")', (ev, k, gx, gy, col))
    extra.export_job(ev, 'ko'); assert one("select state from subjobs where version_id=? and lang='export-ko'", (ev,))['state'] == 'done', 'export'
    out = os.path.join(product.VIDEOS, one('select file from exports where version_id=?', (ev,))['file'])
    W, H = 320, 180
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '0.5', '-i', out, '-frames:v', '1', '-vf', f'scale={W}:{H}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout

    def px(fx, fy):
        o = (int(fy * H) * W + int(fx * W)) * 3; return raw[o:o + 3]
    r, g, b = px(.1, .25)  # 원의 왼쪽 가장자리
    assert r > 180 and g < 90 and b < 90, ('circle ring', r, g, b)
    r, g, b = px(.11, .11)  # 사각형이면 칠해졌을 모서리
    assert not (r > 180 and g < 90 and b < 90), ('circle corner should be empty', r, g, b)
    r, g, b = px(.75, .75)  # 화살표 대각선 중간
    assert g > 180 and r < 90 and b < 90, ('arrow line', r, g, b)

    def dur(f):
        return float(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=duration', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.strip())
    assert abs(dur(out) - dur(os.path.join(product.VIDEOS, 's.mp4'))) < 0.2, 'export keeps full length'
else:
    print('skip export check (no font/ffmpeg)')
print('PASS gaps')
