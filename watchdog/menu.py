# -*- coding: utf-8 -*-
"""Finder entry point. Reuse all validation and commands from setup_guard."""
from __future__ import print_function
import os
import subprocess
import sys


class Cancelled(Exception):
    pass


def dialog(kind, message, *options):
    program = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'menu.applescript')
    reply = subprocess.check_output(['/usr/bin/osascript', program, kind, message]+list(options))
    answer = reply.strip().decode('utf-8')
    if not answer:
        raise Cancelled()
    return answer.encode('utf-8') if sys.version_info[0] == 2 else answer


def clock(minutes):
    return '%02d:%02d' % divmod(minutes, 60)


def schedule(config):
    return '%s %s %s' % (clock(config['start']), clock(config['end']),
                          ''.join(str(n) for n in config['days']))


def summary(config):
    return '台%d　%s〜%s　曜日 %s' % (config['panel'], clock(config['start']),
                                  clock(config['end']), schedule(config).split()[2])


def choose_config(setup, saved):
    if saved:
        number = saved['panel']
        choice = dialog('choose', 'このMacの台番号', '台%d のまま' % number, '別の台番号を選ぶ')
        if choice == '2':
            number = None
    else:
        number = None
    if not number:
        number = int(dialog('choose', '客席から見て左端が台1です。', '台1（サーバ兼用）',
                            '台2', '台3', '台4', '台5', '台6'))
    presets = [('%s 20:30 12345' % start) for start in
               (('11:25','09:25') if number == 1 else ('11:30','09:30'))]
    labels = ['平日　'+s[:5]+'〜20:30' for s in presets]
    if saved:
        presets.insert(0, schedule(saved))
        labels.insert(0, '保存済み　'+schedule(saved))
    index = int(dialog('choose', '台%d　自動復旧を許可する時間帯を選びます。' % number,
                       *(labels+['曜日・時間を指定']))) - 1
    if index < len(presets):
        return setup.settings(str(number), *presets[index].split())
    default = presets[0]
    while True:
        value = dialog('input', '台%d　監視の開始・終了・曜日を空白で区切ります。\n月曜1〜日曜7。平日は12345、毎日は1234567。\n実際の展示時間に合わせてください。' % number, default)
        parts = value.split()
        try:
            if len(parts) == 3:
                return setup.settings(str(number), *parts)
        except ValueError:
            pass
        dialog('info', '入力例　11:30 20:30 12345\n同じ日の6分以上の時間帯を指定してください。')


def run(setup):
    path = os.path.join(setup.DEST, 'settings.json')
    installed = os.path.isfile(setup.PLIST)
    paused = os.path.isfile(os.path.join(setup.DEST, 'disabled'))
    saved = None
    if os.path.isfile(path):
        try:
            saved = setup.guard.read_json(path)
            summary(saved)
        except (ValueError, TypeError, KeyError):
            saved = None
    status = '登録あり' if installed else '未登録'
    if paused:
        status += '・保守中'
    if saved:
        status += '\n保存済み　'+summary(saved)
    available = [('install','設置・設定変更'), ('check','状態を確認')]
    if installed:
        available.extend([('resume','監視を再開') if paused else ('pause','監視を一時停止'),
                          ('uninstall','番犬の登録を解除'),
                          ('permission','Chrome操作権限の確認・取得')])
    selected = dialog('choose', status, *[label for _,label in available])
    action, label = available[int(selected)-1]
    prompt = 'Chromeを開いた状態で進めてください。操作の許可を求められたら「OK」を選びます。最大90秒かかります。'
    if action == 'permission':
        dialog('confirm', prompt, '確認する')
        dialog('info', setup.permission_message())
    elif action == 'install':
        config = choose_config(setup, saved)
        note = '\n保守中のため、設置後に「監視を再開」を選んでください。' if paused else ''
        dialog('confirm', summary(config)+'\n'+config['url']+
               '\n心拍途絶時は展示用Chromeの全ウィンドウを閉じて再起動することがあります。'+note+'\n'+prompt, '設置する')
        setup.install(config)
        permission = setup.permission_message()
        setup.check()
        dialog('info', '設置と登録を確認しました。\n'+summary(config)+note+'\n'+permission+
               '\n約30秒後、リモコンの稼働状況を確認してください。')
    elif action == 'check':
        if not installed:
            dialog('info', 'このMacには番犬が登録されていません。\n「設置・設定変更」から開始できます。')
            return
        result = setup.check()
        dialog('info', summary(saved)+'\n'+result)
    else:
        detail = {'pause':'保守中は新しい復旧処理を開始しません。',
                  'resume':'指定時間帯の自動復旧を再開します。',
                  'uninstall':'このMacの番犬の登録だけを外します。\n同期サーバ、Chrome、設定とログは残ります。'}
        dialog('confirm', status+'\n'+detail[action], label)
        setup.main([action])
        dialog('info', '完了　'+label)


def open_menu(setup):
    try:
        run(setup)
    except Cancelled:
        return
    except (IOError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        dialog('info', '処理を完了できませんでした。\n'+str(e))
        raise
