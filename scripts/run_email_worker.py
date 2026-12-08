"""Deliver queued transactional emails with bounded retries."""
import argparse
import time

from app.database.session import SessionLocal
from app.services.notification_service import send_email_outbox_batch


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--sleep-seconds", type=int, default=5)
    args = parser.parse_args()
    while True:
        with SessionLocal() as db:
            sent = send_email_outbox_batch(db, limit=25)
        if args.once:
            print(f"Email worker sent {sent} message(s).")
            return
        if sent == 0:
            time.sleep(max(1, min(args.sleep_seconds, 60)))

if __name__ == "__main__":
    main()
