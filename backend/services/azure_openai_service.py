"""
Azure OpenAI client service
"""
from openai import AzureOpenAI
from typing import Optional
from functools import lru_cache

from backend.config import get_settings


class AzureOpenAIService:
    """Service for Azure OpenAI interactions"""
    
    def __init__(self):
        settings = get_settings()
        self.client: Optional[AzureOpenAI] = None
        self.model: str = settings.AZURE_OPENAI_MODEL  # Set default model first
        self.deployment: str = settings.AZURE_OPENAI_DEPLOYMENT
        
        print(f"[AzureOpenAIService] Initializing...")
        print(f"[AzureOpenAIService] Endpoint: {settings.AZURE_OPENAI_ENDPOINT}")
        print(f"[AzureOpenAIService] API Key present: {bool(settings.AZURE_OPENAI_API_KEY)}")
        print(f"[AzureOpenAIService] Deployment: {settings.AZURE_OPENAI_DEPLOYMENT}")
        print(f"[AzureOpenAIService] Model: {settings.AZURE_OPENAI_MODEL}")
        print(f"[AzureOpenAIService] Version: {settings.AZURE_OPENAI_VERSION}")
        
        if settings.AZURE_OPENAI_API_KEY and settings.AZURE_OPENAI_ENDPOINT:
            try:
                self.client = AzureOpenAI(
                    api_key=settings.AZURE_OPENAI_API_KEY,
                    azure_endpoint=settings.AZURE_OPENAI_ENDPOINT,
                    api_version=settings.AZURE_OPENAI_VERSION,
                )
                self.model = settings.AZURE_OPENAI_MODEL
                self.deployment = settings.AZURE_OPENAI_DEPLOYMENT
                print(f"[AzureOpenAIService] ✓ Client initialized successfully")
            except Exception as e:
                print(f"[AzureOpenAIService] ✗ Failed to initialize client: {e}")
                import traceback
                traceback.print_exc()
        else:
            print(f"[AzureOpenAIService] ✗ Missing configuration:")
            if not settings.AZURE_OPENAI_API_KEY:
                print(f"[AzureOpenAIService]   - AZURE_OPENAI_API_KEY is missing")
            if not settings.AZURE_OPENAI_ENDPOINT:
                print(f"[AzureOpenAIService]   - AZURE_OPENAI_ENDPOINT is missing")
    
    def is_configured(self) -> bool:
        """Check if Azure OpenAI client is configured"""
        return self.client is not None
    
    def get_client(self) -> Optional[AzureOpenAI]:
        """Get the Azure OpenAI client"""
        return self.client
    
    def get_deployment(self) -> str:
        """Get the deployment name"""
        return self.deployment


@lru_cache()
def get_azure_openai_service() -> AzureOpenAIService:
    """Get cached Azure OpenAI service instance"""
    return AzureOpenAIService()
