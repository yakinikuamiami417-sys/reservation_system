# refusals.py — お断りの記録（/refusals）。入力は誰でも、集計を見るのは管理者だけ
from datetime import date, timedelta

from flask import Blueprint, jsonify, redirect, render_template, request, url_for

import refusal_db as rdb
from duty_db import work_date
from meat import is_admin

bp = Blueprint('refusals', __name__, url_prefix='/refusals')


@bp.route('/')
def index():
    today = date.fromisoformat(work_date())
    try:
        y, m = map(int, request.args.get('month', '').split('-'))
        first = date(y, m, 1)
    except ValueError:
        first = today.replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return render_template('refusals.html', first=first, prev=(first - timedelta(days=1)).strftime('%Y-%m'),
                           next=nxt.strftime('%Y-%m'), rows=rdb.rows_between(first.isoformat(), nxt.isoformat()),
                           reasons=rdb.REASONS, rebooked=rdb.REBOOKED, today=today.isoformat(),
                           today_sum=rdb.day_summary(today.isoformat()),
                           summary=rdb.summary() if is_admin() else None)


@bp.route('/add', methods=['POST'])
def add():
    d = request.get_json(silent=True) or {}
    try:
        rid = rdb.add(d.get('token'), d.get('date'), d.get('time'), d.get('people'), d.get('reason'),
                      d.get('rebooked') or 'unknown')
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    return jsonify({'ok': True, 'id': rid})


@bp.route('/<int:rid>/delete', methods=['POST'])
def delete(rid):
    return jsonify({'ok': rdb.set_deleted(rid, True)})


@bp.route('/<int:rid>/restore', methods=['POST'])
def restore(rid):
    return jsonify({'ok': rdb.set_deleted(rid, False)})


@bp.route('/<int:rid>/rebooked', methods=['POST'])
def rebooked(rid):
    try:
        return jsonify({'ok': rdb.set_rebooked(rid, (request.get_json(silent=True) or {}).get('value'))})
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400


@bp.route('/confirm', methods=['POST'])
def confirm():
    """確認できるのは今日の分だけ（後からまとめて「0組」にしない）"""
    rdb.confirm_day(work_date())
    return redirect(url_for('index') if request.form.get('back') == 'home' else url_for('refusals.index'))
