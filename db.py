import psycopg2
import psycopg2.extras
from contextlib import contextmanager
import config


def get_connection():
    return psycopg2.connect(
        host=config.DB_HOST,
        port=config.DB_PORT,
        dbname=config.DB_NAME,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
    )


@contextmanager
def get_cursor():
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def product_exists(product_id: str) -> bool:
    with get_cursor() as cur:
        cur.execute(
            "SELECT 1 FROM deals WHERE product_id = %s LIMIT 1",
            (product_id,),
        )
        return cur.fetchone() is not None


def insert_deal(title, origin_price, sales_price, discount_rate, short_link, product_id, group=None) -> int:
    with get_cursor() as cur:
        cur.execute(
            """
            INSERT INTO deals (title, origin_price, sales_price, discount_rate, short_link, product_id, group_name)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (title, origin_price, sales_price, discount_rate, short_link, product_id, group),
        )
        return cur.fetchone()["id"]


def get_pending_count() -> int:
    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS cnt FROM deals WHERE status = 'pending'")
        return cur.fetchone()["cnt"]


def get_next_pending():
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, title, origin_price, sales_price, discount_rate, short_link, group_name AS group
            FROM deals
            WHERE status = 'pending'
            ORDER BY created_at
            LIMIT 1
            """
        )
        return cur.fetchone()


def mark_sent(deal_id: int):
    with get_cursor() as cur:
        cur.execute(
            "UPDATE deals SET status = 'sent', sent_at = NOW() WHERE id = %s",
            (deal_id,),
        )


def count_sent_today() -> int:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS cnt FROM deals
            WHERE status = 'sent'
              AND sent_at >= CURRENT_DATE
            """
        )
        return cur.fetchone()["cnt"]


def cleanup_old_deals():
    with get_cursor() as cur:
        cur.execute(
            """
            DELETE FROM deals
            WHERE status = 'sent'
              AND sent_at < NOW() - INTERVAL '14 days'
            """
        )
        return cur.rowcount
