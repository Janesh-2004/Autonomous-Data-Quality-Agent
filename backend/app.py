"""
FastAPI application factory
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

from backend.config import get_settings
from backend.api.routes import health_router, upload_router, relational_router


def create_app() -> FastAPI:
    """Create and configure the FastAPI application"""
    settings = get_settings()
    
    app = FastAPI(
        title=settings.API_TITLE,
        version=settings.API_VERSION,
        description="AI-powered data profiling and quality analysis service"
    )
    
    # Configure CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Startup event to validate Azure OpenAI configuration
    @app.on_event("startup")
    async def startup_event():
        """Validate configuration on startup"""
        print("=" * 80)
        print("🚀 Starting Application...")
        print("=" * 80)
        
        # Validate Azure OpenAI Configuration
        print("\n📋 Azure OpenAI Configuration:")
        print(f"  AZURE_OPENAI_ENDPOINT: {settings.AZURE_OPENAI_ENDPOINT or '❌ NOT SET'}")
        print(f"  AZURE_OPENAI_API_KEY: {'✅ SET' if settings.AZURE_OPENAI_API_KEY else '❌ NOT SET'}")
        print(f"  AZURE_OPENAI_DEPLOYMENT: {settings.AZURE_OPENAI_DEPLOYMENT or '❌ NOT SET'}")
        print(f"  AZURE_OPENAI_MODEL: {settings.AZURE_OPENAI_MODEL or '❌ NOT SET'}")
        print(f"  AZURE_OPENAI_VERSION: {settings.AZURE_OPENAI_VERSION or '❌ NOT SET'}")
        
        # Test Azure OpenAI Service
        from backend.services.azure_openai_service import get_azure_openai_service
        azure_service = get_azure_openai_service()
        
        if azure_service.is_configured():
            print("\n✅ Azure OpenAI Service: CONFIGURED")
        else:
            print("\n❌ Azure OpenAI Service: NOT CONFIGURED")
            print("   Please check your .env file and ensure the following variables are set:")
            print("   - AZURE_OPENAI_ENDPOINT")
            print("   - AZURE_OPENAI_API_KEY")
            print("   - AZURE_OPENAI_DEPLOYMENT")
        
        print("=" * 80)
        print()
    
    # Register routers
    app.include_router(health_router, tags=["health"])
    app.include_router(upload_router, tags=["upload"])
    app.include_router(relational_router, tags=["relational"])  # NEW: Multi-table features
    
    # Import and register legacy routes (from original main.py)
    # This keeps all existing endpoints working
    from backend.legacy_routes import register_legacy_routes
    register_legacy_routes(app)
    
    # Import and register transformation routes
    from backend.agents.transformations import register_transformation_routes
    register_transformation_routes(app)
    
    # Debug: Print all registered routes at startup
    print("\nRegistered FastAPI routes:")
    for route in app.routes:
        print(route.path)
    print("\n")

    return app


# Create app instance
app = create_app()
