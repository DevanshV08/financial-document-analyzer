from __future__ import annotations
import os
from redis import Redis
from rq import Queue

from api.config import settings

redis = Redis.from_url(settings.REDIS_URL)
q_analyses = Queue("analyses", connection=redis, default_timeout=900)  # 15 min
