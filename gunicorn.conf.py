"""Gunicorn settings for production: `gunicorn -c gunicorn.conf.py app:server`.

Per-instance settings come from the environment (PORT, WEB_CONCURRENCY,
CONFIG_FILE, SITE_ROOT); see README.md.
"""

import os

bind = f"0.0.0.0:{os.getenv('PORT', '8050')}"
workers = int(os.getenv("WEB_CONCURRENCY", "4"))
threads = 1  # Dash registers component libraries lazily; threaded workers can race on first request
timeout = 60
graceful_timeout = 30

# Recycle workers periodically to bound memory growth.
max_requests = 1000
max_requests_jitter = 100

accesslog = None
errorlog = "-"
loglevel = "info"
