# jobs/run_worker.py
from __future__ import annotations
import os
from redis import Redis
from rq import Connection, Queue
from rq.worker import SimpleWorker
from rq.timeouts import BaseDeathPenalty  # available in RQ 1.16+

# No-op death penalty so RQ won't touch signal APIs on Windows
class NoOpDeathPenalty(BaseDeathPenalty):
    def setup_death_penalty(self):  # called on __enter__
        return None
    def cancel_death_penalty(self):  # called on __exit__
        return None

class WindowsSafeWorker(SimpleWorker):
    death_penalty_class = NoOpDeathPenalty

def main() -> None:
    REDIS_URL  = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    QUEUE_NAME = os.getenv("RQ_QUEUE", "analyses")

    redis = Redis.from_url(REDIS_URL)
    print(f"[worker] connecting to {REDIS_URL}, queue={QUEUE_NAME}", flush=True)
    with Connection(redis):
        q = Queue(QUEUE_NAME)
        print("[worker] listening… (Ctrl+C to stop)", flush=True)
        WindowsSafeWorker([q]).work(burst=False)

if __name__ == "__main__":
    main()
