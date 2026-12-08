import os

# Real-service tests (make test-llm) need the real Ollama address: remember it
# before the overrides below point every other test at a closed port.
os.environ.setdefault(
    "ENOCH_REAL_OLLAMA_BASE_URL", os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
)

# Tests never read backend/.env or touch the real database.
# Port 1 on localhost refuses connections immediately.
os.environ["DATABASE_URL"] = "postgresql://test:test@127.0.0.1:1/test"
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:1"
os.environ["HEALTH_CHECK_TIMEOUT_SECONDS"] = "1"
