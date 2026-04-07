"""
FastAPI application entry point - Refactored for modularity

This file now serves as a thin entry point that imports the app from app.py.
All business logic has been separated into:
- backend/config.py: Configuration and settings
- backend/utils/: Utility functions (validation, file handling, package management)
- backend/services/: Service layer (Azure OpenAI, Orchestrator)
- backend/api/routes/: API endpoints
- backend/legacy_routes.py: Existing endpoints (to be refactored further)

To run the application:
    From project root: uvicorn backend.main:app --reload
    From backend dir:  uvicorn main:app --reload
"""
import sys
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables first
load_dotenv()

# Add parent directory to path if running from backend folder
backend_dir = Path(__file__).resolve().parent
project_root = backend_dir.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Import the configured FastAPI app
from backend.app import app

# Export for uvicorn
__all__ = ['app']

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
