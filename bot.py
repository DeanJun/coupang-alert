"""텔레그램 봇: URL 수신 → 파싱 → DB 저장"""
import logging
import re
from urllib.parse import urlparse, parse_qs, unquote

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, CopyTextButton
from telegram.ext import ApplicationBuilder, MessageHandler, CommandHandler, filters, ContextTypes

import config
import db

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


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


def build_copy_markup(text: str) -> InlineKeyboardMarkup | None:
    if len(text) > 256:
        return None
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 전체 복사", copy_text=CopyTextButton(text=text))]
    ])


def parse_partners_url(url: str) -> dict | None:
    parsed = urlparse(url)
    raw_query = parsed.query or ""
    if not raw_query and "#" in url:
        fragment = parsed.fragment
        if "?" in fragment:
            raw_query = fragment.split("?", 1)[1]

    if not raw_query:
        return None

    qs = parse_qs(raw_query)

    def get(key):
        val = qs.get(key) or qs.get(unquote(key))
        if val:
            return unquote(val[0])
        return None

    title = get("product[title]")
    origin_price = get("product[originPrice]")
    sales_price = get("product[salesPrice]")
    discount_rate = get("product[discountRate]")
    product_id = get("product[productId]")
    group = get("group")

    if not all([title, origin_price, sales_price, discount_rate]):
        decoded_url = unquote(url)
        return parse_partners_url_decoded(decoded_url)

    op = int(float(origin_price))
    sp = int(float(sales_price))
    return {
        "title": title,
        "origin_price": op,
        "sales_price": sp,
        "discount_rate": round((op - sp) / op * 100) if op != sp else int(float(discount_rate or 0)),
        "product_id": product_id,
        "group": group,
    }


def parse_partners_url_decoded(url: str) -> dict | None:
    parsed = urlparse(url)
    raw_query = parsed.query or ""
    if not raw_query and "?" in url:
        raw_query = url.split("?", 1)[1]

    qs = parse_qs(raw_query)

    def get(key):
        val = qs.get(key)
        return val[0] if val else None

    title = get("product[title]")
    origin_price = get("product[originPrice]")
    sales_price = get("product[salesPrice]")
    discount_rate = get("product[discountRate]")
    product_id = get("product[productId]")
    group = get("group")

    if not all([title, origin_price, sales_price]):
        return None

    op = int(float(origin_price))
    sp = int(float(sales_price))
    return {
        "title": title,
        "origin_price": op,
        "sales_price": sp,
        "discount_rate": round((op - sp) / op * 100) if op != sp else int(float(discount_rate or 0)),
        "product_id": product_id,
        "group": group,
    }


def extract_urls(text: str) -> tuple[str | None, str | None]:
    short_link = None
    partners_url = None

    tokens = re.split(r'\s+', text.strip())
    for token in tokens:
        if not token:
            continue
        if "link.coupang.com" in token:
            short_link = token
        elif "partners.coupang.com" in token:
            partners_url = token

    return short_link, partners_url


def admin_only(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_chat.id != config.ADMIN_CHAT_ID:
            await update.message.reply_text("권한이 없습니다.")
            return
        return await func(update, context)
    return wrapper


@admin_only
async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pending = db.get_pending_count()
    sent_today = db.count_sent_today()
    await update.message.reply_text(
        f"📊 현황\n"
        f"├ 대기 중: {pending}개\n"
        f"└ 오늘 발송: {sent_today}/{config.DAILY_MAX_SEND}개"
    )


@admin_only
async def cmd_now(update: Update, context: ContextTypes.DEFAULT_TYPE):
    deal = db.get_next_pending()
    if not deal:
        await update.message.reply_text("⚠️ 대기 중인 딜이 없습니다.")
        return

    msg = build_message(
        deal["title"],
        deal["origin_price"],
        deal["sales_price"],
        deal["discount_rate"],
        deal["short_link"],
        group=deal.get("group"),
    )
    db.mark_sent(deal["id"])

    pending = db.get_pending_count()
    await update.message.reply_text(f"📤 즉시 발송! (남은 대기: {pending}개)")
    await update.message.reply_text(msg, reply_markup=build_copy_markup(msg))


@admin_only
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""

    short_link, partners_url = extract_urls(text)

    if not short_link or not partners_url:
        await update.message.reply_text(
            "❌ 두 URL을 입력해주세요.\n"
            "- link.coupang.com/... (단축링크)\n"
            "- partners.coupang.com/... (파트너스 링크)"
        )
        return

    info = parse_partners_url(partners_url)
    if not info:
        await update.message.reply_text("❌ 상품 정보를 파싱할 수 없습니다. URL을 확인해주세요.")
        return

    deal_id = db.insert_deal(
        title=info["title"],
        origin_price=info["origin_price"],
        sales_price=info["sales_price"],
        discount_rate=info["discount_rate"],
        short_link=short_link,
        product_id=info["product_id"],
        group=info.get("group"),
    )

    pending_count = db.get_pending_count()
    preview = build_message(
        info["title"],
        info["origin_price"],
        info["sales_price"],
        info["discount_rate"],
        short_link,
        group=info.get("group"),
    )

    await update.message.reply_text(f"✅ 저장 완료! (ID: {deal_id}, 대기중: {pending_count}개)")
    await update.message.reply_text(preview, reply_markup=build_copy_markup(preview))


def main():
    app = ApplicationBuilder().token(config.BOT_TOKEN).build()
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("now", cmd_now))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    logger.info("봇 시작")
    app.run_polling()


if __name__ == "__main__":
    main()
