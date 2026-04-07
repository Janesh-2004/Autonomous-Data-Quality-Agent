"""
Legacy routes from original main.py
This file contains all the existing endpoints to maintain backward compatibility
while we refactor into a modular structure.
"""
from fastapi import FastAPI, Query, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse
from pathlib import Path
from typing import Optional, Dict, Any, List
from datetime import datetime
import uuid
import re
import sys
import shutil
import json
import numpy as np
import pandas as pd

from backend.services import get_orchestrator
from backend.utils import load_dataset_from_file, save_dataset_to_file, validate_and_fix_code, fix_code_with_llm
from backend.services.azure_openai_service import get_azure_openai_service


def convert_numpy_types(obj: Any) -> Any:
    """
    Recursively convert numpy types to native Python types for JSON serialization.
    Handles all numpy types, pandas types, and nested structures.
    """
    # Handle None
    if obj is None:
        return None
    
    # Handle native Python float - check for NaN and Infinity BEFORE type check
    if isinstance(obj, float):
        if np.isnan(obj) or np.isinf(obj):
            return None
        return obj
    
    # Handle numpy numeric types
    if isinstance(obj, (np.integer, np.int64, np.int32, np.int16, np.int8)):
        return int(obj)
    elif isinstance(obj, (np.floating, np.float64, np.float32, np.float16)):
        # Handle NaN and Infinity
        if np.isnan(obj):
            return None
        elif np.isinf(obj):
            return None
        return float(obj)
    elif isinstance(obj, np.bool_):
        return bool(obj)
    elif isinstance(obj, np.ndarray):
        return [convert_numpy_types(item) for item in obj.tolist()]
    
    # Handle pandas types (if present)
    elif hasattr(obj, 'item'):  # pandas/numpy scalar
        try:
            val = obj.item()
            # Check if the converted value is NaN
            if isinstance(val, float) and (np.isnan(val) or np.isinf(val)):
                return None
            return val
        except (ValueError, AttributeError):
            pass
    
    # Handle dictionaries recursively
    elif isinstance(obj, dict):
        return {str(key): convert_numpy_types(value) for key, value in obj.items()}
    
    # Handle lists and tuples recursively
    elif isinstance(obj, (list, tuple)):
        return [convert_numpy_types(item) for item in obj]
    
    # Handle strings, bools, ints (native Python types)
    elif isinstance(obj, (str, bool, int)):
        return obj
    
    # Fallback: try to convert to string
    try:
        return str(obj)
    except Exception:
        return None


def extract_table_names_from_messages(messages: list) -> list:
    """Extract table names from upload messages"""
    table_names = []
    
    for msg in messages:
        match = re.search(r'Table created:\s*(.+)$', msg)
        if match:
            table_names.append(match.group(1).strip())
            continue
        
        match = re.search(r'Table:\s*(.+)$', msg)
        if match:
            table_names.append(match.group(1).strip())
            continue
        
        match = re.search(r'→\s*(.+)$', msg)
        if match:
            table_names.append(match.group(1).strip())
            continue
    
    return list(set(table_names))


def register_legacy_routes(app: FastAPI):
    """
    Register all legacy routes from the original main.py
    This function is called by app.py to maintain all existing endpoints
    """
    
    # Get project paths
    backend_dir = Path(__file__).resolve().parent
    project_root = backend_dir.parent
    data_root = project_root / "data"
    
    # Get services
    azure_service = get_azure_openai_service()
    azure_client = azure_service.get_client()
    
    # ==================== ROOT / HEALTH ====================
    
    @app.get("/")
    async def read_root():
        """API root endpoint with version and available endpoints"""
        return {
            "message": "AI-Powered Data Profiling & Quality Analysis API",
            "version": "3.1.0",
            "status": "healthy",
            "features": {
                "data_profiling": "ydata-profiling for comprehensive statistics",
                "ai_analysis": "Azure OpenAI for anomaly detection & quality assessment",
                "recommendations": "AI-generated actionable recommendations",
                "transformations": "Apply and preview data transformations"
            },
            "endpoints": {
                "upload": "POST /upload - Upload dataset files",
                "profile": "POST /profile/{table_name} - Generate profiling report",
                "analyze": "POST /analyze/{table_name} - AI quality analysis",
                "datasets": "GET /datasets - List all datasets",
                "summary": "GET /summary/{table_name} - Quick statistics",
                "transform": "POST /transform - Apply transformation",
                "recommendations": "POST /generate-recommendations/{dataset_name} - Generate ADQA recommendations"
            }
        }
    
    # ==================== UPLOAD ====================
    
    @app.post("/upload")
    async def upload_file(
        file: UploadFile = File(...),
        enable_profiling: bool = Query(default=True, description="Enable automatic data profiling")
    ):
        """
        Upload a dataset file (CSV, Excel, SQLite) and store it in data/uploads/
        
        Args:
            file: Uploaded file
            enable_profiling: Whether to generate basic profiling stats
        
        Returns:
            Success status, dataset name, and basic file info
        """
        uploads_dir = data_root / "uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        
        # Generate safe filename with SESSION ID ONLY
        original_filename = file.filename
        safe_filename = re.sub(r'[^\w\s\-\.]', '_', original_filename)
        
        # Generate unique session ID
        session_id = uuid.uuid4().hex[:12]
        name_parts = safe_filename.rsplit('.', 1)
        
        if len(name_parts) == 2:
            safe_filename = f"{session_id}_{name_parts[0]}.{name_parts[1]}"
        else:
            safe_filename = f"{session_id}_{safe_filename}"
        
        file_path = uploads_dir / safe_filename
        
        try:
            # Save file
            with open(file_path, "wb") as f:
                shutil.copyfileobj(file.file, f)
            
            # Get basic info
            suffix = file_path.suffix.lower()
            file_size = file_path.stat().st_size
            dataset_name = file_path.stem
            row_count = 0
            col_count = 0
            
            # Read file to get row/column counts
            if suffix == '.csv':
                import pandas as pd
                df = pd.read_csv(file_path)
                row_count = len(df)
                col_count = len(df.columns)
            elif suffix in ['.xlsx', '.xls']:
                import pandas as pd
                df = pd.read_excel(file_path, sheet_name=0)
                row_count = len(df)
                col_count = len(df.columns)
            elif suffix in ['.db', '.sqlite', '.sqlite3']:
                import sqlite3
                import pandas as pd
                try:
                    conn = sqlite3.connect(str(file_path))
                    cursor = conn.cursor()
                    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
                    tables = [row[0] for row in cursor.fetchall()]
                    
                    if not tables:
                        conn.close()
                        file_path.unlink()  # Delete the uploaded file
                        raise HTTPException(
                            status_code=400,
                            detail="SQLite database contains no tables. Please upload a valid database file."
                        )
                    
                    # Get info from first table
                    first_table = tables[0]
                    cursor.execute(f'SELECT COUNT(*) FROM "{first_table}"')
                    row_count = cursor.fetchone()[0]
                    
                    cursor.execute(f'PRAGMA table_info("{first_table}")')
                    col_count = len(cursor.fetchall())
                    
                    dataset_name = first_table
                    conn.close()
                    
                    # Add success message for database
                    response = {
                        "success": True,
                        "dataset_name": dataset_name,
                        "filename": safe_filename,
                        "filepath": str(file_path.relative_to(project_root)),
                        "format": suffix[1:],
                        "size_bytes": file_size,
                        "row_count": row_count,
                        "column_count": col_count,
                        "tables": tables,
                        "table_count": len(tables),
                        "message": f"Database '{safe_filename}' uploaded successfully with {len(tables)} tables. First table '{first_table}' has {row_count} rows and {col_count} columns. Use the 🔗 Relational Database page for multi-table analysis."
                    }
                    return response
                    
                except sqlite3.Error as e:
                    file_path.unlink()  # Delete the uploaded file
                    raise HTTPException(
                        status_code=400,
                        detail=f"Invalid SQLite database: {str(e)}"
                    )
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported file format: {suffix}. Supported formats: .csv, .xlsx, .xls, .db, .sqlite, .sqlite3"
                )
            
            response = {
                "success": True,
                "dataset_name": dataset_name,
                "filename": safe_filename,
                "filepath": str(file_path.relative_to(project_root)),
                "format": suffix[1:],
                "size_bytes": file_size,
                "row_count": row_count,
                "column_count": col_count,
                "message": f"Dataset '{dataset_name}' uploaded successfully with {row_count} rows and {col_count} columns."
            }
            
            return response
            
        except Exception as e:
            import traceback as tb
            raise HTTPException(
                status_code=500,
                detail={
                    "error": str(e),
                    "traceback": tb.format_exc()
                }
            )
    
    # ==================== DELETE ====================
    
    @app.delete("/delete/{dataset_name}")
    async def delete_dataset(dataset_name: str):
        """
        Delete a dataset file from uploads folder
        
        Args:
            dataset_name: Name of the dataset to delete
        
        Returns:
            Success status
        """
        try:
            uploads_dir = data_root / "uploads"
            
            # Find the file (try different extensions)
            deleted = False
            for ext in ['.csv', '.xlsx', '.xls', '.db']:
                file_path = uploads_dir / f"{dataset_name}{ext}"
                if file_path.exists():
                    file_path.unlink()
                    deleted = True
                    break
            
            if deleted:
                return {
                    "success": True,
                    "message": f"Dataset '{dataset_name}' deleted successfully"
                }
            else:
                raise HTTPException(
                    status_code=404,
                    detail=f"Dataset '{dataset_name}' not found"
                )
                
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    # ==================== PROFILING ENDPOINTS ====================
    
    @app.post("/profile/{table_name}")
    async def profile_table(
        table_name: str,
        minimal: bool = Query(default=False, description="Generate minimal report (faster)"),
        explorative: bool = Query(default=True, description="Include explorative analysis"),
        limit: Optional[int] = Query(default=None, description="Limit rows analyzed")
    ):
        """Generate ydata-profiling report for a specific table"""
        try:
            orch = get_orchestrator()
            
            # Profile the table (get_dataframe will handle finding the file)
            result = orch.profile_table(
                table_name=table_name,
                minimal=minimal,
                explorative=explorative,
                limit=limit
            )
            
            if not result.get("success"):
                error_msg = result.get("error", "Profiling failed")
                traceback_info = result.get("traceback", "No traceback available")
                raise HTTPException(
                    status_code=500, 
                    detail={
                        "error": error_msg,
                        "traceback": traceback_info,
                        "table_name": table_name
                    }
                )
            
            # Convert ALL numpy types to native Python types for JSON serialization
            # This handles statistics and any other nested data structures
            safe_result = convert_numpy_types(result)
            
            # Also save the profiling data as JSON to report_results directory
            json_save_result = orch.save_profiling_json(
                table_name=table_name,
                minimal=minimal,
                explorative=explorative,
                limit=limit
            )
            
            return {
                "success": True,
                "table_name": safe_result.get("table_name", table_name),
                "statistics": safe_result.get("statistics", {}),
                "report_type": safe_result.get("report_type", "unknown"),
                "message": "Use /profile/{table_name}/html endpoint to view the HTML report",
                "json_saved": json_save_result.get("success", False),
                "json_file_path": json_save_result.get("file_path") if json_save_result.get("success") else None
            }
        
        except HTTPException:
            raise
        except Exception as e:
            import traceback as tb
            raise HTTPException(
                status_code=500, 
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": tb.format_exc(),
                    "table_name": table_name
                }
            )
    
    @app.get("/profile/{table_name}/html")
    async def profile_table_html(
        table_name: str,
        minimal: bool = Query(default=False, description="Generate minimal report"),
        explorative: bool = Query(default=True, description="Include explorative analysis"),
        limit: Optional[int] = Query(default=None, description="Limit rows analyzed")
    ):
        """Generate and return HTML profiling report"""
        try:
            orch = get_orchestrator()
            result = orch.profile_table(
                table_name=table_name,
                minimal=minimal,
                explorative=explorative,
                limit=limit
            )
            
            if not result.get("success"):
                raise HTTPException(status_code=400, detail=result.get("error", "Profiling failed"))
            
            html_report = result.get("html_report", "<html><body><h1>Report not generated</h1></body></html>")
            return HTMLResponse(content=html_report)
        
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.get("/view-db-report/{dataset_name}/{filename}")
    async def view_database_report(dataset_name: str, filename: str):
        """Serve database HTML reports directly in browser"""
        try:
            # Get absolute path to report directory
            backend_dir = Path(__file__).parent
            project_root = backend_dir.parent
            report_dir = project_root / "report_results"
            
            if not report_dir.exists():
                raise HTTPException(
                    status_code=404,
                    detail=f"Report directory not found at: {report_dir}"
                )
            
            # Strategy 1: Try exact match first
            matching_dirs = sorted(
                report_dir.glob(f"db_profile_{dataset_name}_*"),
                key=lambda p: p.stat().st_mtime,
                reverse=True
            )
            
            # Strategy 2: If no exact match, try to find directories containing the dataset name
            if not matching_dirs:
                # Extract base name (remove any existing timestamp from dataset_name)
                import re
                base_name = re.sub(r'_\d{8}_\d{6}$', '', dataset_name)
                
                # Look for any directories with db_profile_ prefix containing the base name
                all_db_dirs = sorted(
                    report_dir.glob(f"db_profile_{base_name}*"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True
                )
                matching_dirs = all_db_dirs
            
            if not matching_dirs:
                # Debug: List what directories actually exist
                existing_dirs = [d.name for d in report_dir.iterdir() if d.is_dir() and d.name.startswith('db_profile_')]
                raise HTTPException(
                    status_code=404,
                    detail=f"No HTML reports found for dataset: {dataset_name}. Existing directories: {existing_dirs}"
                )
            
            # Use the most recent directory
            html_dir = matching_dirs[0]
            html_file = html_dir / filename
            
            if not html_file.exists():
                # Debug: List what files exist in the directory
                existing_files = [f.name for f in html_dir.iterdir() if f.is_file()]
                raise HTTPException(
                    status_code=404,
                    detail=f"HTML file not found: {filename}. Available files: {existing_files}"
                )
            
            # Read and return the HTML file
            with open(html_file, 'r', encoding='utf-8') as f:
                html_content = f.read()
            
            return HTMLResponse(content=html_content)
        
        except HTTPException:
            raise
        except Exception as e:
            import traceback
            raise HTTPException(
                status_code=500, 
                detail=f"Error: {str(e)}, Traceback: {traceback.format_exc()}"
            )
    
    @app.post("/profile/database/{dataset_name}")
    async def profile_database(
        dataset_name: str,
        minimal: bool = Query(default=False, description="Generate minimal report (faster)"),
        explorative: bool = Query(default=True, description="Include explorative analysis")
    ):
        """
        Generate ydata-profiling reports for ALL tables in a SQLite database.
        
        Process:
        1. Load db_schema.json for the dataset
        2. For each table in schema (SEQUENTIAL, not parallel):
            - Execute SELECT * FROM table_name
            - Convert to pandas DataFrame
            - Run ydata-profiling
            - Extract profiling metadata as JSON
        3. Merge all table outputs into ONE JSON file
        
        Output:
            Saves to: report_results/db_ydata_profile_{dataset_name}_{timestamp}.json
            Structure: {
                "dataset_type": "sqlite_db",
                "dataset_name": "...",
                "profiled_at": "...",
                "total_tables": N,
                "tables": {
                    "table_name": { profiling_metadata }
                }
            }
        """
        try:
            from backend.services.schema_extractor import RelationalSchemaExtractor
            import sqlite3
            from ydata_profiling import ProfileReport
            
            # Find project root and required paths
            backend_dir = Path(__file__).resolve().parent
            project_root = backend_dir.parent
            uploads_dir = project_root / "data" / "uploads"
            schemas_dir = project_root / "data" / "schemas"
            report_dir = project_root / "report_results"
            report_dir.mkdir(parents=True, exist_ok=True)
            
            # Find the database file
            db_file = None
            for ext in ['.db', '.sqlite', '.sqlite3']:
                candidate = uploads_dir / f"{dataset_name}{ext}"
                if candidate.exists():
                    db_file = candidate
                    break
            
            if not db_file:
                raise HTTPException(
                    status_code=404,
                    detail=f"Database file not found: {dataset_name}"
                )
            
            # Load schema from db_schema.json
            schema_files = list(schemas_dir.glob(f"db_schema_{dataset_name}_*.json"))
            if not schema_files:
                raise HTTPException(
                    status_code=404,
                    detail=f"Schema file not found. Please extract schema first using /relational/schema/extract"
                )
            
            # Use the most recent schema file
            schema_file = max(schema_files, key=lambda p: p.stat().st_mtime)
            
            with open(schema_file, 'r', encoding='utf-8') as f:
                schema_data = json.load(f)
            
            tables_schema = schema_data.get("tables", {})
            if not tables_schema:
                raise HTTPException(
                    status_code=400,
                    detail="Schema contains no tables"
                )
            
            # Connect to database
            conn = sqlite3.connect(str(db_file))
            
            # Create directory for HTML reports with SESSION ID ONLY
            session_id = uuid.uuid4().hex[:12]
            html_dir = report_dir / f"{session_id}_db_profile_{dataset_name}"
            html_dir.mkdir(parents=True, exist_ok=True)
            
            # Profile each table SEQUENTIALLY
            profiling_results = {}
            profiled_tables = []
            failed_tables = []
            html_files = {}
            
            for table_name, table_info in tables_schema.items():
                try:
                    # Load table data as DataFrame
                    df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
                    
                    if df.empty:
                        failed_tables.append({
                            "table": table_name,
                            "reason": "Table is empty"
                        })
                        continue
                    
                    # Generate ydata-profiling report
                    profile = ProfileReport(
                        df,
                        title=f"Profile: {dataset_name} - {table_name}",
                        minimal=minimal,
                        explorative=explorative,
                        samples={"head": 10, "tail": 10},
                        correlations={
                            "auto": {"calculate": explorative},
                            "pearson": {"calculate": explorative},
                            "spearman": {"calculate": explorative},
                            "kendall": {"calculate": False},
                            "phi_k": {"calculate": False},
                            "cramers": {"calculate": False}
                        },
                        interactions={"continuous": explorative, "targets": []},
                        missing_diagrams={"bar": True, "matrix": True, "heatmap": True}
                    )
                    
                    # Generate HTML report for this table
                    html_report = profile.to_html()
                    html_filename = f"{table_name}.html"
                    html_filepath = html_dir / html_filename
                    
                    with open(html_filepath, 'w', encoding='utf-8') as f:
                        f.write(html_report)
                    
                    html_files[table_name] = html_filename
                    
                    # Build COMPREHENSIVE PROFILE using DataProfiler (same format as Titanic CSV)
                    from backend.agents.agents import DataProfiler
                    profiler = DataProfiler(db_path=str(db_file))  # Pass db_path to constructor
                    comprehensive_profile = profiler._build_comprehensive_profile(
                        df=df,
                        table_name=table_name,
                        timestamp=datetime.now().isoformat(),
                        minimal=minimal
                    )
                    
                    print(f"[DB-PROFILE] Table {table_name}: Built comprehensive profile with {len(comprehensive_profile.get('columns', {}))} columns")
                    
                    # Store COMPREHENSIVE profiling data in STANDARDIZED FORMAT (Titanic format)
                    # Keep legacy fields for backward compatibility with frontend
                    profiling_results[table_name] = {
                        "success": True,
                        "table_name": table_name,  # Legacy field for frontend
                        "row_count": len(df),  # Legacy field for frontend
                        "column_count": len(df.columns),  # Legacy field for frontend
                        "html_report": html_filename,  # Legacy field for HTML reports
                        "profile_data": comprehensive_profile  # SAME FORMAT AS TITANIC CSV
                    }
                    
                    profiled_tables.append(table_name)
                    
                except Exception as e:
                    import traceback
                    error_msg = str(e)
                    
                    # Store error in STANDARDIZED FORMAT
                    profiling_results[table_name] = {
                        "success": False,
                        "error": error_msg,
                        "traceback": traceback.format_exc()
                    }
                    
                    failed_tables.append({
                        "table": table_name,
                        "reason": error_msg,
                        "traceback": traceback.format_exc()
                    })
            
            conn.close()
            
            # Generate master HTML index with links to all table reports
            master_html = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Database Profile: {dataset_name}</title>
    <style>
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            margin: 0;
            padding: 20px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
            background: white;
            border-radius: 15px;
            padding: 40px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
        }}
        h1 {{
            color: #667eea;
            margin-bottom: 10px;
            font-size: 2.5rem;
        }}
        .subtitle {{
            color: #666;
            margin-bottom: 30px;
            font-size: 1.1rem;
        }}
        .summary {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 40px;
        }}
        .metric {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 25px;
            border-radius: 10px;
            text-align: center;
        }}
        .metric-value {{
            font-size: 2.5rem;
            font-weight: bold;
            margin-bottom: 5px;
        }}
        .metric-label {{
            font-size: 0.9rem;
            opacity: 0.9;
        }}
        .section {{
            margin-bottom: 40px;
        }}
        .section-title {{
            font-size: 1.8rem;
            color: #333;
            margin-bottom: 20px;
            border-bottom: 3px solid #667eea;
            padding-bottom: 10px;
        }}
        .table-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
            gap: 20px;
        }}
        .table-card {{
            border: 2px solid #e0e0e0;
            border-radius: 10px;
            padding: 20px;
            transition: all 0.3s ease;
            background: white;
        }}
        .table-card:hover {{
            border-color: #667eea;
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.3);
            transform: translateY(-5px);
        }}
        .table-card h3 {{
            color: #667eea;
            margin-top: 0;
            font-size: 1.4rem;
            margin-bottom: 15px;
        }}
        .table-info {{
            color: #666;
            font-size: 0.9rem;
            margin-bottom: 15px;
        }}
        .table-info span {{
            display: block;
            margin-bottom: 5px;
        }}
        .btn {{
            display: inline-block;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 12px 24px;
            text-decoration: none;
            border-radius: 5px;
            font-weight: bold;
            transition: all 0.3s ease;
        }}
        .btn:hover {{
            transform: scale(1.05);
            box-shadow: 0 5px 15px rgba(102, 126, 234, 0.4);
        }}
        .failed-tables {{
            background: #fff3cd;
            border-left: 4px solid #ffc107;
            padding: 15px;
            margin-top: 20px;
            border-radius: 5px;
        }}
        .failed-tables h4 {{
            color: #856404;
            margin-top: 0;
        }}
        .footer {{
            text-align: center;
            margin-top: 40px;
            padding-top: 20px;
            border-top: 1px solid #e0e0e0;
            color: #999;
            font-size: 0.9rem;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>📊 Database Profile Report</h1>
        <p class="subtitle">Database: <strong>{dataset_name}</strong> | Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        
        <div class="summary">
            <div class="metric">
                <div class="metric-value">{len(tables_schema)}</div>
                <div class="metric-label">Total Tables</div>
            </div>
            <div class="metric">
                <div class="metric-value">{len(profiled_tables)}</div>
                <div class="metric-label">✅ Profiled</div>
            </div>
            <div class="metric">
                <div class="metric-value">{len(failed_tables)}</div>
                <div class="metric-label">❌ Failed</div>
            </div>
        </div>
        
        <div class="section">
            <h2 class="section-title">📋 Table Reports</h2>
            <div class="table-grid">
"""
            
            # Add cards for successfully profiled tables
            for table_name in profiled_tables:
                table_data = profiling_results[table_name]
                row_count = table_data['row_count']
                col_count = table_data['column_count']
                html_file = html_files[table_name]
                
                # Create absolute URL to backend endpoint for viewing
                view_url = f"http://localhost:8000/view-db-report/{dataset_name}/{html_file}"
                
                master_html += f"""
                <div class="table-card">
                    <h3>📊 {table_name}</h3>
                    <div class="table-info">
                        <span><strong>Rows:</strong> {row_count:,}</span>
                        <span><strong>Columns:</strong> {col_count}</span>
                    </div>
                    <a href="{view_url}" class="btn" target="_blank">
                        View Detailed Report →
                    </a>
                </div>
"""
            
            master_html += """
            </div>
        </div>
"""
            
            # Add failed tables section if any
            if failed_tables:
                master_html += """
        <div class="section">
            <div class="failed-tables">
                <h4>⚠️ Failed Tables</h4>
                <ul>
"""
                for failure in failed_tables:
                    master_html += f"<li><strong>{failure['table']}:</strong> {failure['reason']}</li>\n"
                
                master_html += """
                </ul>
            </div>
        </div>
"""
            
            master_html += f"""
        <div class="footer">
            Generated by ydata-profiling | Mode: {'Minimal' if minimal else 'Full'} | Correlations: {'Enabled' if explorative else 'Disabled'}
        </div>
    </div>
</body>
</html>
"""
            
            # Save master HTML
            master_html_path = html_dir / "index.html"
            with open(master_html_path, 'w', encoding='utf-8') as f:
                f.write(master_html)
            
            # Merge into ONE JSON file - using SESSION ID ONLY
            output_filename = f"{session_id}_db_ydata_profile_{dataset_name}.json"
            output_path = report_dir / output_filename
            
            merged_output = {
                "dataset_type": "sqlite_db",
                "dataset_name": dataset_name,
                "database_file": str(db_file.name),
                "profiled_at": datetime.now().isoformat(),
                "total_tables": len(tables_schema),
                "profiled_tables_count": len(profiled_tables),
                "failed_tables_count": len(failed_tables),
                "profiled_tables": profiled_tables,
                "failed_tables": failed_tables,
                "minimal_mode": minimal,
                "explorative_mode": explorative,
                "html_report_dir": str(html_dir.relative_to(project_root)),
                "html_master_file": "index.html",
                "tables": profiling_results
            }
            
            # Save merged JSON with proper serialization
            def json_serializer(obj):
                """Custom JSON serializer for objects not serializable by default json code"""
                if isinstance(obj, (datetime, pd.Timestamp)):
                    return obj.isoformat()
                elif isinstance(obj, Path):
                    return str(obj)
                elif isinstance(obj, (np.integer, np.floating)):
                    return obj.item()
                elif isinstance(obj, np.ndarray):
                    return obj.tolist()
                elif pd.isna(obj):
                    return None
                elif hasattr(obj, '__dict__'):
                    return str(obj)
                return str(obj)
            
            try:
                with open(output_path, 'w', encoding='utf-8') as f:
                    json.dump(merged_output, f, indent=2, default=json_serializer)
                print(f"[DB-PROFILE] Successfully saved merged JSON to {output_path}")
            except Exception as json_error:
                print(f"[DB-PROFILE] ERROR: Failed to save JSON: {json_error}")
                import traceback
                print(traceback.format_exc())
                raise HTTPException(
                    status_code=500,
                    detail=f"Failed to save profiling results: {str(json_error)}"
                )
            
            # Return success response
            return {
                "success": True,
                "dataset_name": dataset_name,
                "dataset_type": "sqlite_db",
                "total_tables": len(tables_schema),
                "profiled_tables": profiled_tables,
                "profiled_count": len(profiled_tables),
                "failed_tables": failed_tables,
                "failed_count": len(failed_tables),
                "output_file": output_filename,
                "output_path": str(output_path.relative_to(project_root)),
                "html_report_dir": str(html_dir.relative_to(project_root)),
                "html_master_file": "index.html",
                "message": f"Database profiling complete: {len(profiled_tables)}/{len(tables_schema)} tables profiled successfully"
            }
            
        except HTTPException:
            raise
        except Exception as e:
            import traceback
            raise HTTPException(
                status_code=500,
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": traceback.format_exc()
                }
            )
    
    @app.get("/summary/{table_name}")
    async def get_quick_summary(table_name: str):
        """Get quick statistics summary"""
        try:
            orch = get_orchestrator()
            summary = orch.get_quick_summary(table_name)
            return summary
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.post("/analyze/{table_name}")
    async def analyze_data_quality(
        table_name: str,
        full_dataset: bool = Query(default=True, description="Analyze entire dataset (True) or sample (False)"),
        sample_size: Optional[int] = Query(default=None, description="Number of rows to sample (None = full dataset)")
    ):
        """
        Perform AI-powered data quality analysis on dataset
        
        Uses Azure OpenAI to:
        - Detect anomalies across dataset
        - Classify data quality issues
        - Generate quantitative recommendations
        - Calculate quality score
        
        Args:
            table_name: Name of the table to analyze
            full_dataset: If True (default), analyzes entire dataset
            sample_size: Optional row limit (None = analyze everything)
        
        Returns:
            Quality score, anomalies, issues, and recommendations
        """
        try:
            orch = get_orchestrator()
            
            # Use None for full dataset analysis
            actual_sample_size = None if full_dataset else sample_size
            
            result = orch.analyze_data_quality(
                table_name=table_name,
                sample_size=actual_sample_size
            )
            
            if not result.get("success"):
                raise HTTPException(
                    status_code=400, 
                    detail=result.get("error", "Analysis failed")
                )
            
            # Convert any numpy types in the result
            safe_result = convert_numpy_types(result)
            return safe_result
        
        except HTTPException:
            raise
        except Exception as e:
            import traceback as tb
            raise HTTPException(
                status_code=500, 
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": tb.format_exc(),
                    "table_name": table_name
                }
            )
    
    @app.get("/datasets")
    async def list_datasets():
        """List all available datasets in data/uploads and data/transformations"""
        try:
            datasets = []
            
            for folder_name in ["uploads","transformations"]:
                folder_path = data_root / folder_name
                if not folder_path.exists():
                    continue
                
                for file_path in folder_path.iterdir():
                    if file_path.is_file() and file_path.suffix.lower() in ['.csv', '.xlsx', '.xls', '.db', '.sqlite', '.sqlite3']:
                        # Calculate file size in MB
                        size_bytes = file_path.stat().st_size
                        size_mb = size_bytes / (1024 * 1024)
                        
                        # Determine file type based on extension
                        file_ext = file_path.suffix.lower()
                        if file_ext in ['.db', '.sqlite', '.sqlite3']:
                            file_type = 'sqlite_db'
                        elif file_ext == '.csv':
                            file_type = 'csv'
                        elif file_ext in ['.xlsx', '.xls']:
                            file_type = 'xlsx'
                        else:
                            file_type = 'unknown'
                        
                        # Format upload date
                        from datetime import datetime
                        modified_timestamp = file_path.stat().st_mtime
                        upload_date = datetime.fromtimestamp(modified_timestamp).strftime('%Y-%m-%d %H:%M:%S')
                        
                        datasets.append({
                            "name": file_path.stem,
                            "filename": file_path.name,
                            "type": file_type,  # Added file type
                            "source": folder_name,  # Changed from 'location' to 'source'
                            "size_bytes": size_bytes,
                            "size_mb": size_mb,  # Added for frontend display
                            "modified": modified_timestamp,
                            "upload_date": upload_date  # Added formatted date for frontend
                        })
            
            return {
                "success": True,
                "count": len(datasets),
                "datasets": sorted(datasets, key=lambda x: x['modified'], reverse=True)
            }
        
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.get("/tables")
    async def list_tables():
        """List all tables in the SQLite database"""
        try:
            orch = get_orchestrator()
            return orch.list_tables()
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.delete("/cleanup-old-transformations")
    async def cleanup_old_transformations(keep_latest: int = Query(default=3)):
        """Cleanup old transformation files, keeping only the latest N versions"""
        try:
            transformations_dir = data_root / "transformations"
            if not transformations_dir.exists():
                return {"success": True, "message": "No transformations directory found", "deleted": 0}
            
            # Group files by base name
            from collections import defaultdict
            file_groups = defaultdict(list)
            
            for file_path in transformations_dir.iterdir():
                if file_path.is_file() and file_path.suffix.lower() in ['.csv', '.xlsx', '.xls']:
                    # Extract base name (before timestamp)
                    base_name = re.sub(r'_\d{8}_\d{6}', '', file_path.stem)
                    file_groups[base_name].append(file_path)
            
            deleted_count = 0
            deleted_files = []
            
            # For each group, keep only the latest N files
            for base_name, files in file_groups.items():
                if len(files) <= keep_latest:
                    continue
                
                # Sort by modification time (newest first)
                sorted_files = sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)
                
                # Delete older files
                for old_file in sorted_files[keep_latest:]:
                    old_file.unlink()
                    deleted_files.append(old_file.name)
                    deleted_count += 1
            
            return {
                "success": True,
                "deleted": deleted_count,
                "files": deleted_files,
                "message": f"Deleted {deleted_count} old transformation files"
            }
        
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.delete("/cleanup-all-transformations")
    async def cleanup_all_transformations():
        """Delete all transformation files"""
        try:
            transformations_dir = data_root / "transformations"
            if not transformations_dir.exists():
                return {"success": True, "message": "No transformations directory found", "deleted": 0}
            
            deleted_count = 0
            deleted_files = []
            
            for file_path in transformations_dir.iterdir():
                if file_path.is_file():
                    file_path.unlink()
                    deleted_files.append(file_path.name)
                    deleted_count += 1
            
            return {
                "success": True,
                "deleted": deleted_count,
                "files": deleted_files,
                "message": f"Deleted all {deleted_count} transformation files"
            }
        
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    # NOTE: The following endpoints are complex and contain substantial business logic
    # They are imported here from the original main.py to maintain functionality
    # TODO: These should be refactored into proper service methods in future iterations
    
    # For now, we'll just create placeholder endpoints for the most critical ones
    
    @app.get("/get-dataset-data/{dataset_name}")
    async def get_dataset_data(dataset_name: str, limit: Optional[int] = Query(default=100)):
        """Get dataset data"""
        try:
            df = load_dataset_from_file(dataset_name, data_root, limit=limit)
            # Convert NaN to None for JSON serialization and use convert_numpy_types for all values
            data_dict = {
                "success": True,
                "dataset_name": dataset_name,
                "shape": list(df.shape),
                "columns": df.columns.tolist(),
                "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
                "data": df.where(pd.notnull(df), None).to_dict(orient='records')
            }
            # Recursively convert all numpy/pandas types to native Python types
            return convert_numpy_types(data_dict)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.get("/get-table-data/{table_name}")
    async def get_table_data(table_name: str):
        """Get table data from database"""
        try:
            orch = get_orchestrator()
            return orch.get_table_data(table_name)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    @app.get("/debug/config")
    async def debug_config():
        """Debug endpoint to check configuration"""
        from backend.config import get_settings
        settings = get_settings()
        
        return {
            "azure_openai_configured": azure_service.is_configured(),
            "api_version": settings.API_VERSION,
            "upload_dir": settings.UPLOAD_DIR,
            "transformations_dir": settings.TRANSFORMATIONS_DIR
        }
    
    # ==================== ADQA RECOMMENDATIONS ====================
    
    @app.post("/generate-recommendations/{dataset_name}")
    async def generate_recommendations(
        dataset_name: str,
        use_cache: bool = Query(default=True, description="Use cached recommendations if available")
    ):
        """
        Generate ADQA recommendations for a dataset
        
        Args:
            dataset_name: Name of the dataset
            use_cache: Whether to use cached results
        
        Returns:
            ADQA recommendations with transformations
        """
        try:
            orch = get_orchestrator()
            
            # Generate recommendations using the orchestrator
            result = orch.generate_adqa_recommendations(
                table_name=dataset_name,
                use_cache=use_cache
            )
            
            if not result.get("success"):
                raise HTTPException(
                    status_code=400,
                    detail=result.get("error", "Failed to generate recommendations")
                )
            
            # Convert numpy types
            safe_result = convert_numpy_types(result)
            return safe_result
            
        except HTTPException:
            raise
        except Exception as e:
            import traceback as tb
            raise HTTPException(
                status_code=500,
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": tb.format_exc(),
                    "dataset_name": dataset_name
                }
            )
    
    # ==================== TRANSFORMATION ENDPOINTS ====================
    
    @app.post("/transform")
    async def apply_transformation(
        dataset_name: str = Query(..., description="Name of the dataset"),
        transformation_code: str = Query(..., description="Python transformation code"),
        transformation_type: str = Query(default="custom", description="Type of transformation")
    ):
        """
        Apply a single transformation to a dataset
        
        Args:
            dataset_name: Name of the source dataset
            transformation_code: Python code to execute
            transformation_type: Type of transformation
        
        Returns:
            Result with transformed dataset name
        """
        try:
            orch = get_orchestrator()
            
            result = orch.apply_transformation(
                table_name=dataset_name,
                transformation_code=transformation_code,
                transformation_type=transformation_type
            )
            
            if not result.get("success"):
                raise HTTPException(
                    status_code=400,
                    detail=result.get("error", "Transformation failed")
                )
            
            safe_result = convert_numpy_types(result)
            return safe_result
            
        except HTTPException:
            raise
        except Exception as e:
            import traceback as tb
            raise HTTPException(
                status_code=500,
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": tb.format_exc()
                }
            )
    
    @app.post("/transform-all")
    async def apply_all_transformations(
        dataset_name: str = Query(..., description="Name of the dataset"),
        transformations: List[str] = Query(..., description="List of transformation codes")
    ):
        """
        Apply multiple transformations sequentially
        
        Args:
            dataset_name: Name of the source dataset
            transformations: List of Python transformation codes
        
        Returns:
            Result with final transformed dataset name
        """
        try:
            orch = get_orchestrator()
            
            result = orch.apply_all_transformations(
                table_name=dataset_name,
                transformations=transformations
            )
            
            if not result.get("success"):
                raise HTTPException(
                    status_code=400,
                    detail=result.get("error", "Transformations failed")
                )
            
            safe_result = convert_numpy_types(result)
            return safe_result
            
        except HTTPException:
            raise
        except Exception as e:
            import traceback as tb
            raise HTTPException(
                status_code=500,
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": tb.format_exc()
                }
            )

    @app.post("/ai-analyze-from-metadata")
    async def ai_analyze_from_metadata(
        metadata_json_path: str = Query(..., description="Path to comprehensive metadata JSON file")
    ):
        """
        Generate AI quality analysis from comprehensive metadata JSON (no database access).
        Uses the AIAnalyzer class from agents.py for analysis.
        
        Analyzes metadata statistics to generate:
        - Quality score
        - Anomalies (missing values, type mismatches, high cardinality)
        - Quality issues by category
        - Prioritized recommendations
        
        Saves results to profiling_results/ folder as JSON.
        
        Args:
            metadata_json_path: Path to comprehensive metadata JSON file
            
        Returns:
            AI analysis results with quality insights
        """
        try:
            from backend.agents.agents import AIAnalyzer
            
            # Create AIAnalyzer instance (db_path not needed for metadata analysis)
            analyzer = AIAnalyzer(db_path="backend/my_database.db")
            
            # Call the analyze_from_metadata_json method
            result = analyzer.analyze_from_metadata_json(metadata_json_path)
            
            return result
            
        except Exception as e:
            import traceback as tb
            raise HTTPException(
                status_code=500,
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": tb.format_exc()
                }
            )
    
    @app.post("/ai-analyze-database")
    async def ai_analyze_database(
        db_profile_path: str = Query(..., description="Path to db_ydata_profile JSON file"),
        db_schema_path: str = Query(..., description="Path to db_schema JSON file")
    ):
        """
        Generate AI quality analysis for SQLite database from profiling and schema metadata.
        
        Performs per-table independent analysis with schema context:
        - Analyzes each table separately (NO cross-table assumptions)
        - Uses schema constraints (PRIMARY KEY, FOREIGN KEY, NOT NULL)
        - Provides table-wise quality scores and column-level observations
        - Does NOT hallucinate relationships beyond explicit foreign keys
        
        Saves results to profiling_results/db_ai_analysis_{name}_{timestamp}.json
        
        Args:
            db_profile_path: Path to db_ydata_profile_*.json file
            db_schema_path: Path to db_schema_*.json file
            
        Returns:
            Table-wise AI analysis results with quality insights
        """
        try:
            from backend.agents.agents import AIAnalyzer
            from pathlib import Path
            from urllib.parse import unquote
            import logging
            
            # Configure logging
            logging.basicConfig(level=logging.DEBUG)
            logger = logging.getLogger(__name__)
            
            logger.info("=" * 80)
            logger.info("[API] Starting database AI analysis")
            logger.info(f"[API] Raw Profile path: {db_profile_path}")
            logger.info(f"[API] Raw Schema path: {db_schema_path}")
            
            # URL decode the paths (handles %3A, %5C, + signs, etc.)
            db_profile_path = unquote(db_profile_path)
            db_schema_path = unquote(db_schema_path)
            
            logger.info(f"[API] Decoded Profile path: {db_profile_path}")
            logger.info(f"[API] Decoded Schema path: {db_schema_path}")
            
            # Normalize Windows paths and resolve to absolute paths
            profile_path_obj = Path(db_profile_path).resolve()
            schema_path_obj = Path(db_schema_path).resolve()
            
            logger.info(f"[API] Normalized Profile path: {profile_path_obj}")
            logger.info(f"[API] Normalized Schema path: {schema_path_obj}")
            
            # Validate paths exist
            if not profile_path_obj.exists():
                error_msg = f"Database profile JSON not found: {profile_path_obj}"
                logger.error(f"[API] {error_msg}")
                raise HTTPException(
                    status_code=404,
                    detail=error_msg
                )
            
            if not schema_path_obj.exists():
                error_msg = f"Database schema JSON not found: {schema_path_obj}"
                logger.error(f"[API] {error_msg}")
                raise HTTPException(
                    status_code=404,
                    detail=error_msg
                )
            
            logger.info("[API] Both files exist - proceeding with analysis")
            
            # Create AIAnalyzer instance
            analyzer = AIAnalyzer(db_path="backend/my_database.db")
            logger.info("[API] AIAnalyzer instance created")
            
            # Call the database analysis method with string paths
            result = analyzer.analyze_database_from_metadata(
                str(profile_path_obj), 
                str(schema_path_obj)
            )
            
            logger.info(f"[API] Analysis completed - Success: {result.get('success', False)}")
            
            if not result.get("success"):
                error_detail = result.get("error", "Unknown error")
                logger.error(f"[API] Analysis failed: {error_detail}")
                raise HTTPException(
                    status_code=500,
                    detail=result
                )
            
            logger.info("[API] Returning successful result")
            return result
            
        except HTTPException:
            raise
        except Exception as e:
            import traceback as tb
            import logging
            logger = logging.getLogger(__name__)
            
            error_trace = tb.format_exc()
            logger.error("=" * 80)
            logger.error(f"[API] EXCEPTION in ai_analyze_database:")
            logger.error(f"[API] Error type: {type(e).__name__}")
            logger.error(f"[API] Error message: {str(e)}")
            logger.error(f"[API] Traceback:\n{error_trace}")
            logger.error("=" * 80)
            
            raise HTTPException(
                status_code=500,
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": error_trace
                }
            )
    
    @app.post("/rag-analysis")
    async def rag_analysis(
        metadata_json_path: str = Query(..., description="Path to comprehensive metadata JSON file"),
        ai_analysis_json_path: str = Query(None, description="Optional path to AI Analysis results JSON"),
        requirements: str = Query(None, description="Optional user requirements text")
    ):
        """
        Generate intelligent RAG recommendations using multi-agent system.
        
        Combines:
        1. Comprehensive metadata (statistics, type hints)
        2. AI Analysis quality insights (if provided)
        3. User requirements (if provided)
        
        Returns intelligent recommendations with code examples.
        """
        try:
            from backend.agents.multi_agent_rag import MultiAgentRAGOrchestrator
            from backend.services.azure_openai_service import get_azure_openai_service
            
            import json
            from pathlib import Path
            
            print(f"[RAG-ANALYSIS] Starting RAG analysis")
            print(f"[RAG-ANALYSIS] Metadata path: {metadata_json_path}")
            print(f"[RAG-ANALYSIS] AI Analysis path: {ai_analysis_json_path}")
            print(f"[RAG-ANALYSIS] Requirements provided: {requirements is not None}")
            
            # 1. Read comprehensive metadata JSON
            metadata_path = Path(metadata_json_path)
            if not metadata_path.exists():
                raise HTTPException(status_code=404, detail=f"Metadata JSON not found: {metadata_json_path}")
            
            with open(metadata_path, 'r', encoding='utf-8') as f:
                comprehensive_metadata = json.load(f)
            
            print(f"[RAG-ANALYSIS] Metadata loaded successfully")
            
            # 2. Read AI Analysis results JSON (optional)
            ai_analysis_results = None
            if ai_analysis_json_path:
                ai_path = Path(ai_analysis_json_path)
                if ai_path.exists():
                    with open(ai_path, 'r', encoding='utf-8') as f:
                        ai_analysis_results = json.load(f)
                    print(f"[RAG-ANALYSIS] AI Analysis loaded successfully")
                else:
                    print(f"[RAG-ANALYSIS] WARNING: AI Analysis JSON not found at {ai_analysis_json_path}")
            
            # 3. Get Azure OpenAI service
            azure_service = get_azure_openai_service()
            
            print(f"[RAG-ANALYSIS] Azure service configuration check...")
            print(f"[RAG-ANALYSIS] Service configured: {azure_service.is_configured()}")
            print(f"[RAG-ANALYSIS] Client present: {azure_service.client is not None}")
            
            if not azure_service.is_configured():
                error_msg = "Azure OpenAI service not configured. Please check environment variables: AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_DEPLOYMENT"
                print(f"[RAG-ANALYSIS] ERROR: {error_msg}")
                raise HTTPException(
                    status_code=500,
                    detail=error_msg
                )
            
            print(f"[RAG-ANALYSIS] ✓ Azure service configured")
            
            # 4. Initialize Multi-Agent Orchestrator
            orchestrator = MultiAgentRAGOrchestrator(azure_client=azure_service.client)
            
            # 5. Generate recommendations using multi-agent system
            print(f"[RAG-ANALYSIS] Generating recommendations with multi-agent system")
            result_json = orchestrator.generate_recommendations(
                comprehensive_metadata=comprehensive_metadata,
                ai_analysis_results=ai_analysis_results,
                client_requirements=requirements
            )
            
            print(f"[RAG-ANALYSIS] Recommendations generated successfully")
            
            # 6. Parse and validate JSON
            try:
                parsed = json.loads(result_json)
                if not isinstance(parsed, dict):
                    return {
                        "success": False,
                        "updated_json": result_json,
                        "warning": "LLM output is not valid JSON structure."
                    }
            except Exception as parse_error:
                print(f"[RAG-ANALYSIS] WARNING: Could not parse JSON: {parse_error}")
                return {
                    "success": False,
                    "updated_json": result_json,
                    "warning": f"Could not parse recommendations JSON: {parse_error}"
                }
            
            # 7. Save to final_recommendations folder
            backend_dir = Path(__file__).resolve().parent
            project_root = backend_dir.parent
            recommendations_dir = project_root / "final_recommendations"
            recommendations_dir.mkdir(exist_ok=True, parents=True)
            
            # Extract dataset name - handle both database and single-table cases
            # For databases: use 'dataset_name' field (from db_ydata_profile JSON)
            # For single-table (CSV/Excel): use 'metadata_info.table_name' field
            dataset_type = comprehensive_metadata.get('dataset_type', 'single_table')
            
            # Try multiple approaches to get a valid dataset_name
            dataset_name = 'unknown'
            
            # Approach 1: Check for direct dataset_name field (preferred for databases)
            if comprehensive_metadata.get('dataset_name'):
                dataset_name = comprehensive_metadata.get('dataset_name')
            # Approach 2: Check for database_name field (alternative for databases)
            elif comprehensive_metadata.get('database_name'):
                dataset_name = comprehensive_metadata.get('database_name')
            # Approach 3: Check for table_name in metadata_info (for single-table)
            elif comprehensive_metadata.get('metadata_info', {}).get('table_name'):
                dataset_name = comprehensive_metadata.get('metadata_info', {}).get('table_name')
            # Approach 4: Check for database_file field (fallback for databases)
            elif comprehensive_metadata.get('database_file'):
                # Extract filename without extension if it ends with .db
                db_file = comprehensive_metadata.get('database_file', 'unknown')
                dataset_name = db_file.replace('.db', '').replace('.sqlite', '').replace('.sqlite3', '')
            
            # Fallback: if still 'unknown', try to extract from tables
            if dataset_name == 'unknown' and 'tables' in comprehensive_metadata:
                # Database with tables but no explicit name - use first table name as fallback
                first_table = next(iter(comprehensive_metadata.get('tables', {}).keys()), None)
                if first_table:
                    dataset_name = f"db_{first_table}"
            
            from datetime import datetime
            session_id = uuid.uuid4().hex[:12]
            filename = f"{session_id}_{dataset_name}_final_recommendations.json"
            file_path = recommendations_dir / filename
            
            print(f"[RAG-ANALYSIS] Final dataset_name used for filename: {dataset_name}")
            print(f"[RAG-ANALYSIS] Generated filename: {filename}")
            
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(parsed, f, indent=2, ensure_ascii=False)
            
            print(f"[RAG-ANALYSIS] Saved to: {file_path}")
            
            return {
                "success": True,
                "message": "ADQA recommendations generated successfully",
                "updated_json": result_json,
                "json_file": str(file_path),
                "filename": filename
            }
        
        except HTTPException:
            raise
        except Exception as e:
            import traceback as tb
            print(f"[RAG-ANALYSIS] ERROR: {e}")
            print(tb.format_exc())
            raise HTTPException(
                status_code=500,
                detail={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "traceback": tb.format_exc()
                }
            )




