# test_refusals.py — お断りの記録の確認（python test_refusals.py）。一時ファイルのDBで動かす
import io, os, sys, tempfile
_tmp = tempfile.NamedTemporaryFile(suffix='.db', delete=False); _tmp.close()
os.environ['DATABASE_URL'] = 'sqlite:///' + _tmp.name.replace('\\', '/')
for k in ('APP_PASSWORD', 'MEAT_ADMIN_PASSWORD', 'ANTHROPIC_API_KEY'):
    os.environ.pop(k, None)
os.environ['NLBC_AUTO_LOOKUP'] = '0'
import app as appmod
import meat, refusals, refusal_db as rdb
from openpyxl import load_workbook

failures = 0
def check(cond, msg):
    global failures
    print(('OK   ' if cond else 'FAIL ') + msg)
    failures += not cond

DAY = '2027-01-08'   # 金曜日
refusals.work_date = lambda: DAY
appmod.duty_db.work_date = lambda now=None: DAY
from datetime import date
appmod.today_jst = lambda: date(2027, 1, 8)
c = appmod.app.test_client()
i = 0
def add(day=DAY, time='19:00', people=4, reason='full', rebooked='no', token=None):
    global i; i += 1
    return c.post('/refusals/add', json={'token': token or f'token-{i:04d}', 'date': day, 'time': time, 'people': people, 'reason': reason, 'rebooked': rebooked})

r = add(); a = r.get_json()['id']
check(r.status_code == 200 and rdb.day_summary(DAY)['people'] == 4, '1組4名を記録できる')
add(token='same-token'); add(token='same-token')
check(rdb.day_summary(DAY)['groups'] == 2, '2度押ししても1組だけ')
for bad in ({'people': 0}, {'people': 61}, {'people': None}, {'day': 'x'}, {'time': ''}, {'reason': 'x'}, {'rebooked': 'x'}, {'token': 'x'}):
    check(add(**bad).status_code == 400, f'おかしな値は断る {bad}')
c.post(f'/refusals/{a}/delete'); check(rdb.day_summary(DAY)['groups'] == 1, '取り消せる')
c.post(f'/refusals/{a}/restore'); check(rdb.day_summary(DAY)['groups'] == 2, '元に戻せる')
check(rdb.summary()['nights'] == 0, '閉店前の確認を押すまで集計に入らない')
check('今日のお断りを確定する（2組）' in c.get('/').get_data(as_text=True), '予約台帳に今日の組数と確認ボタンが出る')
c.post('/refusals/confirm', data={'back': 'home'}); c.post('/refusals/confirm')
s = rdb.summary(); check((s['nights'], s['low'], s['high']) == (1, 8, 8), '確認した日を1日と数える')
add(people=3, rebooked='unknown'); add(people=5, rebooked='yes'); add(people=6, time='12:00'); add(people=7, reason='parking'); add(day='2027-01-09', people=9)
s = rdb.summary(); check((s['low'], s['high']) == (8, 11), '別日予約・昼・駐車場・未確認の日は除き、不明は多めにだけ入る')
old = rdb.summary()
check(add(day='2027-01-06', time='12:00', people=3, reason='lunch').status_code == 200 and add(day='2027-01-05', people=6, reason='closed').status_code == 200, '平日ランチと定休日のお断りを記録できる')
add(people=9, reason='closed')   # 金曜が臨時休業だった場合
s = rdb.summary(); check((s['low'], s['high']) == (old['low'], old['high']), '平日ランチ・定休日は週末の夜の集計に入れない')
n = {r['label']: (r['groups'], r['people']) for r in s['reasons']}; check(n['平日ランチ'] == (1, 3) and n['定休日'] == (2, 15), '平日ランチ・定休日を別々に合計する')
check('1月5日のお断り 1組・6名' in c.get('/?date=2027-01-05').get_data(as_text=True), '定休日の予約画面にも件数が出る')
rdb.confirm_day('2027-01-06'); rdb.confirm_day('2027-01-10')
s = rdb.summary(); check(s['nights'] == 2 and s['low_avg'] == 4, 'お断り0組の週末も1日と数え、平日は週末に入れない')
c.post(f'/refusals/{a}/rebooked', json={'value': 'yes'}); check(rdb.summary()['low'] == 4, '後から別の日の予約に直せる')
h = c.get('/refusals/?month=2027-01').get_data(as_text=True); check('週末の夜1日あたり' in h and '合う卓なし' in h, '一覧と集計が出る')
meat.MEAT_ADMIN_PASSWORD = 'pw'
g = appmod.app.test_client(); h = g.get('/refusals/?month=2027-01').get_data(as_text=True)
check('週末の夜1日あたり' in h and '今日のお断り' in h, '管理者パスワードがなくても一覧と集計が見える')
h = g.get('/?date=2027-01-09').get_data(as_text=True)
check('1月9日のお断り 1組・9名' in h and '確定する' not in h, '別の日の予約画面にはその日の件数を出し、確定ボタンは出さない')
check('確定済み' in g.get('/').get_data(as_text=True), '確定した日は「確定済み」と出る')
meat.MEAT_ADMIN_PASSWORD = ''
check(c.get('/refusals/?month=zzz').status_code == 200, 'おかしな月でも画面は出る')
wb = load_workbook(io.BytesIO(c.get('/backup/xlsx').data)); check('お断り_記録' in wb.sheetnames and 'お断り_確認した日' in wb.sheetnames, 'バックアップに入る')
real = rdb.day_summary; rdb.day_summary = lambda d: 1 / 0
check(c.get('/').status_code == 200, '読み込みに失敗しても予約台帳は出る'); rdb.day_summary = real
from database import save_reservation
save_reservation({'date': DAY, 'time_slot': '19:00', 'name': '確認用', 'phone': '090', 'adults': 2, 'children_info': '[]', 'total_people': 2,
                  'duration_minutes': 120, 'private_room': 0, 'is_vip': 0, 'is_group': 0, 'assigned_tables': '[]'})
appmod.APP_PASSWORD = 'pw'
g = appmod.app.test_client()
check(set(g.get('/api/last-change').get_json()) == {'ts'}, 'ログインしていない相手には氏名・日時を返さない')
g.post('/login', data={'pw': 'pw'})
check(g.get('/api/last-change').get_json().get('last_name') == '確認用', 'ログイン中のタブレットには今までどおり返す')
appmod.APP_PASSWORD = ''
from database import engine
engine.dispose()
try: os.unlink(_tmp.name)
except OSError: pass
print('\n' + ('すべて成功' if not failures else f'{failures} 件失敗')); sys.exit(1 if failures else 0)
