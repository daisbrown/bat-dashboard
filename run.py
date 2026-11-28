"""Start the web app on its configured Studio network address."""
import uvicorn
from backend.settings import SETTINGS


if __name__ == "__main__":
    app_settings = SETTINGS.get("app", {})
    uvicorn.run(
        "backend.main:app",
        host=app_settings.get("host", "127.0.0.1"),
        port=int(app_settings.get("port", 8767)),
        reload=False,
    )
