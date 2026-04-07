"""
Relational Database API Routes
New endpoints for multi-table database operations.

These are ENHANCEMENT endpoints that work alongside existing single-table routes.
"""
from fastapi import APIRouter, HTTPException, Query
from pathlib import Path
from typing import Optional, List
import logging

from backend.services.schema_extractor import get_schema_extractor
from backend.services.constraint_validator import get_constraint_validator
from backend.services.multi_table_orchestrator import get_multi_table_orchestrator
from backend.services.export_service import get_export_service


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/relational", tags=["relational"])


def get_db_path(dataset_name: str) -> Path:
    """
    Find database file in data directories.
    
    Args:
        dataset_name: Name of the database file
        
    Returns:
        Path to database file
        
    Raises:
        HTTPException: If database not found
    """
    backend_dir = Path(__file__).resolve().parent.parent.parent
    project_root = backend_dir.parent
    
    # Check uploads and transformations directories
    for directory in ["uploads", "transformations", "working"]:
        data_dir = project_root / "data" / directory
        
        # Try with and without .db extension
        for filename in [dataset_name, f"{dataset_name}.db"]:
            db_path = data_dir / filename
            if db_path.exists() and db_path.suffix == '.db':
                return db_path
    
    raise HTTPException(
        status_code=404,
        detail=f"Database file '{dataset_name}' not found in data/uploads, data/transformations, or data/working"
    )


@router.get("/schema/extract")
async def extract_database_schema(
    dataset_name: str = Query(..., description="Database filename (with or without .db extension)")
):
    """
    Extract complete schema metadata from a SQLite database.
    
    Returns:
    - All table names
    - Primary keys (including composite)
    - Foreign key relationships
    - Column information
    - Dependency graph
    - Recommended cleaning order
    
    Example: GET /relational/schema/extract?dataset_name=my_database.db
    """
    try:
        db_path = get_db_path(dataset_name)
        extractor = get_schema_extractor(str(db_path))
        
        schema_json = extractor.export_schema_json()
        
        # Save schema to file for future use
        from datetime import datetime
        import json
        
        backend_dir = Path(__file__).resolve().parent.parent.parent
        project_root = backend_dir.parent
        schemas_dir = project_root / "data" / "schemas"
        schemas_dir.mkdir(parents=True, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"db_schema_{Path(dataset_name).stem}_{timestamp}.json"
        schema_file_path = schemas_dir / filename
        
        with open(schema_file_path, 'w', encoding='utf-8') as f:
            json.dump(schema_json, f, indent=2, ensure_ascii=False)
        
        logger.info(f"💾 Schema saved to: {schema_file_path}")
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "database_path": str(db_path),
            "schema_file": str(schema_file_path.relative_to(project_root)),
            "schema_filename": filename,
            "schema": schema_json
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error extracting schema: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/schema/summary")
async def get_database_summary(
    dataset_name: str = Query(..., description="Database filename")
):
    """
    Get quick summary of database structure.
    
    Returns high-level statistics:
    - Total tables, columns, rows
    - Foreign key count
    - Composite keys
    - Recommended processing order
    
    Example: GET /relational/schema/summary?dataset_name=my_database
    """
    try:
        db_path = get_db_path(dataset_name)
        extractor = get_schema_extractor(str(db_path))
        
        summary = extractor.get_summary()
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "summary": summary
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting summary: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/schema/dependencies")
async def get_table_dependencies(
    dataset_name: str = Query(..., description="Database filename"),
    table_name: str = Query(..., description="Table name")
):
    """
    Get dependencies for a specific table.
    
    Returns:
    - Parent tables (tables this table references)
    - Child tables (tables that reference this table)
    
    Example: GET /relational/schema/dependencies?dataset_name=my_database&table_name=orders
    """
    try:
        db_path = get_db_path(dataset_name)
        extractor = get_schema_extractor(str(db_path))
        
        dependencies = extractor.get_table_dependencies(table_name)
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "table_name": table_name,
            "dependencies": dependencies
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting dependencies: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/validate/integrity")
async def validate_database_integrity(
    dataset_name: str = Query(..., description="Database filename")
):
    """
    Run comprehensive integrity validation on all tables.
    
    Validates:
    - Primary key uniqueness
    - Foreign key integrity (no orphaned records)
    - NOT NULL constraints
    
    Returns detailed violation reports for each table.
    
    Example: POST /relational/validate/integrity?dataset_name=my_database
    """
    try:
        db_path = get_db_path(dataset_name)
        validator = get_constraint_validator(str(db_path))
        
        validation_data = validator.export_validation_json()
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "validation": validation_data
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error validating integrity: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/validate/table")
async def validate_single_table(
    dataset_name: str = Query(..., description="Database filename"),
    table_name: str = Query(..., description="Table name")
):
    """
    Validate constraints for a single table.
    
    Example: POST /relational/validate/table?dataset_name=my_database&table_name=orders
    """
    try:
        db_path = get_db_path(dataset_name)
        validator = get_constraint_validator(str(db_path))
        
        report = validator.validate_table(table_name)
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "table_name": table_name,
            "validation_report": report.to_dict()
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error validating table: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/overview")
async def get_database_overview(
    dataset_name: str = Query(..., description="Database filename")
):
    """
    Get comprehensive database overview.
    
    Combines:
    - Schema information
    - Validation results
    - Table statistics
    - Readiness for cleaning
    
    Example: GET /relational/overview?dataset_name=my_database
    """
    try:
        db_path = get_db_path(dataset_name)
        orchestrator = get_multi_table_orchestrator(str(db_path))
        
        overview = orchestrator.get_database_overview()
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "overview": overview
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting overview: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/profile/all-tables")
async def profile_all_tables(
    dataset_name: str = Query(..., description="Database filename"),
    minimal: bool = Query(default=True, description="Use minimal profiling mode")
):
    """
    Generate profiling reports for all tables in the database.
    
    Example: POST /relational/profile/all-tables?dataset_name=my_database&minimal=true
    """
    try:
        db_path = get_db_path(dataset_name)
        orchestrator = get_multi_table_orchestrator(str(db_path))
        
        # Get project root for output directory
        backend_dir = Path(__file__).resolve().parent.parent.parent
        project_root = backend_dir.parent
        output_dir = project_root / "profiling_results"
        
        profiling_results = orchestrator.profile_all_tables(
            minimal=minimal,
            output_dir=output_dir
        )
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "profiling_results": profiling_results
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error profiling tables: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze/all-tables")
async def analyze_all_tables_quality(
    dataset_name: str = Query(..., description="Database filename"),
    sample_size: Optional[int] = Query(default=None, description="Sample size for AI analysis")
):
    """
    Run AI quality analysis on all tables.
    
    Example: POST /relational/analyze/all-tables?dataset_name=my_database
    """
    try:
        db_path = get_db_path(dataset_name)
        orchestrator = get_multi_table_orchestrator(str(db_path))
        
        analysis_results = orchestrator.analyze_all_tables_quality(
            sample_size=sample_size
        )
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "analysis_results": analysis_results
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error analyzing tables: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/recommendations/multi-table")
async def generate_multi_table_recommendations(
    dataset_name: str = Query(..., description="Database filename"),
    include_relational_context: bool = Query(default=True, description="Include FK/PK context")
):
    """
    Generate AI recommendations for all tables with relational awareness.
    
    Example: POST /relational/recommendations/multi-table?dataset_name=my_database
    """
    try:
        db_path = get_db_path(dataset_name)
        orchestrator = get_multi_table_orchestrator(str(db_path))
        
        recommendations = orchestrator.generate_multi_table_recommendations(
            include_relational_context=include_relational_context
        )
        
        return {
            "success": True,
            "dataset_name": dataset_name,
            "recommendations": recommendations
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating recommendations: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/export/csv")
async def export_all_tables_csv(
    dataset_name: str = Query(..., description="Database filename"),
    prefix: str = Query(default="", description="Filename prefix")
):
    """
    Export all tables to separate CSV files.
    
    Example: POST /relational/export/csv?dataset_name=my_database&prefix=cleaned_
    """
    try:
        db_path = get_db_path(dataset_name)
        export_service = get_export_service(str(db_path))
        
        # Get project root for output directory
        backend_dir = Path(__file__).resolve().parent.parent.parent
        project_root = backend_dir.parent
        output_dir = project_root / "data" / "transformations" / f"{Path(dataset_name).stem}_export"
        
        result = export_service.export_all_tables_csv(
            output_dir=output_dir,
            prefix=prefix
        )
        
        return {
            "success": result["success"],
            "dataset_name": dataset_name,
            "export_result": result
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error exporting CSV: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/export/excel")
async def export_to_excel_multisheet(
    dataset_name: str = Query(..., description="Database filename"),
    use_topological_order: bool = Query(default=True, description="Use dependency order for sheets")
):
    """
    Export all tables to a single Excel file with multiple sheets.
    
    Example: POST /relational/export/excel?dataset_name=my_database
    """
    try:
        db_path = get_db_path(dataset_name)
        export_service = get_export_service(str(db_path))
        
        # Get project root for output directory
        backend_dir = Path(__file__).resolve().parent.parent.parent
        project_root = backend_dir.parent
        output_dir = project_root / "data" / "transformations"
        output_dir.mkdir(parents=True, exist_ok=True)
        
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = output_dir / f"{Path(dataset_name).stem}_export_{timestamp}.xlsx"
        
        result = export_service.export_to_excel_multisheet(output_path=output_path)
        
        return {
            "success": result["success"],
            "dataset_name": dataset_name,
            "export_result": result
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error exporting Excel: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/export/sqlite")
async def export_to_sqlite_database(
    dataset_name: str = Query(..., description="Database filename"),
    preserve_constraints: bool = Query(default=True, description="Preserve FK constraints")
):
    """
    Export cleaned data to a new SQLite database.
    
    Example: POST /relational/export/sqlite?dataset_name=my_database
    """
    try:
        db_path = get_db_path(dataset_name)
        export_service = get_export_service(str(db_path))
        
        # Get project root for output directory
        backend_dir = Path(__file__).resolve().parent.parent.parent
        project_root = backend_dir.parent
        output_dir = project_root / "data" / "transformations"
        output_dir.mkdir(parents=True, exist_ok=True)
        
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = output_dir / f"{Path(dataset_name).stem}_cleaned_{timestamp}.db"
        
        result = export_service.export_to_sqlite_database(
            output_path=output_path,
            preserve_constraints=preserve_constraints
        )
        
        return {
            "success": result["success"],
            "dataset_name": dataset_name,
            "export_result": result
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error exporting SQLite: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/export/zip")
async def export_to_zip_bundle(
    dataset_name: str = Query(..., description="Database filename"),
    include_csv: bool = Query(default=True, description="Include CSV exports"),
    include_excel: bool = Query(default=True, description="Include Excel export"),
    include_sqlite: bool = Query(default=True, description="Include SQLite export")
):
    """
    Export to ZIP bundle containing multiple formats.
    
    Example: POST /relational/export/zip?dataset_name=my_database
    """
    try:
        db_path = get_db_path(dataset_name)
        export_service = get_export_service(str(db_path))
        
        # Build format list
        formats = []
        if include_csv:
            formats.append('csv')
        if include_excel:
            formats.append('excel')
        if include_sqlite:
            formats.append('sqlite')
        
        # Get project root for output directory
        backend_dir = Path(__file__).resolve().parent.parent.parent
        project_root = backend_dir.parent
        output_dir = project_root / "data" / "transformations"
        output_dir.mkdir(parents=True, exist_ok=True)
        
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = output_dir / f"{Path(dataset_name).stem}_bundle_{timestamp}.zip"
        
        result = export_service.export_to_zip_bundle(
            output_path=output_path,
            include_formats=formats
        )
        
        return {
            "success": result["success"],
            "dataset_name": dataset_name,
            "export_result": result
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating ZIP bundle: {e}")
        raise HTTPException(status_code=500, detail=str(e))
