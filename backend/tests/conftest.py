import os

# Tests never read backend/.env or touch the real database.
# Port 1 on localhost refuses connections immediately.
os.environ["DATABASE_URL"] = "postgresql://test:test@127.0.0.1:1/test"
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:1"
os.environ["HEALTH_CHECK_TIMEOUT_SECONDS"] = "1"
