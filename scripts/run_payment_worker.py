"""Process signed Paystack webhook events from the durable database queue."""
import argparse
import time

from app.database.session import SessionLocal
from app.services.payment_service import process_pending_webhook_events


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--sleep-seconds", type=int, default=3)
    args = parser.parse_args()
    while True:
        with SessionLocal() as db:
            processed = process_pending_webhook_events(db, limit=25)
        if args.once:
            print(f"Payment webhook worker processed {processed} event(s).")
            return
        if processed == 0:
            time.sleep(max(1, min(args.sleep_seconds, 60)))

if __name__ == "__main__":
    main()
