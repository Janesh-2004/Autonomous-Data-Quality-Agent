"""
Pydantic models for database connection extraction feature.
Supports connecting to external databases and extracting data to save as files.
"""

from typing import Optional, List, Literal, Dict
from pydantic import BaseModel, Field, field_validator


class DatabaseConnectionRequest(BaseModel):
    """Request model for testing database connection"""
    db_type: str = Field(default="sqlite", description="Database type: sqlite, azure_sql, sql_server")
    
    # SQLite fields
    db_path: Optional[str] = Field(None, description="Database file path (for SQLite)")
    db_password: Optional[str] = Field(None, description="Password for encrypted database (SQLite)")
    
    # Azure SQL fields
    db_server: Optional[str] = Field(None, description="Azure SQL Server hostname")
    db_name: Optional[str] = Field(None, description="Database name (Azure SQL)")
    db_schema: Optional[str] = Field(None, description="Database schema (Azure SQL)")
    db_driver: Optional[str] = Field(None, description="ODBC driver for SQL Server")
    db_username: Optional[str] = Field(None, description="Database username (Azure SQL)")
    db_auth_mode: Optional[str] = Field(None, description="Authentication mode (Azure SQL)")
    
    # SQL Server fields (same as Azure SQL but different connection pattern)
    sql_server_host: Optional[str] = Field(None, description="SQL Server host/IP address")
    sql_server_port: Optional[str] = Field(None, description="SQL Server port (default: 1433)")
    sql_server_database: Optional[str] = Field(None, description="SQL Server database name")
    sql_server_username: Optional[str] = Field(None, description="SQL Server username")
    sql_server_password: Optional[str] = Field(None, description="SQL Server password")
    sql_server_schema: Optional[str] = Field(default="dbo", description="SQL Server schema")
    sql_server_driver: Optional[str] = Field(None, description="ODBC driver for SQL Server")
    sql_server_encrypt: Optional[bool] = Field(default=True, description="Use encryption")
    sql_server_trust_cert: Optional[bool] = Field(default=False, description="Trust server certificate")
    sql_server_timeout: Optional[int] = Field(default=30, description="Connection timeout in seconds")
    
    # Snowflake fields
    snowflake_account: Optional[str] = Field(None, description="Snowflake account identifier (e.g., xy12345.us-east-1)")
    snowflake_user: Optional[str] = Field(None, description="Snowflake username")
    snowflake_password: Optional[str] = Field(None, description="Snowflake password")
    snowflake_warehouse: Optional[str] = Field(None, description="Snowflake warehouse name")
    snowflake_database: Optional[str] = Field(None, description="Snowflake database name")
    snowflake_schema: Optional[str] = Field(default="PUBLIC", description="Snowflake schema name")
    snowflake_role: Optional[str] = Field(None, description="Snowflake role (optional)")
    snowflake_authenticator: Optional[str] = Field(default="snowflake", description="Authentication type (snowflake or externalbrowser)")
    
    class Config:
        json_schema_extra = {
            "example": {
                "db_type": "sqlite",
                "db_path": "C:/data/mydb.db",
                "db_password": None
            }
        }


class DatabaseConnectionResponse(BaseModel):
    """Response model for database connection test"""
    success: bool
    message: str
    tables: Optional[List[str]] = None
    table_count: Optional[int] = None
    schema_data: Optional[dict] = Field(None, description="Schema metadata for tables (Snowflake only)")
    error_details: Optional[str] = None


class TablePreviewRequest(BaseModel):
    """Request model for previewing table data"""
    db_type: str = Field(default="sqlite", description="Database type: sqlite, azure_sql, sql_server")
    
    # SQLite fields
    db_path: Optional[str] = Field(None, description="Database file path (for SQLite)")
    db_password: Optional[str] = Field(None, description="Password for encrypted database (SQLite)")
    
    # Azure SQL fields
    db_server: Optional[str] = Field(None, description="Azure SQL Server hostname")
    db_name: Optional[str] = Field(None, description="Database name (Azure SQL)")
    db_schema: Optional[str] = Field(None, description="Database schema (Azure SQL)")
    db_driver: Optional[str] = Field(None, description="ODBC driver for SQL Server")
    db_username: Optional[str] = Field(None, description="Database username (Azure SQL)")
    db_auth_mode: Optional[str] = Field(None, description="Authentication mode (Azure SQL)")
    
    # SQL Server fields
    sql_server_host: Optional[str] = Field(None, description="SQL Server host/IP address")
    sql_server_port: Optional[str] = Field(None, description="SQL Server port (default: 1433)")
    sql_server_database: Optional[str] = Field(None, description="SQL Server database name")
    sql_server_username: Optional[str] = Field(None, description="SQL Server username")
    sql_server_password: Optional[str] = Field(None, description="SQL Server password")
    sql_server_schema: Optional[str] = Field(default="dbo", description="SQL Server schema")
    sql_server_driver: Optional[str] = Field(None, description="ODBC driver for SQL Server")
    sql_server_encrypt: Optional[bool] = Field(default=True, description="Use encryption")
    sql_server_trust_cert: Optional[bool] = Field(default=False, description="Trust server certificate")
    sql_server_timeout: Optional[int] = Field(default=30, description="Connection timeout in seconds")
    
    # Snowflake fields
    snowflake_account: Optional[str] = Field(None, description="Snowflake account identifier")
    snowflake_user: Optional[str] = Field(None, description="Snowflake username")
    snowflake_password: Optional[str] = Field(None, description="Snowflake password")
    snowflake_warehouse: Optional[str] = Field(None, description="Snowflake warehouse name")
    snowflake_database: Optional[str] = Field(None, description="Snowflake database name")
    snowflake_schema: Optional[str] = Field(default="PUBLIC", description="Snowflake schema name")
    snowflake_role: Optional[str] = Field(None, description="Snowflake role (optional)")
    snowflake_authenticator: Optional[str] = Field(default="snowflake", description="Authentication type")
    
    table_name: str = Field(..., description="Table name to preview")
    limit: int = Field(default=100, ge=1, le=1000, description="Number of rows to preview")


class ExtractAndSaveRequest(BaseModel):
    """Request model for extracting data from database and saving as file"""
    db_type: str = Field(default="sqlite", description="Database type: sqlite, azure_sql, sql_server")
    
    # SQLite fields
    db_path: Optional[str] = Field(None, description="Database file path (for SQLite)")
    db_password: Optional[str] = Field(None, description="Password for encrypted database (SQLite)")
    
    # Azure SQL fields
    db_server: Optional[str] = Field(None, description="Azure SQL Server hostname")
    db_name: Optional[str] = Field(None, description="Database name (Azure SQL)")
    db_schema: Optional[str] = Field(None, description="Database schema (Azure SQL)")
    db_driver: Optional[str] = Field(None, description="ODBC driver for SQL Server")
    db_username: Optional[str] = Field(None, description="Database username (Azure SQL)")
    db_auth_mode: Optional[str] = Field(None, description="Authentication mode (Azure SQL)")
    
    # SQL Server fields
    sql_server_host: Optional[str] = Field(None, description="SQL Server host/IP address")
    sql_server_port: Optional[str] = Field(None, description="SQL Server port (default: 1433)")
    sql_server_database: Optional[str] = Field(None, description="SQL Server database name")
    sql_server_username: Optional[str] = Field(None, description="SQL Server username")
    sql_server_password: Optional[str] = Field(None, description="SQL Server password")
    sql_server_schema: Optional[str] = Field(default="dbo", description="SQL Server schema")
    sql_server_driver: Optional[str] = Field(None, description="ODBC driver for SQL Server")
    sql_server_encrypt: Optional[bool] = Field(default=True, description="Use encryption")
    sql_server_trust_cert: Optional[bool] = Field(default=False, description="Trust server certificate")
    sql_server_timeout: Optional[int] = Field(default=30, description="Connection timeout in seconds")
    
    # Snowflake fields
    snowflake_account: Optional[str] = Field(None, description="Snowflake account identifier")
    snowflake_user: Optional[str] = Field(None, description="Snowflake username")
    snowflake_password: Optional[str] = Field(None, description="Snowflake password")
    snowflake_warehouse: Optional[str] = Field(None, description="Snowflake warehouse name")
    snowflake_database: Optional[str] = Field(None, description="Snowflake database name")
    snowflake_schema: Optional[str] = Field(default="PUBLIC", description="Snowflake schema name")
    snowflake_role: Optional[str] = Field(None, description="Snowflake role (optional)")
    snowflake_authenticator: Optional[str] = Field(default="snowflake", description="Authentication type")
    snowflake_schema_data: Optional[Dict] = Field(None, description="Pre-extracted schema metadata from Test Connection")
    
    # Extraction options (one must be provided)
    tables: Optional[List[str]] = Field(None, description="List of table names to extract")
    sql_query: Optional[str] = Field(None, description="Custom SQL query to execute")
    
    # Output options
    output_format: Literal["sqlite", "csv", "excel"] = Field(
        default="sqlite",
        description="Output format for extracted data"
    )
    output_name: Optional[str] = Field(
        None,
        description="Custom name for output file (without extension)"
    )
    
    @field_validator('sql_query')
    @classmethod
    def validate_extraction_method(cls, v, info):
        """Ensure at least one extraction method is provided"""
        tables = info.data.get('tables')
        
        if not tables and not v:
            raise ValueError("Either 'tables' or 'sql_query' must be provided")
        
        return v
    
    class Config:
        json_schema_extra = {
            "example": {
                "db_path": "C:/data/mydb.db",
                "db_password": None,
                "tables": ["customers", "orders"],
                "output_format": "sqlite",
                "output_name": "extracted_data"
            }
        }


class ExtractAndSaveResponse(BaseModel):
    """Response model for extract and save operation"""
    success: bool
    message: str
    dataset_name: Optional[str] = None
    filename: Optional[str] = None
    filepath: Optional[str] = None
    file_type: Optional[str] = None
    source: str = "database_connection"
    tables: Optional[List[str]] = None
    row_count: Optional[int] = None
    error_details: Optional[str] = None


class SchemaExtractionRequest(BaseModel):
    """Request model for extracting database schema only (no data)"""
    db_type: str = Field(..., description="Database type: snowflake, azure_sql, sql_server")
    
    # Snowflake fields
    snowflake_account: Optional[str] = Field(None, description="Snowflake account identifier")
    snowflake_user: Optional[str] = Field(None, description="Snowflake username")
    snowflake_password: Optional[str] = Field(None, description="Snowflake password")
    snowflake_warehouse: Optional[str] = Field(None, description="Snowflake warehouse name")
    snowflake_database: Optional[str] = Field(None, description="Snowflake database name")
    snowflake_schema: Optional[str] = Field(default="PUBLIC", description="Snowflake schema name")
    snowflake_role: Optional[str] = Field(None, description="Snowflake role (optional)")
    snowflake_authenticator: Optional[str] = Field(default="snowflake", description="Authentication type")
    
    # Table selection
    tables: Optional[List[str]] = Field(None, description="Specific tables to extract schema from (None = all tables)")


class SchemaExtractionResponse(BaseModel):
    """Response model for schema extraction"""
    success: bool
    message: str
    schema_data: Optional[dict] = Field(None, description="Schema metadata for each table")
    error_details: Optional[str] = None

