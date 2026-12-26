# refusal_db.py — 満席などでお断りした組の記録（お客様の名前・電話番号は持たない）
# 予約の表には触らない。テーブルはすべて refusal で始まる
from datetime import date, datetime, timedelta

from sqlalchemy import text

from database import engine, _IS_PG, _now

# lunch・closed は「営業していないため」。席の不足ではないので、週末の夜の集計には入れない
REASONS = {'full': '満席', 'table': '合う卓なし', 'parking': '駐車場', 'staff': '人手',
           'lunch': '平日ランチ', 'closed': '定休日', 'other': 'その他'}
REBOOKED = {'unknown': '分からない', 'yes': '別の日に予約', 'no': '予約なし'}
SEAT_REASONS = ('full', 'table')      # 増席で受けられる可能性がある理由
MAX_PEOPLE = 60
DINNER_FROM = '17:00'
WEEKEND = (4, 5, 6)                   # 金・土・日
NIGHTS_TO_JUDGE = 24                  # 週末の夜の記録がこれだけ集まるまで判断しない（8週間×3日）


def init_refusal_db():
    pk = 'id SERIAL PRIMARY KEY' if _IS_PG else 'id INTEGER PRIMARY KEY AUTOINCREMENT'
    with engine.begin() as con:
        con.execute(text(f"""CREATE TABLE IF NOT EXISTS refusals (
            {pk},
            token        TEXT    NOT NULL UNIQUE,
            wanted_date  TEXT    NOT NULL,
            wanted_time  TEXT    NOT NULL,
            people       INTEGER NOT NULL,
            reason       TEXT    NOT NULL,
            rebooked     TEXT    NOT NULL DEFAULT 'unknown',
            created_at   TEXT    NOT NULL,
            updated_at   TEXT    NOT NULL,
            deleted_at   TEXT
        )"""))
        con.execute(text("""CREATE TABLE IF NOT EXISTS refusal_days (
            day           TEXT PRIMARY KEY,
            confirmed_at  TEXT NOT NULL
        )"""))


def _day(v):
    try:
        return date.fromisoformat(str(v)).isoformat()
    except ValueError:
        raise ValueError('日付が正しくありません')


def add(token, wanted_date, wanted_time, people, reason, rebooked='unknown'):
    """1組を記録して id を返す。同じ token は1回だけ（2度押し・通信のやり直しで重ねない）"""
    token = str(token or '').strip()
    if not 8 <= len(token) <= 64:
        raise ValueError('画面を開き直してください')
    try:
        t = datetime.strptime(str(wanted_time), '%H:%M').strftime('%H:%M')
    except ValueError:
        raise ValueError('時刻を選んでください')
    try:
        n = int(people)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= MAX_PEOPLE:
        raise ValueError('人数を選んでください')
    if reason not in REASONS or rebooked not in REBOOKED:
        raise ValueError('理由を選んでください')
    with engine.begin() as con:
        con.execute(text("""
            INSERT INTO refusals (token, wanted_date, wanted_time, people, reason, rebooked, created_at, updated_at)
            VALUES (:k, :d, :t, :n, :r, :b, :now, :now) ON CONFLICT (token) DO NOTHING
        """), {'k': token, 'd': _day(wanted_date), 't': t, 'n': n, 'r': reason, 'b': rebooked, 'now': _now()})
        return con.execute(text('SELECT id FROM refusals WHERE token = :k'), {'k': token}).scalar()


def set_deleted(rid, deleted):
    with engine.begin() as con:
        return con.execute(text('UPDATE refusals SET deleted_at = :x, updated_at = :now WHERE id = :i'),
                           {'x': _now() if deleted else None, 'now': _now(), 'i': rid}).rowcount == 1


def set_rebooked(rid, value):
    if value not in REBOOKED:
        raise ValueError('選び直してください')
    with engine.begin() as con:
        return con.execute(text('UPDATE refusals SET rebooked = :v, updated_at = :now WHERE id = :i AND deleted_at IS NULL'),
                           {'v': value, 'now': _now(), 'i': rid}).rowcount == 1


def confirm_day(day):
    """閉店前の確認。お断りが0組の日も「記録した日」として数えるために必要"""
    with engine.begin() as con:
        con.execute(text('INSERT INTO refusal_days (day, confirmed_at) VALUES (:d, :t) ON CONFLICT (day) DO NOTHING'),
                    {'d': _day(day), 't': _now()})


def rows_between(start, end):
    """ご希望の日が start 以上 end 未満の記録（消したものは除く）"""
    with engine.begin() as con:
        return [dict(r) for r in con.execute(text("""
            SELECT * FROM refusals WHERE deleted_at IS NULL AND wanted_date >= :s AND wanted_date < :e
            ORDER BY wanted_date DESC, wanted_time DESC, id DESC
        """), {'s': start, 'e': end}).mappings()]


def confirmed_days():
    with engine.begin() as con:
        return set(con.execute(text('SELECT day FROM refusal_days')).scalars())


def day_summary(day):
    rows = [r for r in rows_between(day, day + '~')]
    return {'groups': len(rows), 'people': sum(r['people'] for r in rows), 'confirmed': day in confirmed_days()}


def summary():
    """記録を始めてからの集計。閉店前の確認をした日だけを数える。
    少なめ＝「予約なし」と分かっている人数だけ／多め＝「分からない」も含む"""
    days = confirmed_days()
    rows = rows_between('0000', '9999')
    nights = {d for d in days if date.fromisoformat(d).weekday() in WEEKEND}
    target = [r for r in rows if r['wanted_date'] in nights and r['wanted_time'] >= DINNER_FROM
              and r['reason'] in SEAT_REASONS and r['rebooked'] != 'yes']
    low = sum(r['people'] for r in target if r['rebooked'] == 'no')
    high = sum(r['people'] for r in target)
    n = len(nights)
    return {'days': len(days), 'nights': n, 'need_nights': NIGHTS_TO_JUDGE, 'low': low, 'high': high,
            'low_avg': low / n if n else None, 'high_avg': high / n if n else None,
            'reasons': [{'label': label, 'groups': sum(1 for r in rows if r['reason'] == k),
                         'people': sum(r['people'] for r in rows if r['reason'] == k)} for k, label in REASONS.items()]}
