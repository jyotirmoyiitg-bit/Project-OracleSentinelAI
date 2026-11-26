"""ACBS Sentinel: start with
    .\\.venv\\Scripts\\python.exe -m uvicorn acbs_sentinel.main:app --app-dir ACBSEOD/backend/src --host 127.0.0.1 --port 8020
"""

from acbs_sentinel.factory import create_app

app = create_app()
