"""
Routes package
"""
from .health import router as health_router
from .upload import router as upload_router
from .relational import router as relational_router

__all__ = ['health_router', 'upload_router', 'relational_router']
