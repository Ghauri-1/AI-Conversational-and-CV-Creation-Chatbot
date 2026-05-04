# Gunicorn configuration for Render.com deployment
# LLM API calls (qwen3-80b via NVIDIA) can take 60-90s — bump timeout accordingly.
timeout = 120  # seconds before killing a worker (default: 30)
graceful_timeout = 30  # seconds to wait for worker to finish during restart
keepalive = 5  # keep-alive connections

# Render sets WEB_CONCURRENCY=1 on single-CPU instances (overrides workers= via CLI).
# Use gthread so the single worker can serve concurrent requests via threads
# rather than blocking on LLM I/O.
worker_class = "gthread"
threads = 4
