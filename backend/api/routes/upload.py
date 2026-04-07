from fastapi import APIRouter, UploadFile, File, HTTPException, Query, Body, Form
from pathlib import Path
import shutil
import re
import pandas as pd
import uuid
import tempfile
import logging
import sqlite3
from backend.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/upload")
# --- New endpoint: Run SQL query on temp uploaded DB and save result as CSV (no DB stored) ---


@router.post("/sql_query_to_csv_temp")
async def sql_query_to_csv_temp(
    file: UploadFile = File(...),
    sql_query: str = Form(...)
):
    """
    Accept a SQLite DB file and a SQL query, run the query, save result as CSV in uploads, and delete the temp DB file.
    The DB file is NOT stored in uploads.
    """
    backend_dir = Path(__file__).resolve().parent.parent.parent
    project_root = backend_dir.parent
    uploads_dir = project_root / "data" / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    
    # Save DB to temp file
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name
    
    try:
        conn = sqlite3.connect(tmp_path)
        df = pd.read_sql_query(sql_query, conn)
        conn.close()
        
        # Save result as CSV
        csv_name = f"query_result_{uuid.uuid4().hex[:8]}.csv"
        csv_path = uploads_dir / csv_name
        df.to_csv(csv_path, index=False)
        
        return {"success": True, "csv_file": csv_name, "row_count": len(df), "columns": list(df.columns)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"SQL query failed: {str(e)}") from e
    finally:
        Path(tmp_path).unlink(missing_ok=True)
# from fastapi import APIRouter, UploadFile, File, HTTPException, Query
# from pathlib import Path
# import shutil
# import re
# import pandas as pd
# from datetime import datetime

# from fastapi import Body
from backend.models.db_extraction import (
    DatabaseConnectionRequest,
    DatabaseConnectionResponse,
    TablePreviewRequest,
    ExtractAndSaveRequest,
    ExtractAndSaveResponse
)
from backend.services.db_connector_service import DatabaseConnectorService

# Initialize database connector service
settings = get_settings()
db_connector = DatabaseConnectorService(
    upload_dir=str(Path(__file__).resolve().parent.parent.parent.parent / "data" / "uploads")
)


# ==================== DATABASE CONNECTION ENDPOINTS ====================

@router.post("/test-connection", response_model=DatabaseConnectionResponse)
async def test_database_connection(request: DatabaseConnectionRequest):
    """
    Test database connection and retrieve list of tables.
    
    Supports:
    - SQLite databases (.db, .sqlite, .sqlite3) with optional password protection
    - Azure SQL databases with SQL Authentication or Azure AD authentication
    
    Returns table list if successful.
    """
    try:
        db_type = request.db_type.lower()
        schema_data = None  # Initialize for all database types
        
        if db_type == "sqlite":
            # SQLite connection
            success, message, tables = db_connector.test_connection(
                db_path=request.db_path,
                db_password=request.db_password
            )
        
        elif db_type == "azure_sql":
            # Azure SQL connection
            success, message, tables = db_connector.test_azure_sql_connection(
                server=request.db_server,
                database=request.db_name,
                username=request.db_username,
                password=request.db_password,
                schema=request.db_schema or "dbo",
                driver=request.db_driver,
                auth_mode=request.db_auth_mode or "SQL Authentication"
            )
        
        elif db_type == "sql_server":
            # SQL Server connection
            success, message, tables = db_connector.test_sql_server_connection(
                host=request.sql_server_host,
                port=request.sql_server_port or "1433",
                database=request.sql_server_database,
                username=request.sql_server_username,
                password=request.sql_server_password,
                schema=request.sql_server_schema or "dbo",
                driver=request.sql_server_driver,
                encrypt=request.sql_server_encrypt if request.sql_server_encrypt is not None else True,
                trust_cert=request.sql_server_trust_cert if request.sql_server_trust_cert is not None else False,
                timeout=request.sql_server_timeout or 30
            )
            schema_data = None  # SQL Server doesn't return schema yet
        
        elif db_type == "snowflake":
            # Snowflake connection - extract schema for all tables (like Azure SQL)
            success, message, tables, schema_data = db_connector.test_snowflake_connection(
                account=request.snowflake_account,
                user=request.snowflake_user,
                password=request.snowflake_password,
                warehouse=request.snowflake_warehouse,
                database=request.snowflake_database,
                schema=request.snowflake_schema or "PUBLIC",
                role=request.snowflake_role,
                authenticator=request.snowflake_authenticator or "snowflake"
            )
        
        else:
            return DatabaseConnectionResponse(
                success=False,
                message=f"Unsupported database type: {request.db_type}",
                error_details=f"Database type '{request.db_type}' is not supported"
            )
        
        if success:
            return DatabaseConnectionResponse(
                success=True,
                message=message,
                tables=tables,
                table_count=len(tables) if tables else 0,
                schema_data=schema_data  # Snowflake schema metadata
            )
        else:
            return DatabaseConnectionResponse(
                success=False,
                message=message,
                error_details=message
            )
    
    except Exception as e:
        logger.error(f"Test connection error: {str(e)}")
        return DatabaseConnectionResponse(
            success=False,
            message="Connection test failed",
            error_details=str(e)
        )


@router.post("/preview-table")
async def preview_table_data(request: TablePreviewRequest):
    """
    Preview data from a specific table.
    
    Supports both SQLite and Azure SQL databases.
    Returns up to `limit` rows from the specified table for preview.
    """
    try:
        db_type = request.db_type.lower()
        
        if db_type == "sqlite":
            # SQLite preview
            success, message, df = db_connector.get_table_preview(
                db_path=request.db_path,
                table_name=request.table_name,
                db_password=request.db_password,
                limit=request.limit
            )
        
        elif db_type == "azure_sql":
            # Azure SQL preview
            success, message, df = db_connector.get_azure_table_preview(
                server=request.db_server,
                database=request.db_name,
                username=request.db_username,
                password=request.db_password,
                table_name=request.table_name,
                schema=request.db_schema or "dbo",
                driver=request.db_driver,
                auth_mode=request.db_auth_mode or "SQL Authentication",
                limit=request.limit
            )
        
        elif db_type == "sql_server":
            # SQL Server preview
            success, message, df = db_connector.get_sql_server_table_preview(
                host=request.sql_server_host,
                port=request.sql_server_port or "1433",
                database=request.sql_server_database,
                username=request.sql_server_username,
                password=request.sql_server_password,
                table_name=request.table_name,
                schema=request.sql_server_schema or "dbo",
                driver=request.sql_server_driver,
                encrypt=request.sql_server_encrypt if request.sql_server_encrypt is not None else True,
                trust_cert=request.sql_server_trust_cert if request.sql_server_trust_cert is not None else False,
                timeout=request.sql_server_timeout or 30,
                limit=request.limit
            )
        
        elif db_type == "snowflake":
            # Snowflake preview
            success, message, df = db_connector.get_snowflake_table_preview(
                account=request.snowflake_account,
                user=request.snowflake_user,
                password=request.snowflake_password,
                warehouse=request.snowflake_warehouse,
                database=request.snowflake_database,
                table_name=request.table_name,
                schema=request.snowflake_schema or "PUBLIC",
                role=request.snowflake_role,
                authenticator=request.snowflake_authenticator or "snowflake",
                limit=request.limit
            )
        
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported database type: {request.db_type}"
            )
        
        if success and df is not None:
            return {
                "success": True,
                "message": message,
                "table_name": request.table_name,
                "row_count": len(df),
                "column_count": len(df.columns),
                "columns": df.columns.tolist(),
                "preview_data": df.head(100).to_dict(orient="records")
            }
        else:
            raise HTTPException(
                status_code=400,
                detail=message
            )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Preview table error: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to preview table: {str(e)}"
        )


@router.post("/connect-and-extract", response_model=ExtractAndSaveResponse)
async def connect_and_extract_data(request: ExtractAndSaveRequest):
    """
    Connect to database, extract data, and save as file.
    
    Supports:
    - SQLite databases with optional password protection
    - Azure SQL databases with SQL Authentication or Azure AD authentication
    
    Extraction methods:
    - Specify list of tables to extract
    - Provide custom SQL query
    
    Output formats:
    - sqlite: Multi-table SQLite database (recommended)
    - excel: Multi-sheet Excel workbook
    - csv: Single or multiple CSV files
    
    The extracted file is saved to data/uploads/ and can be used
    with the standard profiling and ADQA workflow.
    """
    try:
        db_type = request.db_type.lower()
        
        if db_type == "sqlite":
            # SQLite extraction
            success, message, file_info = db_connector.extract_and_save(
                db_path=request.db_path,
                db_password=request.db_password,
                tables=request.tables,
                sql_query=request.sql_query,
                output_format=request.output_format,
                output_name=request.output_name
            )
        
        elif db_type == "azure_sql":
            # Azure SQL extraction
            success, message, file_info = db_connector.extract_azure_sql_data(
                server=request.db_server,
                database=request.db_name,
                username=request.db_username,
                password=request.db_password,
                schema=request.db_schema or "dbo",
                driver=request.db_driver,
                auth_mode=request.db_auth_mode or "SQL Authentication",
                tables=request.tables,
                sql_query=request.sql_query,
                output_format=request.output_format,
                output_name=request.output_name
            )
        
        elif db_type == "sql_server":
            # SQL Server extraction
            success, message, file_info = db_connector.extract_sql_server_data(
                host=request.sql_server_host,
                port=request.sql_server_port or "1433",
                database=request.sql_server_database,
                username=request.sql_server_username,
                password=request.sql_server_password,
                schema=request.sql_server_schema or "dbo",
                driver=request.sql_server_driver,
                encrypt=request.sql_server_encrypt if request.sql_server_encrypt is not None else True,
                trust_cert=request.sql_server_trust_cert if request.sql_server_trust_cert is not None else False,
                timeout=request.sql_server_timeout or 30,
                tables=request.tables,
                sql_query=request.sql_query,
                output_format=request.output_format,
                output_name=request.output_name
            )
        
        elif db_type == "snowflake":
            # Snowflake extraction with pre-extracted schema
            success, message, file_info = db_connector.extract_snowflake_data(
                account=request.snowflake_account,
                user=request.snowflake_user,
                password=request.snowflake_password,
                warehouse=request.snowflake_warehouse,
                database=request.snowflake_database,
                schema=request.snowflake_schema or "PUBLIC",
                role=request.snowflake_role,
                authenticator=request.snowflake_authenticator or "snowflake",
                tables=request.tables,
                sql_query=request.sql_query,
                output_format=request.output_format,
                output_name=request.output_name,
                pre_extracted_schema=request.snowflake_schema_data
            )
        
        else:
            return ExtractAndSaveResponse(
                success=False,
                message=f"Unsupported database type: {request.db_type}",
                error_details=f"Database type '{request.db_type}' is not supported"
            )
        
        if success and file_info:
            return ExtractAndSaveResponse(
                success=True,
                message=message,
                dataset_name=file_info["dataset_name"],
                filename=file_info["filename"],
                filepath=file_info["filepath"],
                file_type=file_info["file_type"],
                source=file_info["source"],
                tables=file_info.get("tables"),
                row_count=file_info.get("row_count")
            )
        else:
            return ExtractAndSaveResponse(
                success=False,
                message=message,
                error_details=message
            )
    
    except Exception as e:
        logger.error(f"Extract and save error: {str(e)}")
        return ExtractAndSaveResponse(
            success=False,
            message="Extraction failed",
            error_details=str(e)
        )


# ==================== ORIGINAL ENDPOINTS ====================

@router.post("/run_sql_and_save_csv")
async def run_sql_and_save_csv(
    db_filename: str = Body(..., embed=True),
    sql_query: str = Body(..., embed=True)
):
    """
    Run a SQL query on an uploaded SQLite DB and save the result as a CSV in uploads folder.
    Only the CSV is saved; the DB is not re-uploaded.
    """
    backend_dir = Path(__file__).resolve().parent.parent.parent
    project_root = backend_dir.parent
    uploads_dir = project_root / "data" / "uploads"
    db_path = uploads_dir / db_filename
    
    if not db_path.exists():
        raise HTTPException(status_code=404, detail=f"Database file not found: {db_filename}")
    
    try:
        conn = sqlite3.connect(str(db_path))
        df = pd.read_sql_query(sql_query, conn)
        conn.close()
        
        # Save result as CSV
        csv_name = f"query_result_{uuid.uuid4().hex[:8]}.csv"
        csv_path = uploads_dir / csv_name
        df.to_csv(csv_path, index=False)
        
        return {"success": True, "csv_file": csv_name, "row_count": len(df), "columns": list(df.columns)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"SQL query failed: {str(e)}") from e

# ==================== HELPER FUNCTIONS ====================

def _handle_csv_upload(
    file_path: Path,
    safe_filename: str,
    dataset_name: str,
    file_size: int,
    enable_profiling: bool,
    project_root: Path
) -> dict:
    """Handle CSV file upload - existing workflow unchanged"""
    try:
        df = pd.read_csv(file_path)
        row_count = len(df)
        col_count = len(df.columns)
        
        response = {
            "success": True,
            "dataset_name": dataset_name,
            "filename": safe_filename,
            "filepath": str(file_path.relative_to(project_root)),
            "file_type": "csv",
            "format": "csv",
            "size_bytes": file_size,
            "row_count": row_count,
            "column_count": col_count,
            "messages": [f"CSV file uploaded: {safe_filename} ({row_count} rows, {col_count} columns)"],
            "profiling_enabled": enable_profiling
        }
        
        if enable_profiling and row_count > 0:
            response["profiling_summary"] = {
                "success": True,
                "rows": row_count,
                "columns": col_count,
                "message": "Basic summary generated. Use /profile/{dataset_name} for detailed profiling."
            }
            response["message"] = f"Dataset '{dataset_name}' uploaded successfully with {row_count} rows."
        else:
            response["message"] = f"CSV file '{safe_filename}' uploaded successfully."
        
        return response
    
    except Exception as e:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(
            status_code=400,
            detail=f"Invalid CSV file: {str(e)}"
        )


def _handle_excel_upload(
    file_path: Path,
    safe_filename: str,
    dataset_name: str,
    file_size: int,
    suffix: str,
    enable_profiling: bool,
    project_root: Path
) -> dict:
    """Handle Excel file upload - existing workflow unchanged"""
    try:
        excel_file = pd.ExcelFile(file_path)
        sheet_count = len(excel_file.sheet_names)
        df = pd.read_excel(file_path, sheet_name=0)
        row_count = len(df)
        col_count = len(df.columns)
        
        response = {
            "success": True,
            "dataset_name": dataset_name,
            "filename": safe_filename,
            "filepath": str(file_path.relative_to(project_root)),
            "file_type": "excel",
            "format": suffix[1:],  # 'xlsx' or 'xls'
            "size_bytes": file_size,
            "row_count": row_count,
            "column_count": col_count,
            "sheet_count": sheet_count,
            "sheet_names": excel_file.sheet_names,
            "messages": [f"Excel file uploaded: {safe_filename} ({sheet_count} sheets, first sheet: {row_count} rows, {col_count} columns)"],
            "profiling_enabled": enable_profiling
        }
        
        if enable_profiling and row_count > 0:
            response["profiling_summary"] = {
                "success": True,
                "rows": row_count,
                "columns": col_count,
                "message": "Basic summary generated. Use /profile/{dataset_name} for detailed profiling."
            }
            response["message"] = f"Dataset '{dataset_name}' uploaded successfully with {row_count} rows."
        else:
            response["message"] = f"Excel file '{safe_filename}' uploaded successfully."
        
        return response
    
    except Exception as e:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(
            status_code=400,
            detail=f"Invalid Excel file: {str(e)}"
        )


def _handle_sqlite_upload(
    file_path: Path,
    safe_filename: str,
    dataset_name: str,
    file_size: int,
    suffix: str,
    project_root: Path
) -> dict:
    """
    Handle SQLite database file upload.
    
    Key behaviors:
    - Accept .db, .sqlite, .sqlite3 extensions
    - Store file the same way as CSV/Excel
    - Mark file_type = "sqlite_db" in metadata
    - Do NOT perform profiling or data loading at upload time
    - Only validate that it's a valid SQLite file with tables
    """
    import sqlite3
    
    try:
        # Basic validation: Check if it's a valid SQLite database with tables
        conn = sqlite3.connect(str(file_path))
        cursor = conn.cursor()
        
        # Get list of tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row[0] for row in cursor.fetchall()]
        
        # Validate database has tables
        if not tables:
            conn.close()
            file_path.unlink()  # Delete invalid file
            raise HTTPException(
                status_code=400,
                detail="SQLite database contains no tables. Please upload a valid database file."
            )
        
        conn.close()
        
        # Build response with metadata (NO data loading or profiling)
        response = {
            "success": True,
            "dataset_name": safe_filename,  # Use filename, not table name
            "filename": safe_filename,
            "filepath": str(file_path.relative_to(project_root)),
            "file_type": "sqlite_db",  # Special marker for database files
            "format": suffix[1:],  # 'db', 'sqlite', or 'sqlite3'
            "size_bytes": file_size,
            "size_mb": round(file_size / (1024 * 1024), 2),
            "table_count": len(tables),
            "tables": tables,
            "messages": [
                f"SQLite database uploaded: {safe_filename}",
                f"Contains {len(tables)} tables: {', '.join(tables[:5])}" + ('...' if len(tables) > 5 else '')
            ],
            "profiling_enabled": False,  # Never profile at upload time for databases
            "message": f"Database '{safe_filename}' uploaded successfully with {len(tables)} tables. Use 🔗 Relational Database page or 📊 Reports page for analysis."
        }
        
        return response
    
    except sqlite3.Error as e:
        if file_path.exists():
            file_path.unlink()  # Delete invalid file
        raise HTTPException(
            status_code=400,
            detail=f"Invalid SQLite database: {str(e)}"
        )
    except Exception as e:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(
            status_code=400,
            detail=f"Error processing SQLite database: {str(e)}"
        )


# ==================== UPLOAD ENDPOINT ====================


from typing import List, Optional

@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    enable_profiling: bool = Query(default=True, description="Enable automatic data profiling"),
    tables: Optional[List[str]] = Query(default=None, description="List of tables to extract from DB (for SQLite DB uploads)")
):
    """
    Upload a file (csv, xlsx, xls, db) and store it in data/uploads/ folder.
    
    Returns:
        JSON with success flag, dataset name, and basic file information
    """
    backend_dir = Path(__file__).resolve().parent.parent.parent
    project_root = backend_dir.parent
    uploads_dir = project_root / "data" / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    # Generate safe filename
    original_filename = file.filename
    safe_filename = re.sub(r'[^\w\s\-\.]', '_', original_filename)
    
    # Add SESSION ID (no timestamp)
    session_id = uuid.uuid4().hex[:12]
    name_parts = safe_filename.rsplit('.', 1)
    if len(name_parts) == 2:
        safe_filename = f"{session_id}_{name_parts[0]}.{name_parts[1]}"
    else:
        safe_filename = f"{session_id}_{safe_filename}"
    file_path = uploads_dir / safe_filename

    try:
        # Save uploaded file
        with open(file_path, "wb") as f:
            shutil.copyfileobj(file.file, f)
        
        suffix = file_path.suffix.lower()
        file_size = file_path.stat().st_size
        dataset_name = file_path.stem
        
        # Detect file type and handle accordingly
        if suffix == '.csv':
            return _handle_csv_upload(file_path, safe_filename, dataset_name, file_size, enable_profiling, project_root)
        elif suffix in ['.xlsx', '.xls']:
            return _handle_excel_upload(file_path, safe_filename, dataset_name, file_size, suffix, enable_profiling, project_root)
        elif suffix in ['.db', '.sqlite', '.sqlite3']:
            if tables:
                import sqlite3
                # Open original DB
                src_conn = sqlite3.connect(str(file_path))
                src_cur = src_conn.cursor()
                # Create new DB file
                new_db_name = f"{file_path.stem}_selected_tables{file_path.suffix}"
                new_db_path = file_path.parent / new_db_name
                if new_db_path.exists():
                    new_db_path.unlink()
                dest_conn = sqlite3.connect(str(new_db_path))
                dest_cur = dest_conn.cursor()
                # Copy only selected tables
                for table in tables:
                    #Get table schema
                    src_cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,))
                    create_sql = src_cur.fetchone()
                    if not create_sql:
                        continue
                    dest_cur.execute(create_sql[0])
                    # Copy data
                    src_cur.execute(f"SELECT * FROM {table}")
                    rows = src_cur.fetchall()
                    if rows:
                        placeholders = ','.join(['?'] * len(rows[0]))
                        dest_cur.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
                dest_conn.commit()
                src_conn.close()
                dest_conn.close()
                # Remove original uploaded file, keep only new one
                file_path.unlink()
                # Return as if this was the uploaded file
                return _handle_sqlite_upload(new_db_path, new_db_name, new_db_path.stem, new_db_path.stat().st_size, suffix, project_root)
            else:
                return _handle_sqlite_upload(file_path, safe_filename, dataset_name, file_size, suffix, project_root)
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file format: {suffix}. Supported: .csv, .xlsx, .xls, .db, .sqlite, .sqlite3"
            )

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        raise HTTPException(
            status_code=500,
            detail={"error": str(e), "traceback": traceback.format_exc()}
        )

