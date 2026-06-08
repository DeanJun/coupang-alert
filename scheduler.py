"""발송 스케줄러: 랜덤 간격 + 시간대 가중치 + 일일 상한"""
import asyncio
import logging
import random
import time
from datetime import datetime

import httpx

import config
import db

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

TELEGRAM_API = f"https://api.telegram.org/bot{config.BOT_TOKEN}"


async def send_telegram(text: str, chat_id: int):
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{TELEGRAM_API}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
            timeout=10,
        )
        resp.raise_for_status()


def format_price(price: int) -> str:
    return f"{price:,}"


GROUP_TITLES = {
    "goldbox":         "🎁 선착순 골드박스!",
    "fashion":         "👗 패션 핫딜!",
    "rocket-fresh":    "🥬 로켓프레시 특가!",
    "most-conversion": "⭐ 검증된 베스트 상품!",
    "most-discounted": "🔥 역대급 할인!",
    "most-sold":       "📦 지금 가장 많이 팔리는 상품!",
}


def build_message(title, origin_price, sales_price, discount_rate, short_link, group=None) -> str:
    header = GROUP_TITLES.get(group, "")
    header_line = f"{header}\n" if header else ""
    return (
        f"{header_line}{title}\n"
        f"🔥 {discount_rate}% 할인 🔥\n"
        f"💰 {format_price(origin_price)}원 ▶ {format_price(sales_price)}원\n\n"
        f"👉 {short_link}\n\n"
        "ㆍ카드 할인·쿠폰 적용가 기준입니다.\n"
        "ㆍ가격은 실시간 변동될 수 있습니다.\n\n"
        "이 게시물은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
    )


def is_send_time() -> bool:
    """현재 발송 가능한 시간대인지 확인 (08:00~24:00)"""
    hour = datetime.now().hour
    return config.SEND_START_HOUR <= hour < config.SEND_END_HOUR


def weighted_interval_minutes() -> int:
    """시간대별 가중치를 반영한 랜덤 간격 (분)"""
    hour = datetime.now().hour
    # 점심(12시), 저녁(20~22시) → 더 짧은 간격으로 빠르게 발송
    if hour == 12 or 20 <= hour <= 22:
        return random.randint(config.MIN_INTERVAL_MINUTES, 90)
    return random.randint(config.MIN_INTERVAL_MINUTES, config.MAX_INTERVAL_MINUTES)


async def run_cleanup():
    """14일 경과 sent 딜 삭제"""
    deleted = db.cleanup_old_deals()
    if deleted:
        logger.info(f"정리 완료: {deleted}개 삭제")


async def check_and_send():
    if not is_send_time():
        logger.info("발송 시간 외 — 건너뜀")
        return

    sent_today = db.count_sent_today()
    if sent_today >= config.DAILY_MAX_SEND:
        logger.info(f"일일 상한 도달 ({sent_today}/{config.DAILY_MAX_SEND}) — 건너뜀")
        return

    deal = db.get_next_pending()
    if not deal:
        logger.info("대기 중인 딜 없음")
        return

    msg = build_message(
        deal["title"],
        deal["origin_price"],
        deal["sales_price"],
        deal["discount_rate"],
        deal["short_link"],
        group=deal.get("group"),
    )

    await send_telegram(msg, config.ADMIN_CHAT_ID)
    db.mark_sent(deal["id"])
    logger.info(f"발송 완료: deal_id={deal['id']} / {deal['title'][:30]}")

    # 재고 부족 알림
    pending = db.get_pending_count()
    if pending <= config.LOW_STOCK_THRESHOLD:
        await send_telegram(
            f"⚠️ 대기 딜이 {pending}개 남았습니다. 새 딜을 추가해주세요!",
            config.ADMIN_CHAT_ID,
        )


async def main_loop():
    last_cleanup_day = -1

    while True:
        now = datetime.now()

        # 하루 1회 정리 (자정 이후 첫 실행)
        if now.day != last_cleanup_day and now.hour >= 0:
            await run_cleanup()
            last_cleanup_day = now.day

        try:
            await check_and_send()
        except Exception as e:
            logger.error(f"발송 오류: {e}")

        interval = weighted_interval_minutes() * 60
        logger.info(f"다음 발송까지 {interval // 60}분 {interval % 60}초 대기")
        await asyncio.sleep(interval)


if __name__ == "__main__":
    asyncio.run(main_loop())
