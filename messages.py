from datetime import timedelta
from html import escape

START_TEXT = (
    "<b>[영남대 공지봇] 사용법</b>\n"
    "1. 채팅창 왼쪽 아래 \"설정\" 버튼을 누릅니다.\n"
    "2. 알림 받을 게시판을 켭니다.\n"
    "3. 평일 09:00~17:50 사이 10분마다 새 공지를 확인해 알려 드립니다. /mode 로 하루 한 번 모아 받을 수도 있습니다.\n"
    "4. 알림의 \"이 공지 스크랩하기\" 버튼을 누르면 보관함에 저장됩니다. 보관함도 \"설정\" 버튼에서 볼 수 있습니다.\n\n"
    "명령어 목록은 /help 로 볼 수 있습니다."
)

HELP_TEXT = (
    "<b>[영남대 공지봇] 도움말</b>\n"
    "/start - 사용법 보기\n"
    "/help - 명령어 보기\n"
    "/mode - 알림 방식 변경\n"
    "/leave - 탈퇴(내 정보 삭제)\n\n"
    "알림 설정과 스크랩 보관함은 채팅창 왼쪽 아래 \"설정\" 버튼으로 엽니다."
)


# Appended to /help only for the admin; others never see admin commands.
ADMIN_HELP_TEXT = "\n\n<b>관리자</b>\n/status - 봇·서버 상태 확인"

NOT_SUBSCRIBED_REPLY = "먼저 채팅창 왼쪽 아래 \"설정\" 버튼에서 알림 받을 게시판을 골라 주세요."

MODE_NAMES = {"instant": "즉시 알림", "daily": "하루 한 번"}
MODE_KEYBOARD = {"inline_keyboard": [[{"text": name, "callback_data": f"mode:{key}"} for key, name in MODE_NAMES.items()]]}

LEAVE_KEYBOARD = {"inline_keyboard": [[
    {"text": "탈퇴하기", "callback_data": "leave:yes"},
    {"text": "취소", "callback_data": "leave:no"},
]]}
LEAVE_NOTHING_REPLY = "저장된 정보가 없습니다."
LEAVE_DONE_TEXT = (
    "<b>[영남대 공지봇] 탈퇴 완료</b>\n"
    "구독 설정과 스크랩을 삭제했습니다. 다시 이용하려면 채팅창 왼쪽 아래 \"설정\" 버튼에서 게시판을 고르세요."
)
LEAVE_CANCELED_TEXT = "<b>[영남대 공지봇] 탈퇴</b>\n탈퇴를 취소했습니다."


def format_leave_confirm(bookmark_count):
    return (
        "<b>[영남대 공지봇] 탈퇴</b>\n"
        f"구독 설정과 스크랩 {bookmark_count}건이 모두 삭제되고, 더 이상 알림이 가지 않습니다.\n"
        "삭제한 정보는 되돌릴 수 없습니다."
    )


DIGEST_CHUNK = 10  # notices per digest message; keeps each well under Telegram's 4096-character limit


def format_mode(mode):
    return (
        "<b>[영남대 공지봇] 알림 방식</b>\n"
        f"현재: {MODE_NAMES[mode]}\n\n"
        "즉시 알림: 새 공지가 올라오면 바로 보냅니다.\n"
        "하루 한 번: 평일 18:00에 그날 공지를 모아서 보냅니다."
    )


def format_digest(items, category_names):
    """Return (text, keyboard) messages for queued notices, grouped by board and numbered across messages."""
    order = {key: n for n, key in enumerate(category_names)}
    items = sorted(items, key=lambda i: order.get(i["category"], len(order)))  # stable: keeps queue order per board
    parts = [items[i:i + DIGEST_CHUNK] for i in range(0, len(items), DIGEST_CHUNK)]
    messages = []
    number = 0
    for index, part in enumerate(parts, 1):
        suffix = f" ({index}/{len(parts)})" if len(parts) > 1 else ""
        lines = [f"<b>[영남대 공지봇] 오늘의 공지 {len(items)}건{suffix}</b>"]
        buttons = []
        category = None
        for item in part:
            number += 1
            if item["category"] != category:
                category = item["category"]
                lines += ["", f"<b>{escape(category_names.get(category, category))}</b>"]
            lines.append(f"{number}. <a href='{escape(item['link'], quote=True)}'>{escape(item['title'])}</a>")
            buttons.append({"text": str(number), "callback_data": f"bm:{item['notice_id']}"})
        lines += ["", "스크랩하려면 아래 번호를 누르세요."]
        messages.append(("\n".join(lines), {"inline_keyboard": [buttons[i:i + 5] for i in range(0, len(buttons), 5)]}))
    return messages


UNKNOWN_REPLY ="지원하지 않는 명령어입니다. /help 를 보내 보세요."

STALE_AFTER =timedelta(minutes=20)  # two missed 10-minute crawl slots


def _in_crawl_window(now):
    return now.weekday() < 5 and 9 <= now.hour < 18


def _duration(delta):
    minutes = int(delta.total_seconds() // 60)
    days, rest = divmod(minutes, 24 * 60)
    text = f"{rest // 60}시간 {rest % 60}분"
    return f"{days}일 {text}" if days else text


def format_status(now, started_at, last_crawl, next_run, failing_names, counts, disk_free, mem_free):
    last_ref = last_crawl["time"] if last_crawl else started_at
    stale = _in_crawl_window(now) and now - last_ref > STALE_AFTER
    crawl_failed = bool(last_crawl) and not last_crawl["ok"]
    healthy = not (failing_names or crawl_failed or stale)

    if last_crawl is None:
        crawl_line = "아직 없음"
    elif last_crawl["ok"]:
        crawl_line = f"{last_crawl['time']:%m/%d %H:%M} 성공, 새 공지 {last_crawl['new']}건"
    else:
        crawl_line = f"{last_crawl['time']:%m/%d %H:%M} 실패: {escape(last_crawl['error'] or '')}"

    header = "정상" if healthy else "점검 필요"
    return "\n".join([
        f"<b>[영남대 공지봇] 상태: {header}</b>",
        f"확인 시각: {now:%H:%M:%S}",
        f"가동 시간: {_duration(now - started_at)}",
        f"마지막 수집: {crawl_line}" + (" (지연)" if stale else ""),
        f"다음 수집: {next_run:%m/%d %H:%M}",
        f"장애 게시판: {', '.join(escape(n) for n in failing_names) or '없음'}",
        f"구독자 {counts['subscribers']}명, 스크랩 {counts['bookmarks']}건",
        f"디스크 여유 {disk_free}, 메모리 여유 {mem_free}",
    ])


def format_notice_message(category_name, post):
    # Telegram parse_mode=HTML rejects the whole message on a stray "<" or "&", so escape crawled text.
    return (
        f"<b>🚨 [{escape(category_name)} 새 공지!]</b>\n\n"
        f"{escape(post['title'])}\n\n"
        f"👉 <a href='{escape(post['link'], quote=True)}'>공지 본문 바로가기</a>"
    )
