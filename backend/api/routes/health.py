"""
Health check and root endpoints
"""
from fastapi import APIRouter
from backend.config import get_settings

router = APIRouter()


@router.get("/")
async def read_root():
    """Root endpoint with API information"""
    settings = get_settings()
    
    return {
        "message": settings.API_TITLE,
        "version": settings.API_VERSION,
        "features": {
            "data_profiling": "ydata-profiling for comprehensive statistics",
            "ai_analysis": "Azure OpenAI for anomaly detection & quality assessment",
            "recommendations": "AI-generated actionable recommendations",
            "rag_analysis": "RAG-based comprehensive data recommendations"
        },
        "endpoints": {
            "upload": "POST /upload - Upload and profile data files",
            "profile": "POST /profile/{table_name} - Generate ydata-profiling report",
            "profile_html": "GET /profile/{table_name}/html - Get HTML profiling report",
            "analyze": "POST /analyze/{table_name} - AI-powered quality analysis",
            "full_analysis": "POST /full-analysis/{table_name} - Complete profiling + AI analysis",
            "quick_summary": "GET /summary/{table_name} - Get quick statistics",
            "tables": "GET /tables - List all tables",
            "datasets": "GET /datasets - List all datasets",
            "rag_analysis": "POST /rag-analysis - Generate RAG-based comprehensive recommendations",
            "parse_transformation_json": "POST /parse-transformation-json - Parse JSON and extract transformations",
            "preview_transformation": "POST /preview-transformation - Preview transformation on sample data",
            "apply_transformation": "POST /apply-transformation - Apply transformation to full dataset"
        }
    }


@router.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "message": "API is running"}
