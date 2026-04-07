"""
Application configuration and settings
"""
from pydantic_settings import BaseSettings
from pydantic import Field
from functools import lru_cache
from typing import List
import os


class Settings(BaseSettings):
    """Application settings"""
    
    # API Configuration
    API_VERSION: str = "3.1.0"
    API_TITLE: str = "AI-Powered Data Profiling & Quality Analysis API"
    
    # CORS
    CORS_ORIGINS: List[str] = ["*"]
    
    # Azure OpenAI - with proper environment variable mapping
    AZURE_OPENAI_API_KEY: str = Field(default="")
    AZURE_OPENAI_ENDPOINT: str = Field(default="")
    AZURE_OPENAI_VERSION: str = Field(default="2025-01-01-preview")
    AZURE_OPENAI_MODEL: str = Field(default="gpt-4.1-mini")
    AZURE_OPENAI_DEPLOYMENT: str = Field(default="gpt-4.1-mini")
    
    # File Upload and Storage
    MAX_UPLOAD_SIZE: int = 100 * 1024 * 1024  # 100MB
    UPLOAD_DIR: str = "data/uploads"
    WORKING_DIR: str = "data/working"
    TRANSFORMATIONS_DIR: str = "data/transformations"
    PROFILING_RESULTS_DIR: str = "profiling_results"
    REPORT_RESULTS_DIR: str = "report_results"
    FINAL_RECOMMENDATIONS_DIR: str = "final_recommendations"
    
    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_DIR: str = "logs"
    
    # Database
    SQLITE_DB_PATH: str = "backend/my_database.db"
    
    class Config:
        env_file = ".env"
        case_sensitive = True
        env_prefix = ""
        extra = "ignore"  # Ignore extra fields from .env file


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance"""
    return Settings()
