"""
Orchestrator service wrapper
"""
from pathlib import Path
from typing import Optional
from functools import lru_cache

from backend.agents.orchestrator import OrchestratorAgent
from backend.config import get_settings


class OrchestratorService:
    """Service for orchestrator agent"""
    
    def __init__(self):
        settings = get_settings()
        backend_dir = Path(__file__).resolve().parent.parent
        sqlite_db_path = backend_dir / "my_database.db"
        self.orchestrator = OrchestratorAgent(db_path=str(sqlite_db_path))
    
    def get_orchestrator(self) -> OrchestratorAgent:
        """Get the orchestrator agent instance"""
        return self.orchestrator


@lru_cache()
def get_orchestrator_service() -> OrchestratorService:
    """Get cached orchestrator service instance"""
    return OrchestratorService()


def get_orchestrator() -> OrchestratorAgent:
    """Get orchestrator agent (backward compatibility)"""
    return get_orchestrator_service().get_orchestrator()
