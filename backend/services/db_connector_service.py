"""
Database connector service for extracting data from external databases.
Supports SQLite with optional password protection and Azure SQL databases.
"""

import os
import sqlite3
import pandas as pd
from typing import List, Dict, Optional, Tuple
from datetime import datetime
import uuid
import logging
from pathlib import Path
import urllib.parse
import warnings

logger = logging.getLogger(__name__)

# Suppress pandas SQLAlchemy warning for pyodbc
warnings.filterwarnings('ignore', message='.*pandas only supports SQLAlchemy.*')


def get_available_sql_driver() -> str:
    """
    Automatically detect and return an available ODBC driver for SQL Server.
    
    Checks for drivers in order of preference:
    1. ODBC Driver 18 for SQL Server (latest)
    2. ODBC Driver 17 for SQL Server
    
    Returns:
        Driver name string
    
    Raises:
        RuntimeError if no SQL Server driver is found
    """
    try:
        import pyodbc
        preferred_drivers = [
            "ODBC Driver 18 for SQL Server",
            "ODBC Driver 17 for SQL Server"
        ]
        
        available_drivers = pyodbc.drivers()
        logger.info(f"Available ODBC drivers: {available_drivers}")
        
        for driver in preferred_drivers:
            if driver in available_drivers:
                logger.info(f"Selected ODBC driver: {driver}")
                return driver
        
        # If no preferred driver found, try any driver containing "SQL Server"
        for driver in available_drivers:
            if "SQL Server" in driver:
                logger.info(f"Selected ODBC driver (fallback): {driver}")
                return driver
        
        raise RuntimeError(f"No SQL Server ODBC driver found. Available drivers: {available_drivers}")
        
    except ImportError:
        logger.error("pyodbc not installed, cannot detect ODBC drivers")
        return "ODBC Driver 18 for SQL Server"
    except Exception as e:
        logger.error(f"Error detecting ODBC drivers: {e}")
        return "ODBC Driver 18 for SQL Server"


def build_azure_sql_connection_string(
    server: str,
    database: str,
    username: str,
    password: str,
    driver: Optional[str] = None,
    auth_mode: str = "SQL Authentication"
) -> str:
    """
    Build Azure SQL connection string based on auth mode.
    
    Args:
        server: Azure SQL Server hostname
        database: Database name
        username: Database username
        password: Database password
        driver: ODBC driver name (auto-detected if not provided)
        auth_mode: Authentication mode (SQL Authentication, Azure Active Directory - Password, etc.)
    
    Returns:
        ODBC connection string
    """
    if not driver:
        driver = get_available_sql_driver()
    
    if "SQL" in auth_mode or auth_mode == "SQL Authentication":
        return (
            f"Driver={{{driver}}};"
            f"Server={server};"
            f"Database={database};"
            f"Uid={username};"
            f"Pwd={password};"
            "Encrypt=yes;"
            "TrustServerCertificate=no;"
            "Connection Timeout=30;"
        )
    elif "Password" in auth_mode:
        # Azure Active Directory - Password
        return (
            f"Driver={{{driver}}};"
            f"Server={server};"
            f"Database={database};"
            f"Uid={username};"
            f"Pwd={password};"
            "Authentication=ActiveDirectoryPassword;"
            "Encrypt=yes;"
            "TrustServerCertificate=no;"
            "Connection Timeout=30;"
        )
    else:
        # Azure Active Directory - Integrated/Interactive
        return (
            f"Driver={{{driver}}};"
            f"Server={server};"
            f"Database={database};"
            "Authentication=ActiveDirectoryInteractive;"
            "Encrypt=yes;"
            "TrustServerCertificate=no;"
            "Connection Timeout=30;"
        )


class DatabaseConnectorService:
    """Service for connecting to databases and extracting data"""
    
    def __init__(self, upload_dir: str):
        """
        Initialize database connector service
        
        Args:
            upload_dir: Directory where extracted files will be saved
        """
        self.upload_dir = upload_dir
        os.makedirs(upload_dir, exist_ok=True)
    
    def test_connection(
        self,
        db_path: str,
        db_password: Optional[str] = None
    ) -> Tuple[bool, str, Optional[List[str]]]:
        """
        Test database connection and retrieve table list
        
        Args:
            db_path: Path to database file or connection URL
            db_password: Optional password for encrypted database
            
        Returns:
            Tuple of (success, message, tables_list)
        """
        try:
            # Validate database file exists
            if not os.path.exists(db_path):
                return False, f"Database file not found: {db_path}", None
            
            # Connect to database
            if db_password:
                # For encrypted SQLite databases (requires sqlcipher)
                try:
                    import sqlcipher3
                    conn = sqlcipher3.connect(db_path)
                    conn.execute(f"PRAGMA key = '{db_password}'")
                except ImportError:
                    return False, "Encrypted databases require 'sqlcipher3' package", None
            else:
                conn = sqlite3.connect(db_path)
            
            # Get list of tables
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
            tables = [row[0] for row in cursor.fetchall()]
            
            conn.close()
            
            if not tables:
                return False, "No tables found in database", None
            
            return True, f"Successfully connected. Found {len(tables)} tables.", tables
            
        except sqlite3.DatabaseError as e:
            if "file is not a database" in str(e).lower():
                return False, "Invalid database file or incorrect password", None
            return False, f"Database error: {str(e)}", None
        except Exception as e:
            logger.error(f"Connection test failed: {str(e)}")
            return False, f"Connection failed: {str(e)}", None
    
    def get_table_preview(
        self,
        db_path: str,
        table_name: str,
        db_password: Optional[str] = None,
        limit: int = 100
    ) -> Tuple[bool, str, Optional[pd.DataFrame]]:
        """
        Get preview of table data
        
        Args:
            db_path: Path to database file
            table_name: Name of table to preview
            db_password: Optional password for encrypted database
            limit: Maximum number of rows to retrieve
            
        Returns:
            Tuple of (success, message, dataframe)
        """
        try:
            # Connect to database
            if db_password:
                try:
                    import sqlcipher3
                    conn = sqlcipher3.connect(db_path)
                    conn.execute(f"PRAGMA key = '{db_password}'")
                except ImportError:
                    return False, "Encrypted databases require 'sqlcipher3' package", None
            else:
                conn = sqlite3.connect(db_path)
            
            # Query table preview
            query = f"SELECT * FROM {table_name} LIMIT {limit}"
            df = pd.read_sql_query(query, conn)
            conn.close()
            
            return True, f"Retrieved {len(df)} rows from {table_name}", df
            
        except Exception as e:
            logger.error(f"Table preview failed: {str(e)}")
            return False, f"Failed to preview table: {str(e)}", None
    
    def extract_and_save(
        self,
        db_path: str,
        db_password: Optional[str] = None,
        tables: Optional[List[str]] = None,
        sql_query: Optional[str] = None,
        output_format: str = "sqlite",
        output_name: Optional[str] = None
    ) -> Tuple[bool, str, Optional[Dict]]:
        """
        Extract data from database and save as file
        
        Args:
            db_path: Path to database file
            db_password: Optional password for encrypted database
            tables: List of tables to extract
            sql_query: Custom SQL query to execute
            output_format: Format for output file (sqlite, csv, excel)
            output_name: Custom name for output file
            
        Returns:
            Tuple of (success, message, file_info_dict)
        """
        try:
            # Connect to source database
            if db_password:
                try:
                    import sqlcipher3
                    source_conn = sqlcipher3.connect(db_path)
                    source_conn.execute(f"PRAGMA key = '{db_password}'")
                except ImportError:
                    return False, "Encrypted databases require 'sqlcipher3' package", None
            else:
                source_conn = sqlite3.connect(db_path)
            
            # Generate output filename with SESSION ID ONLY
            session_id = uuid.uuid4().hex[:12]
            if output_name:
                base_name = f"{session_id}_{output_name}"
            else:
                db_basename = Path(db_path).stem
                base_name = f"{session_id}_extracted_{db_basename}"
            
            # Extract data based on method
            total_rows = 0
            extracted_tables = []
            
            if sql_query:
                # Extract using custom SQL query
                df = pd.read_sql_query(sql_query, source_conn)
                total_rows = len(df)
                extracted_tables = ["custom_query"]
                
                # Save as specified format
                if output_format == "csv":
                    output_file = f"{base_name}.csv"
                    output_path = os.path.join(self.upload_dir, output_file)
                    df.to_csv(output_path, index=False)
                    
                elif output_format == "excel":
                    output_file = f"{base_name}.xlsx"
                    output_path = os.path.join(self.upload_dir, output_file)
                    df.to_excel(output_path, index=False, sheet_name="Query_Result")
                    
                else:  # sqlite
                    output_file = f"{base_name}.db"
                    output_path = os.path.join(self.upload_dir, output_file)
                    output_conn = sqlite3.connect(output_path)
                    df.to_sql("query_result", output_conn, if_exists="replace", index=False)
                    output_conn.close()
                
            elif tables:
                # Extract specified tables
                if output_format == "sqlite":
                    # Multi-table SQLite output - preserve schema
                    output_file = f"{base_name}.db"
                    output_path = os.path.join(self.upload_dir, output_file)
                    output_conn = sqlite3.connect(output_path)
                    output_cursor = output_conn.cursor()
                    source_cursor = source_conn.cursor()
                    
                    for table in tables:
                        # Get original table schema (CREATE TABLE statement)
                        source_cursor.execute(
                            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                            (table,)
                        )
                        create_sql_result = source_cursor.fetchone()
                        
                        if not create_sql_result or not create_sql_result[0]:
                            logger.warning(f"Could not get schema for table {table}, skipping")
                            continue
                        
                        create_sql = create_sql_result[0]
                        
                        # Create table with original schema (preserves PKs, constraints, NOT NULL, etc.)
                        output_cursor.execute(create_sql)
                        
                        # Copy data
                        source_cursor.execute(f"SELECT * FROM {table}")
                        rows = source_cursor.fetchall()
                        
                        if rows:
                            # Get column count
                            placeholders = ','.join(['?'] * len(rows[0]))
                            output_cursor.executemany(
                                f"INSERT INTO {table} VALUES ({placeholders})",
                                rows
                            )
                            total_rows += len(rows)
                        
                        extracted_tables.append(table)
                    
                    output_conn.commit()
                    output_conn.close()
                    
                elif output_format == "excel":
                    # Multi-sheet Excel output
                    output_file = f"{base_name}.xlsx"
                    output_path = os.path.join(self.upload_dir, output_file)
                    
                    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
                        for table in tables:
                            df = pd.read_sql_query(f"SELECT * FROM {table}", source_conn)
                            # Excel sheet names limited to 31 characters
                            sheet_name = table[:31]
                            df.to_excel(writer, sheet_name=sheet_name, index=False)
                            total_rows += len(df)
                            extracted_tables.append(table)
                
                else:  # csv
                    # Multiple CSV files or single concatenated CSV
                    if len(tables) == 1:
                        output_file = f"{base_name}.csv"
                        output_path = os.path.join(self.upload_dir, output_file)
                        df = pd.read_sql_query(f"SELECT * FROM {tables[0]}", source_conn)
                        df.to_csv(output_path, index=False)
                        total_rows = len(df)
                        extracted_tables = tables
                    else:
                        # Create subdirectory for multiple CSVs
                        output_dir = os.path.join(self.upload_dir, base_name)
                        os.makedirs(output_dir, exist_ok=True)
                        
                        for table in tables:
                            df = pd.read_sql_query(f"SELECT * FROM {table}", source_conn)
                            csv_path = os.path.join(output_dir, f"{table}.csv")
                            df.to_csv(csv_path, index=False)
                            total_rows += len(df)
                            extracted_tables.append(table)
                        
                        output_file = base_name
                        output_path = output_dir
            
            else:
                source_conn.close()
                return False, "No extraction method specified (tables or sql_query)", None
            
            source_conn.close()
            
            # Prepare file info response
            file_info = {
                "dataset_name": base_name,
                "filename": output_file,
                "filepath": output_path,
                "file_type": output_format,
                "source": "database_connection",
                "tables": extracted_tables,
                "row_count": total_rows
            }
            
            logger.info(f"Successfully extracted {total_rows} rows to {output_path}")
            return True, f"Successfully extracted {total_rows} rows", file_info
            
        except Exception as e:
            logger.error(f"Extraction failed: {str(e)}")
            return False, f"Extraction failed: {str(e)}", None
    
    # ==================== AZURE SQL METHODS ====================
    
    def _map_sql_type_to_sqlite(self, sql_type: str) -> str:
        """
        Map SQL Server data types to SQLite data types.
        
        Args:
            sql_type: SQL Server data type
            
        Returns:
            SQLite data type
        """
        sql_type_upper = sql_type.upper()
        
        # Integer types
        if sql_type_upper in ('INT', 'INTEGER', 'BIGINT', 'SMALLINT', 'TINYINT'):
            return 'INTEGER'
        
        # Text types
        if sql_type_upper in ('VARCHAR', 'NVARCHAR', 'CHAR', 'NCHAR', 'TEXT', 'NTEXT'):
            return 'TEXT'
        
        # Real types
        if sql_type_upper in ('FLOAT', 'REAL', 'DECIMAL', 'NUMERIC', 'MONEY', 'SMALLMONEY'):
            return 'REAL'
        
        # Date/Time types
        if sql_type_upper in ('DATE', 'DATETIME', 'DATETIME2', 'SMALLDATETIME', 'TIME', 'TIMESTAMP'):
            return 'TEXT'  # SQLite stores dates as text
        
        # Binary types
        if sql_type_upper in ('BINARY', 'VARBINARY', 'IMAGE'):
            return 'BLOB'
        
        # Boolean types
        if sql_type_upper in ('BIT',):
            return 'INTEGER'
        
        # Default to TEXT for unknown types
        return 'TEXT'
    
    def test_azure_sql_connection(
        self,
        server: str,
        database: str,
        username: str,
        password: str,
        schema: str = "dbo",
        driver: Optional[str] = None,
        auth_mode: str = "SQL Authentication"
    ) -> Tuple[bool, str, Optional[List[str]]]:
        """
        Test Azure SQL database connection and retrieve table list.
        
        Args:
            server: Azure SQL Server hostname
            database: Database name
            username: Database username
            password: Database password
            schema: Database schema (default: dbo)
            driver: ODBC driver name (auto-detected if not provided)
            auth_mode: Authentication mode
            
        Returns:
            Tuple of (success, message, tables_list)
        """
        try:
            import pyodbc
            
            # Build connection string
            conn_str = build_azure_sql_connection_string(
                server=server,
                database=database,
                username=username,
                password=password,
                driver=driver,
                auth_mode=auth_mode
            )
            
            # Connect to database
            conn = pyodbc.connect(conn_str)
            cursor = conn.cursor()
            
            # Get list of tables from specified schema
            query = """
                SELECT TABLE_NAME 
                FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_SCHEMA = ? AND TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_NAME
            """
            cursor.execute(query, (schema,))
            tables = [row[0] for row in cursor.fetchall()]
            
            conn.close()
            
            if not tables:
                return False, f"No tables found in schema '{schema}'", None
            
            return True, f"Successfully connected. Found {len(tables)} tables in schema '{schema}'.", tables
            
        except ImportError:
            return False, "pyodbc package is required for Azure SQL connections", None
        except Exception as e:
            logger.error(f"Azure SQL connection test failed: {str(e)}")
            return False, f"Connection failed: {str(e)}", None
    
    def get_azure_table_preview(
        self,
        server: str,
        database: str,
        username: str,
        password: str,
        table_name: str,
        schema: str = "dbo",
        driver: Optional[str] = None,
        auth_mode: str = "SQL Authentication",
        limit: int = 100
    ) -> Tuple[bool, str, Optional[pd.DataFrame]]:
        """
        Get preview of Azure SQL table data.
        
        Args:
            server: Azure SQL Server hostname
            database: Database name
            username: Database username
            password: Database password
            table_name: Name of table to preview
            schema: Database schema (default: dbo)
            driver: ODBC driver name
            auth_mode: Authentication mode
            limit: Maximum number of rows to retrieve
            
        Returns:
            Tuple of (success, message, dataframe)
        """
        try:
            import pyodbc
            
            # Build connection string
            conn_str = build_azure_sql_connection_string(
                server=server,
                database=database,
                username=username,
                password=password,
                driver=driver,
                auth_mode=auth_mode
            )
            
            # Connect and query
            conn = pyodbc.connect(conn_str)
            query = f"SELECT TOP {limit} * FROM [{schema}].[{table_name}]"
            df = pd.read_sql(query, conn)
            conn.close()
            
            return True, f"Retrieved {len(df)} rows from {schema}.{table_name}", df
            
        except ImportError:
            return False, "pyodbc package is required for Azure SQL connections", None
        except Exception as e:
            logger.error(f"Azure SQL table preview failed: {str(e)}")
            return False, f"Failed to preview table: {str(e)}", None
    
    def extract_azure_sql_data(
        self,
        server: str,
        database: str,
        username: str,
        password: str,
        schema: str = "dbo",
        driver: Optional[str] = None,
        auth_mode: str = "SQL Authentication",
        tables: Optional[List[str]] = None,
        sql_query: Optional[str] = None,
        output_format: str = "sqlite",
        output_name: Optional[str] = None
    ) -> Tuple[bool, str, Optional[Dict]]:
        """
        Extract data from Azure SQL database and save as file.
        
        Args:
            server: Azure SQL Server hostname
            database: Database name
            username: Database username
            password: Database password
            schema: Database schema (default: dbo)
            driver: ODBC driver name
            auth_mode: Authentication mode
            tables: List of tables to extract
            sql_query: Custom SQL query to execute
            output_format: Format for output file (sqlite, csv, excel)
            output_name: Custom name for output file
            
        Returns:
            Tuple of (success, message, file_info_dict)
        """
        try:
            import pyodbc
            
            # Build connection string
            conn_str = build_azure_sql_connection_string(
                server=server,
                database=database,
                username=username,
                password=password,
                driver=driver,
                auth_mode=auth_mode
            )
            
            # Connect to source database
            source_conn = pyodbc.connect(conn_str)
            
            # Generate output filename with SESSION ID ONLY
            session_id = uuid.uuid4().hex[:12]
            if output_name:
                base_name = f"{session_id}_{output_name}"
            else:
                base_name = f"{session_id}_extracted_azure_{database}"
            
            # Extract data based on method
            total_rows = 0
            extracted_tables = []
            
            if sql_query:
                # Extract using custom SQL query
                df = pd.read_sql(sql_query, source_conn)
                total_rows = len(df)
                extracted_tables = ["custom_query"]
                
                # Save as specified format
                if output_format == "csv":
                    output_file = f"{base_name}.csv"
                    output_path = os.path.join(self.upload_dir, output_file)
                    df.to_csv(output_path, index=False)
                    
                elif output_format == "excel":
                    output_file = f"{base_name}.xlsx"
                    output_path = os.path.join(self.upload_dir, output_file)
                    df.to_excel(output_path, index=False, sheet_name="Query_Result")
                    
                else:  # sqlite
                    output_file = f"{base_name}.db"
                    output_path = os.path.join(self.upload_dir, output_file)
                    output_conn = sqlite3.connect(output_path)
                    df.to_sql("query_result", output_conn, if_exists="replace", index=False)
                    output_conn.close()
                
            elif tables:
                # Extract specified tables
                if output_format == "sqlite":
                    # Multi-table SQLite output with COMPREHENSIVE constraint preservation
                    output_file = f"{base_name}.db"
                    output_path = os.path.join(self.upload_dir, output_file)
                    output_conn = sqlite3.connect(output_path)
                    output_cursor = output_conn.cursor()
                    
                    # Enable foreign key constraints in SQLite
                    output_cursor.execute("PRAGMA foreign_keys = ON")
                    logger.info("Enabled foreign key constraints in SQLite database")
                    
                    for table in tables:
                        # Get primary key columns from Azure SQL
                        pk_query = """
                            SELECT COLUMN_NAME
                            FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
                            WHERE OBJECTPROPERTY(OBJECT_ID(CONSTRAINT_SCHEMA + '.' + CONSTRAINT_NAME), 'IsPrimaryKey') = 1
                            AND TABLE_SCHEMA = ?
                            AND TABLE_NAME = ?
                            ORDER BY ORDINAL_POSITION
                        """
                        pk_cursor = source_conn.cursor()
                        pk_cursor.execute(pk_query, (schema, table))
                        primary_keys = [row[0] for row in pk_cursor.fetchall()]
                        pk_cursor.close()
                        
                        # Get foreign key constraints from Azure SQL
                        fk_query = """
                            SELECT 
                                fk.name AS constraint_name,
                                COL_NAME(fkc.parent_object_id, fkc.parent_column_id) AS column_name,
                                OBJECT_SCHEMA_NAME(fk.referenced_object_id) AS referenced_schema,
                                OBJECT_NAME(fk.referenced_object_id) AS referenced_table,
                                COL_NAME(fkc.referenced_object_id, fkc.referenced_column_id) AS referenced_column,
                                fk.delete_referential_action_desc,
                                fk.update_referential_action_desc
                            FROM sys.foreign_keys AS fk
                            INNER JOIN sys.foreign_key_columns AS fkc 
                                ON fk.object_id = fkc.constraint_object_id
                            WHERE OBJECT_SCHEMA_NAME(fk.parent_object_id) = ?
                            AND OBJECT_NAME(fk.parent_object_id) = ?
                            ORDER BY fk.name, fkc.constraint_column_id
                        """
                        fk_cursor = source_conn.cursor()
                        fk_cursor.execute(fk_query, (schema, table))
                        foreign_keys = fk_cursor.fetchall()
                        fk_cursor.close()
                        
                        # Get unique constraints from Azure SQL
                        unique_query = """
                            SELECT i.name AS constraint_name,
                                   COL_NAME(ic.object_id, ic.column_id) AS column_name
                            FROM sys.indexes AS i
                            INNER JOIN sys.index_columns AS ic 
                                ON i.object_id = ic.object_id AND i.index_id = ic.index_id
                            WHERE i.is_unique_constraint = 1
                            AND OBJECT_SCHEMA_NAME(i.object_id) = ?
                            AND OBJECT_NAME(i.object_id) = ?
                            ORDER BY i.name, ic.key_ordinal
                        """
                        unique_cursor = source_conn.cursor()
                        unique_cursor.execute(unique_query, (schema, table))
                        unique_constraints_raw = unique_cursor.fetchall()
                        unique_cursor.close()
                        
                        # Group unique constraints by constraint name
                        unique_constraints = {}
                        for constraint_name, column_name in unique_constraints_raw:
                            if constraint_name not in unique_constraints:
                                unique_constraints[constraint_name] = []
                            unique_constraints[constraint_name].append(column_name)
                        
                        # Get check constraints from Azure SQL
                        check_query = """
                            SELECT cc.name AS constraint_name,
                                   cc.definition AS check_clause
                            FROM sys.check_constraints AS cc
                            WHERE OBJECT_SCHEMA_NAME(cc.parent_object_id) = ?
                            AND OBJECT_NAME(cc.parent_object_id) = ?
                        """
                        check_cursor = source_conn.cursor()
                        check_cursor.execute(check_query, (schema, table))
                        check_constraints = check_cursor.fetchall()
                        check_cursor.close()
                        
                        # Get default constraints from Azure SQL
                        default_query = """
                            SELECT c.name AS column_name,
                                   dc.definition AS default_value
                            FROM sys.default_constraints AS dc
                            INNER JOIN sys.columns AS c 
                                ON dc.parent_object_id = c.object_id AND dc.parent_column_id = c.column_id
                            WHERE OBJECT_SCHEMA_NAME(dc.parent_object_id) = ?
                            AND OBJECT_NAME(dc.parent_object_id) = ?
                        """
                        default_cursor = source_conn.cursor()
                        default_cursor.execute(default_query, (schema, table))
                        default_constraints = {row[0]: row[1] for row in default_cursor.fetchall()}
                        default_cursor.close()
                        
                        # Get column information with comprehensive details
                        col_query = """
                            SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE, 
                                   CHARACTER_MAXIMUM_LENGTH, NUMERIC_PRECISION, NUMERIC_SCALE
                            FROM INFORMATION_SCHEMA.COLUMNS
                            WHERE TABLE_SCHEMA = ?
                            AND TABLE_NAME = ?
                            ORDER BY ORDINAL_POSITION
                        """
                        col_cursor = source_conn.cursor()
                        col_cursor.execute(col_query, (schema, table))
                        columns = col_cursor.fetchall()
                        col_cursor.close()
                        
                        # Read table data
                        query = f"SELECT * FROM [{schema}].[{table}]"
                        df = pd.read_sql(query, source_conn)
                        
                        # Create table with comprehensive schema including ALL constraints
                        if len(columns) > 0:
                            # Build CREATE TABLE statement with all constraints
                            col_defs = []
                            table_constraints = []
                            
                            for col_name, data_type, is_nullable, char_max_len, num_precision, num_scale in columns:
                                # Map SQL Server types to SQLite types
                                sqlite_type = self._map_sql_type_to_sqlite(data_type)
                                
                                # Build column definition
                                col_def = f'"{col_name}" {sqlite_type}'
                                
                                # Add NOT NULL constraint
                                if is_nullable == "NO":
                                    col_def += " NOT NULL"
                                
                                # Add DEFAULT constraint if exists
                                if col_name in default_constraints:
                                    default_value = default_constraints[col_name]
                                    # Clean up SQL Server default format (remove parentheses)
                                    default_value = default_value.strip("()")
                                    col_def += f" DEFAULT {default_value}"
                                
                                col_defs.append(col_def)
                            
                            # Add PRIMARY KEY constraint
                            if primary_keys:
                                pk_constraint = f"PRIMARY KEY ({', '.join([f'\"{pk}\"' for pk in primary_keys])})"
                                table_constraints.append(pk_constraint)
                                logger.info(f"Adding PRIMARY KEY constraint for {table}: {primary_keys}")
                            
                            # Add UNIQUE constraints
                            for constraint_name, columns_list in unique_constraints.items():
                                unique_constraint = f"UNIQUE ({', '.join([f'\"{col}\"' for col in columns_list])})"
                                table_constraints.append(unique_constraint)
                                logger.info(f"Adding UNIQUE constraint for {table}: {columns_list}")
                            
                            # Add CHECK constraints
                            for constraint_name, check_clause in check_constraints:
                                # Clean up SQL Server specific syntax
                                check_clause_clean = check_clause.strip("()")
                                check_constraint = f"CHECK {check_clause_clean}"
                                table_constraints.append(check_constraint)
                                logger.info(f"Adding CHECK constraint for {table}: {check_clause_clean}")
                            
                            # Add FOREIGN KEY constraints
                            # Group foreign keys by constraint name
                            fk_grouped = {}
                            for fk_name, col_name, ref_schema, ref_table, ref_col, delete_action, update_action in foreign_keys:
                                if fk_name not in fk_grouped:
                                    fk_grouped[fk_name] = {
                                        'columns': [],
                                        'ref_schema': ref_schema,
                                        'ref_table': ref_table,
                                        'ref_columns': [],
                                        'delete_action': delete_action,
                                        'update_action': update_action
                                    }
                                fk_grouped[fk_name]['columns'].append(col_name)
                                fk_grouped[fk_name]['ref_columns'].append(ref_col)
                            
                            for fk_name, fk_info in fk_grouped.items():
                                fk_cols = ', '.join([f'"{col}"' for col in fk_info['columns']])
                                ref_cols = ', '.join([f'"{col}"' for col in fk_info['ref_columns']])
                                fk_constraint = f'FOREIGN KEY ({fk_cols}) REFERENCES "{fk_info["ref_table"]}" ({ref_cols})'
                                
                                # Add ON DELETE and ON UPDATE actions
                                if fk_info['delete_action'] != 'NO_ACTION':
                                    fk_constraint += f" ON DELETE {fk_info['delete_action'].replace('_', ' ')}"
                                if fk_info['update_action'] != 'NO_ACTION':
                                    fk_constraint += f" ON UPDATE {fk_info['update_action'].replace('_', ' ')}"
                                
                                table_constraints.append(fk_constraint)
                                logger.info(f"Adding FOREIGN KEY constraint for {table}: {fk_info['columns']} -> {fk_info['ref_table']}.{fk_info['ref_columns']}")
                            
                            # Combine column definitions and table constraints
                            all_definitions = col_defs + table_constraints
                            create_table_sql = f"CREATE TABLE IF NOT EXISTS \"{table}\" ({', '.join(all_definitions)})"
                            
                            try:
                                output_cursor.execute(create_table_sql)
                                constraints_summary = []
                                if primary_keys:
                                    constraints_summary.append(f"PK({len(primary_keys)} cols)")
                                if unique_constraints:
                                    constraints_summary.append(f"UNIQUE({len(unique_constraints)} constraints)")
                                if check_constraints:
                                    constraints_summary.append(f"CHECK({len(check_constraints)} constraints)")
                                if fk_grouped:
                                    constraints_summary.append(f"FK({len(fk_grouped)} constraints)")
                                if default_constraints:
                                    constraints_summary.append(f"DEFAULT({len(default_constraints)} cols)")
                                
                                logger.info(f"Created table {table} with constraints: {', '.join(constraints_summary)}")
                            except Exception as e:
                                logger.warning(f"Failed to create table with constraints: {e}")
                                logger.warning(f"SQL: {create_table_sql}")
                                # Fallback to pandas if CREATE TABLE fails
                                df.to_sql(table, output_conn, if_exists="replace", index=False)
                                total_rows += len(df)
                                extracted_tables.append(table)
                                continue
                            
                            # Insert data using pandas
                            if len(df) > 0:
                                df.to_sql(table, output_conn, if_exists="append", index=False)
                        else:
                            # No column info, use pandas default
                            logger.warning(f"No column info found for table {table}, using pandas default")
                            df.to_sql(table, output_conn, if_exists="replace", index=False)
                        
                        total_rows += len(df)
                        extracted_tables.append(table)
                    
                    output_conn.commit()
                    output_conn.close()
                    
                elif output_format == "excel":
                    # Multi-sheet Excel output
                    output_file = f"{base_name}.xlsx"
                    output_path = os.path.join(self.upload_dir, output_file)
                    
                    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
                        for table in tables:
                            query = f"SELECT * FROM [{schema}].[{table}]"
                            df = pd.read_sql(query, source_conn)
                            # Excel sheet names limited to 31 characters
                            sheet_name = table[:31]
                            df.to_excel(writer, sheet_name=sheet_name, index=False)
                            total_rows += len(df)
                            extracted_tables.append(table)
                
                else:  # csv
                    # Multiple CSV files or single CSV
                    if len(tables) == 1:
                        output_file = f"{base_name}.csv"
                        output_path = os.path.join(self.upload_dir, output_file)
                        query = f"SELECT * FROM [{schema}].[{tables[0]}]"
                        df = pd.read_sql(query, source_conn)
                        df.to_csv(output_path, index=False)
                        total_rows = len(df)
                        extracted_tables = tables
                    else:
                        # Create subdirectory for multiple CSVs
                        output_dir = os.path.join(self.upload_dir, base_name)
                        os.makedirs(output_dir, exist_ok=True)
                        
                        for table in tables:
                            query = f"SELECT * FROM [{schema}].[{table}]"
                            df = pd.read_sql(query, source_conn)
                            csv_path = os.path.join(output_dir, f"{table}.csv")
                            df.to_csv(csv_path, index=False)
                            total_rows += len(df)
                            extracted_tables.append(table)
                        
                        output_file = base_name
                        output_path = output_dir
            
            else:
                source_conn.close()
                return False, "No extraction method specified (tables or sql_query)", None
            
            source_conn.close()
            
            # Prepare file info response
            file_info = {
                "dataset_name": base_name,
                "filename": output_file,
                "filepath": output_path,
                "file_type": output_format,
                "source": "azure_sql_connection",
                "tables": extracted_tables,
                "row_count": total_rows
            }
            
            logger.info(f"Successfully extracted {total_rows} rows from Azure SQL to {output_path}")
            return True, f"Successfully extracted {total_rows} rows from Azure SQL", file_info
            
        except ImportError:
            return False, "pyodbc package is required for Azure SQL connections", None
        except Exception as e:
            logger.error(f"Azure SQL extraction failed: {str(e)}")
            return False, f"Extraction failed: {str(e)}", None

    def test_sql_server_connection(
        self,
        host: str,
        port: str,
        database: str,
        username: str,
        password: str,
        schema: str = "dbo",
        driver: Optional[str] = None,
        encrypt: bool = True,
        trust_cert: bool = False,
        timeout: int = 30
    ) -> Tuple[bool, str, Optional[List[str]]]:
        """
        Test SQL Server database connection and retrieve table list.
        
        Args:
            host: SQL Server host/IP address
            port: SQL Server port (default: 1433)
            database: Database name
            username: Database username
            password: Database password
            schema: Database schema (default: dbo)
            driver: ODBC driver name (auto-detected if not provided)
            encrypt: Use encryption (default: True)
            trust_cert: Trust server certificate (default: False)
            timeout: Connection timeout in seconds
            
        Returns:
            Tuple of (success, message, tables_list)
        """
        try:
            import pyodbc
            
            # Auto-detect driver if not provided
            if not driver:
                driver = get_available_sql_driver()
                if not driver:
                    return False, "No SQL Server ODBC driver found. Please install ODBC Driver 17 or 18 for SQL Server.", None
            
            # Build connection string for SQL Server
            conn_str = (
                f'DRIVER={{{driver}}};'
                f'SERVER={host},{port};'
                f'DATABASE={database};'
                f'UID={username};'
                f'PWD={password};'
                f'Encrypt={"yes" if encrypt else "no"};'
                f'TrustServerCertificate={"yes" if trust_cert else "no"};'
                f'Connection Timeout={timeout};'
            )
            
            logger.info(f"Connecting to SQL Server: {host}:{port}/{database}")
            
            # Connect to database
            conn = pyodbc.connect(conn_str)
            cursor = conn.cursor()
            
            # Get list of tables from specified schema
            query = """
                SELECT TABLE_NAME 
                FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_SCHEMA = ? AND TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_NAME
            """
            cursor.execute(query, (schema,))
            tables = [row[0] for row in cursor.fetchall()]
            
            conn.close()
            
            if not tables:
                return False, f"No tables found in schema '{schema}'", None
            
            logger.info(f"SQL Server connection successful. Found {len(tables)} tables.")
            return True, f"Successfully connected. Found {len(tables)} tables in schema '{schema}'.", tables
            
        except ImportError:
            return False, "pyodbc package is required for SQL Server connections", None
        except Exception as e:
            logger.error(f"SQL Server connection test failed: {str(e)}")
            return False, f"Connection failed: {str(e)}", None
    
    def get_sql_server_table_preview(
        self,
        host: str,
        port: str,
        database: str,
        username: str,
        password: str,
        table_name: str,
        schema: str = "dbo",
        driver: Optional[str] = None,
        encrypt: bool = True,
        trust_cert: bool = False,
        timeout: int = 30,
        limit: int = 100
    ) -> Tuple[bool, str, Optional[pd.DataFrame]]:
        """
        Get preview of SQL Server table data.
        
        Args:
            host: SQL Server host/IP address
            port: SQL Server port
            database: Database name
            username: Database username
            password: Database password
            table_name: Name of table to preview
            schema: Database schema (default: dbo)
            driver: ODBC driver name
            encrypt: Use encryption
            trust_cert: Trust server certificate
            timeout: Connection timeout
            limit: Maximum number of rows to retrieve
            
        Returns:
            Tuple of (success, message, dataframe)
        """
        try:
            import pyodbc
            
            # Auto-detect driver if not provided
            if not driver:
                driver = get_available_sql_driver()
                if not driver:
                    return False, "No SQL Server ODBC driver found", None
            
            # Build connection string
            conn_str = (
                f'DRIVER={{{driver}}};'
                f'SERVER={host},{port};'
                f'DATABASE={database};'
                f'UID={username};'
                f'PWD={password};'
                f'Encrypt={"yes" if encrypt else "no"};'
                f'TrustServerCertificate={"yes" if trust_cert else "no"};'
                f'Connection Timeout={timeout};'
            )
            
            # Connect to database
            conn = pyodbc.connect(conn_str)
            
            # Query table preview with TOP clause
            query = f"SELECT TOP {limit} * FROM [{schema}].[{table_name}]"
            df = pd.read_sql(query, conn)
            conn.close()
            
            return True, f"Retrieved {len(df)} rows from {table_name}", df
            
        except ImportError:
            return False, "pyodbc package is required for SQL Server connections", None
        except Exception as e:
            logger.error(f"SQL Server table preview failed: {str(e)}")
            return False, f"Failed to preview table: {str(e)}", None
    
    def extract_sql_server_data(
        self,
        host: str,
        port: str,
        database: str,
        username: str,
        password: str,
        schema: str = "dbo",
        driver: Optional[str] = None,
        encrypt: bool = True,
        trust_cert: bool = False,
        timeout: int = 30,
        tables: Optional[List[str]] = None,
        sql_query: Optional[str] = None,
        output_format: str = "sqlite",
        output_name: Optional[str] = None
    ) -> Tuple[bool, str, Optional[Dict]]:
        """
        Extract data from SQL Server database and save as file with complete constraint preservation.
        
        Args:
            host: SQL Server host/IP address
            port: SQL Server port
            database: Database name
            username: Database username
            password: Database password
            schema: Database schema
            driver: ODBC driver name
            encrypt: Use encryption
            trust_cert: Trust server certificate
            timeout: Connection timeout
            tables: List of tables to extract
            sql_query: Custom SQL query to execute
            output_format: Format for output file (sqlite, csv, excel)
            output_name: Custom name for output file
            
        Returns:
            Tuple of (success, message, file_info_dict)
        """
        try:
            import pyodbc
            
            # Auto-detect driver if not provided
            if not driver:
                driver = get_available_sql_driver()
                if not driver:
                    return False, "No SQL Server ODBC driver found", None
            
            # Build connection string
            conn_str = (
                f'DRIVER={{{driver}}};'
                f'SERVER={host},{port};'
                f'DATABASE={database};'
                f'UID={username};'
                f'PWD={password};'
                f'Encrypt={"yes" if encrypt else "no"};'
                f'TrustServerCertificate={"yes" if trust_cert else "no"};'
                f'Connection Timeout={timeout};'
            )
            
            # Connect to source database
            source_conn = pyodbc.connect(conn_str)
            
            # Generate output filename with SESSION ID ONLY
            session_id = uuid.uuid4().hex[:12]
            if output_name:
                base_name = f"{session_id}_{output_name}"
            else:
                base_name = f"{session_id}_extracted_sqlserver_{database}"
            
            # Extract data based on method
            total_rows = 0
            extracted_tables = []
            
            if sql_query:
                # Extract using custom SQL query
                df = pd.read_sql(sql_query, source_conn)
                total_rows = len(df)
                extracted_tables = ["custom_query"]
                
                # Save as specified format
                if output_format == "csv":
                    output_file = f"{base_name}.csv"
                    output_path = os.path.join(self.upload_dir, output_file)
                    df.to_csv(output_path, index=False)
                    
                elif output_format == "excel":
                    output_file = f"{base_name}.xlsx"
                    output_path = os.path.join(self.upload_dir, output_file)
                    df.to_excel(output_path, index=False, sheet_name="Query_Result")
                    
                else:  # sqlite
                    output_file = f"{base_name}.db"
                    output_path = os.path.join(self.upload_dir, output_file)
                    output_conn = sqlite3.connect(output_path)
                    df.to_sql("query_result", output_conn, if_exists="replace", index=False)
                    output_conn.close()
                
            elif tables:
                # Extract specified tables
                if output_format == "sqlite":
                    # Multi-table SQLite output with COMPREHENSIVE constraint preservation
                    output_file = f"{base_name}.db"
                    output_path = os.path.join(self.upload_dir, output_file)
                    output_conn = sqlite3.connect(output_path)
                    output_cursor = output_conn.cursor()
                    
                    # Enable foreign key constraints in SQLite
                    output_cursor.execute("PRAGMA foreign_keys = ON")
                    logger.info("Enabled foreign key constraints in SQLite database")
                    
                    for table in tables:
                        # Clean table name - remove schema prefix if it exists
                        # Handle cases like "[dbo].[CUSTOMERS]" or "dbo.CUSTOMERS"
                        clean_table = table
                        if '.' in table:
                            # Split and take the last part (table name)
                            clean_table = table.split('.')[-1].strip('[]')
                        # Remove any remaining brackets
                        clean_table = clean_table.strip('[]')
                        
                        logger.info(f"Processing table: {table} -> cleaned: {clean_table}")
                        
                        # Get primary key columns from SQL Server
                        pk_query = """
                            SELECT COLUMN_NAME
                            FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
                            WHERE OBJECTPROPERTY(OBJECT_ID(CONSTRAINT_SCHEMA + '.' + CONSTRAINT_NAME), 'IsPrimaryKey') = 1
                            AND TABLE_SCHEMA = ?
                            AND TABLE_NAME = ?
                            ORDER BY ORDINAL_POSITION
                        """
                        pk_cursor = source_conn.cursor()
                        pk_cursor.execute(pk_query, (schema, clean_table))
                        primary_keys = [row[0] for row in pk_cursor.fetchall()]
                        pk_cursor.close()
                        
                        # Get foreign key constraints from SQL Server
                        fk_query = """
                            SELECT 
                                fk.name AS constraint_name,
                                COL_NAME(fkc.parent_object_id, fkc.parent_column_id) AS column_name,
                                OBJECT_SCHEMA_NAME(fk.referenced_object_id) AS referenced_schema,
                                OBJECT_NAME(fk.referenced_object_id) AS referenced_table,
                                COL_NAME(fkc.referenced_object_id, fkc.referenced_column_id) AS referenced_column,
                                fk.delete_referential_action_desc,
                                fk.update_referential_action_desc
                            FROM sys.foreign_keys AS fk
                            INNER JOIN sys.foreign_key_columns AS fkc 
                                ON fk.object_id = fkc.constraint_object_id
                            WHERE OBJECT_SCHEMA_NAME(fk.parent_object_id) = ?
                            AND OBJECT_NAME(fk.parent_object_id) = ?
                            ORDER BY fk.name, fkc.constraint_column_id
                        """
                        fk_cursor = source_conn.cursor()
                        fk_cursor.execute(fk_query, (schema, clean_table))
                        foreign_keys = fk_cursor.fetchall()
                        fk_cursor.close()
                        
                        # Get unique constraints from SQL Server
                        unique_query = """
                            SELECT i.name AS constraint_name,
                                   COL_NAME(ic.object_id, ic.column_id) AS column_name
                            FROM sys.indexes AS i
                            INNER JOIN sys.index_columns AS ic 
                                ON i.object_id = ic.object_id AND i.index_id = ic.index_id
                            WHERE i.is_unique_constraint = 1
                            AND OBJECT_SCHEMA_NAME(i.object_id) = ?
                            AND OBJECT_NAME(i.object_id) = ?
                            ORDER BY i.name, ic.key_ordinal
                        """
                        unique_cursor = source_conn.cursor()
                        unique_cursor.execute(unique_query, (schema, clean_table))
                        unique_constraints_raw = unique_cursor.fetchall()
                        unique_cursor.close()
                        
                        # Group unique constraints by constraint name
                        unique_constraints = {}
                        for constraint_name, column_name in unique_constraints_raw:
                            if constraint_name not in unique_constraints:
                                unique_constraints[constraint_name] = []
                            unique_constraints[constraint_name].append(column_name)
                        
                        # Get check constraints from SQL Server
                        check_query = """
                            SELECT cc.name AS constraint_name,
                                   cc.definition AS check_clause
                            FROM sys.check_constraints AS cc
                            WHERE OBJECT_SCHEMA_NAME(cc.parent_object_id) = ?
                            AND OBJECT_NAME(cc.parent_object_id) = ?
                        """
                        check_cursor = source_conn.cursor()
                        check_cursor.execute(check_query, (schema, clean_table))
                        check_constraints = check_cursor.fetchall()
                        check_cursor.close()
                        
                        # Get default constraints from SQL Server
                        default_query = """
                            SELECT c.name AS column_name,
                                   dc.definition AS default_value
                            FROM sys.default_constraints AS dc
                            INNER JOIN sys.columns AS c 
                                ON dc.parent_object_id = c.object_id AND dc.parent_column_id = c.column_id
                            WHERE OBJECT_SCHEMA_NAME(dc.parent_object_id) = ?
                            AND OBJECT_NAME(dc.parent_object_id) = ?
                        """
                        default_cursor = source_conn.cursor()
                        default_cursor.execute(default_query, (schema, clean_table))
                        default_constraints = {row[0]: row[1] for row in default_cursor.fetchall()}
                        default_cursor.close()
                        
                        # Get column information with comprehensive details
                        col_query = """
                            SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE, 
                                   CHARACTER_MAXIMUM_LENGTH, NUMERIC_PRECISION, NUMERIC_SCALE
                            FROM INFORMATION_SCHEMA.COLUMNS
                            WHERE TABLE_SCHEMA = ?
                            AND TABLE_NAME = ?
                            ORDER BY ORDINAL_POSITION
                        """
                        col_cursor = source_conn.cursor()
                        col_cursor.execute(col_query, (schema, clean_table))
                        columns = col_cursor.fetchall()
                        col_cursor.close()
                        
                        # Read table data
                        query = f"SELECT * FROM [{schema}].[{clean_table}]"
                        df = pd.read_sql(query, source_conn)
                        
                        # Create table with comprehensive schema including ALL constraints
                        if len(columns) > 0:
                            # Build CREATE TABLE statement with all constraints
                            col_defs = []
                            table_constraints = []
                            
                            for col_name, data_type, is_nullable, char_max_len, num_precision, num_scale in columns:
                                # Map SQL Server types to SQLite types
                                sqlite_type = self._map_sql_type_to_sqlite(data_type)
                                
                                # Build column definition
                                col_def = f'"{col_name}" {sqlite_type}'
                                
                                # Add NOT NULL constraint
                                if is_nullable == "NO":
                                    col_def += " NOT NULL"
                                
                                # Add DEFAULT constraint if exists
                                if col_name in default_constraints:
                                    default_value = default_constraints[col_name]
                                    # Clean up SQL Server default format (remove parentheses)
                                    default_value = default_value.strip("()")
                                    col_def += f" DEFAULT {default_value}"
                                
                                col_defs.append(col_def)
                            
                            # Add PRIMARY KEY constraint
                            if primary_keys:
                                pk_constraint = f"PRIMARY KEY ({', '.join([f'\"{pk}\"' for pk in primary_keys])})"
                                table_constraints.append(pk_constraint)
                                logger.info(f"Adding PRIMARY KEY constraint for {clean_table}: {primary_keys}")
                            
                            # Add UNIQUE constraints
                            for constraint_name, columns_list in unique_constraints.items():
                                unique_constraint = f"UNIQUE ({', '.join([f'\"{col}\"' for col in columns_list])})"
                                table_constraints.append(unique_constraint)
                                logger.info(f"Adding UNIQUE constraint for {clean_table}: {columns_list}")
                            
                            # Add CHECK constraints
                            for constraint_name, check_clause in check_constraints:
                                # Clean up SQL Server specific syntax
                                check_clause_clean = check_clause.strip("()")
                                check_constraint = f"CHECK {check_clause_clean}"
                                table_constraints.append(check_constraint)
                                logger.info(f"Adding CHECK constraint for {clean_table}: {check_clause_clean}")
                            
                            # Add FOREIGN KEY constraints
                            # Group foreign keys by constraint name
                            fk_grouped = {}
                            for fk_name, col_name, ref_schema, ref_table, ref_col, delete_action, update_action in foreign_keys:
                                if fk_name not in fk_grouped:
                                    fk_grouped[fk_name] = {
                                        'columns': [],
                                        'ref_schema': ref_schema,
                                        'ref_table': ref_table,
                                        'ref_columns': [],
                                        'delete_action': delete_action,
                                        'update_action': update_action
                                    }
                                fk_grouped[fk_name]['columns'].append(col_name)
                                fk_grouped[fk_name]['ref_columns'].append(ref_col)
                            
                            for fk_name, fk_info in fk_grouped.items():
                                fk_cols = ', '.join([f'"{col}"' for col in fk_info['columns']])
                                ref_cols = ', '.join([f'"{col}"' for col in fk_info['ref_columns']])
                                fk_constraint = f'FOREIGN KEY ({fk_cols}) REFERENCES "{fk_info["ref_table"]}" ({ref_cols})'
                                
                                # Add ON DELETE and ON UPDATE actions
                                if fk_info['delete_action'] != 'NO_ACTION':
                                    fk_constraint += f" ON DELETE {fk_info['delete_action'].replace('_', ' ')}"
                                if fk_info['update_action'] != 'NO_ACTION':
                                    fk_constraint += f" ON UPDATE {fk_info['update_action'].replace('_', ' ')}"
                                
                                table_constraints.append(fk_constraint)
                                logger.info(f"Adding FOREIGN KEY constraint for {clean_table}: {fk_info['columns']} -> {fk_info['ref_table']}.{fk_info['ref_columns']}")
                            
                            # Combine column definitions and table constraints
                            all_definitions = col_defs + table_constraints
                            create_table_sql = f"CREATE TABLE IF NOT EXISTS \"{clean_table}\" ({', '.join(all_definitions)})"
                            
                            try:
                                output_cursor.execute(create_table_sql)
                                constraints_summary = []
                                if primary_keys:
                                    constraints_summary.append(f"PK({len(primary_keys)} cols)")
                                if unique_constraints:
                                    constraints_summary.append(f"UNIQUE({len(unique_constraints)} constraints)")
                                if check_constraints:
                                    constraints_summary.append(f"CHECK({len(check_constraints)} constraints)")
                                if fk_grouped:
                                    constraints_summary.append(f"FK({len(fk_grouped)} constraints)")
                                if default_constraints:
                                    constraints_summary.append(f"DEFAULT({len(default_constraints)} cols)")
                                
                                logger.info(f"Created table {clean_table} with constraints: {', '.join(constraints_summary)}")
                            except Exception as e:
                                logger.warning(f"Failed to create table with constraints: {e}")
                                logger.warning(f"SQL: {create_table_sql}")
                                # Fallback to pandas if CREATE TABLE fails
                                df.to_sql(clean_table, output_conn, if_exists="replace", index=False)
                                total_rows += len(df)
                                extracted_tables.append(clean_table)
                                continue
                            
                            # Insert data using pandas
                            if len(df) > 0:
                                df.to_sql(clean_table, output_conn, if_exists="append", index=False)
                        else:
                            # No column info, use pandas default
                            logger.warning(f"No column info found for table {clean_table}, using pandas default")
                            df.to_sql(clean_table, output_conn, if_exists="replace", index=False)
                        
                        total_rows += len(df)
                        extracted_tables.append(clean_table)
                    
                    output_conn.commit()
                    output_conn.close()
                    
                elif output_format == "excel":
                    # Multi-sheet Excel output
                    output_file = f"{base_name}.xlsx"
                    output_path = os.path.join(self.upload_dir, output_file)
                    
                    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
                        for table in tables:
                            # Clean table name (remove schema prefix if present)
                            clean_table = table.split('.')[-1].strip('[]') if '.' in table else table.strip('[]')
                            
                            query = f"SELECT * FROM [{schema}].[{clean_table}]"
                            df = pd.read_sql(query, source_conn)
                            # Excel sheet names limited to 31 characters
                            sheet_name = clean_table[:31]
                            df.to_excel(writer, sheet_name=sheet_name, index=False)
                            total_rows += len(df)
                            extracted_tables.append(clean_table)
                
                else:  # csv
                    # Multiple CSV files or single CSV
                    if len(tables) == 1:
                        # Clean table name (remove schema prefix if present)
                        clean_table_single = tables[0].split('.')[-1].strip('[]') if '.' in tables[0] else tables[0].strip('[]')
                        
                        output_file = f"{base_name}.csv"
                        output_path = os.path.join(self.upload_dir, output_file)
                        query = f"SELECT * FROM [{schema}].[{clean_table_single}]"
                        df = pd.read_sql(query, source_conn)
                        df.to_csv(output_path, index=False)
                        total_rows = len(df)
                        extracted_tables = [clean_table_single]
                    else:
                        # Create subdirectory for multiple CSVs
                        output_dir = os.path.join(self.upload_dir, base_name)
                        os.makedirs(output_dir, exist_ok=True)
                        
                        for table in tables:
                            # Clean table name (remove schema prefix if present)
                            clean_table = table.split('.')[-1].strip('[]') if '.' in table else table.strip('[]')
                            
                            query = f"SELECT * FROM [{schema}].[{clean_table}]"
                            df = pd.read_sql(query, source_conn)
                            csv_path = os.path.join(output_dir, f"{clean_table}.csv")
                            df.to_csv(csv_path, index=False)
                            total_rows += len(df)
                            extracted_tables.append(clean_table)
                        
                        output_file = base_name
                        output_path = output_dir
            
            else:
                source_conn.close()
                return False, "No extraction method specified (tables or sql_query)", None
            
            # Don't close here - let finally block handle it
            # source_conn.close()
            
            # Prepare file info response
            file_info = {
                "dataset_name": base_name,
                "filename": output_file,
                "filepath": output_path,
                "file_type": output_format,
                "source": "sql_server_connection",
                "tables": extracted_tables,
                "row_count": total_rows
            }
            
            logger.info(f"Successfully extracted {total_rows} rows from SQL Server to {output_path}")
            return True, f"Successfully extracted {total_rows} rows from SQL Server", file_info
            
        except ImportError:
            return False, "pyodbc package is required for SQL Server connections", None
        except Exception as e:
            logger.error(f"SQL Server extraction failed: {str(e)}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            return False, f"Extraction failed: {str(e)}", None
        finally:
            # =====SQLSERVER_CLEANUP_SECTION_MARKER===== #
            # Clean up connections safely
            try:
                if 'source_conn' in locals() and source_conn:
                    source_conn.close()
                    logger.info("SQL Server connection closed")
            except Exception as e:
                logger.warning(f"Error closing SQL Server connection: {e}")

    def test_snowflake_connection(
        self,
        account: str,
        user: str,
        password: str,
        warehouse: str,
        database: str,
        schema: str = "PUBLIC",
        role: Optional[str] = None,
        authenticator: str = "snowflake"
    ) -> Tuple[bool, str, Optional[List[str]], Optional[Dict]]:
        """
        Test Snowflake database connection and extract schema metadata for all tables.
        Schema is stored but not displayed in UI (like Azure SQL pattern).
        
        Args:
            account: Snowflake account identifier (e.g., xy12345.us-east-1)
            user: Snowflake username
            password: Snowflake password
            warehouse: Snowflake warehouse name
            database: Database name
            schema: Schema name (default: PUBLIC)
            role: Snowflake role (optional)
            authenticator: Authentication type (snowflake or externalbrowser)
            
        Returns:
            Tuple of (success, message, tables_list, schema_dict)
        """
        try:
            import snowflake.connector
            from snowflake.connector import DictCursor
            
            logger.info(f"Connecting to Snowflake: {account}/{database}/{schema}")
            
            # Build connection parameters
            conn_params = {
                'user': user,
                'password': password,
                'account': account,
                'warehouse': warehouse,
                'database': database,
                'schema': schema,
                'authenticator': authenticator
            }
            
            if role:
                conn_params['role'] = role
            
            # Connect to Snowflake
            conn = snowflake.connector.connect(**conn_params)
            cursor = conn.cursor(DictCursor)
            
            # Get list of tables in the schema
            cursor.execute("SHOW TABLES")
            tables_result = cursor.fetchall()
            # Handle case sensitivity - Snowflake returns 'name' in lowercase
            tables = [row.get('name') or row.get('NAME') for row in tables_result]
            
            if not tables:
                cursor.close()
                conn.close()
                return False, f"No tables found in schema '{schema}'", None, None
            
            logger.info(f"Snowflake connection successful. Found {len(tables)} tables. Extracting schema metadata...")
            
            # Extract schema metadata for all tables (like Azure SQL)
            schema_data = {}
            
            for table in tables:
                table_schema = {
                    "columns": [],
                    "primary_keys": [],
                    "foreign_keys": [],
                    "unique_constraints": [],
                    "row_count": 0
                }
                
                # Get primary keys
                try:
                    pk_query = f"SHOW PRIMARY KEYS IN TABLE {schema}.{table}"
                    cursor.execute(pk_query)
                    pk_results = cursor.fetchall()
                    for row in pk_results:
                        col_name = row.get('column_name') or row.get('COLUMN_NAME') or row.get('Column_Name')
                        if col_name and col_name not in table_schema["primary_keys"]:
                            table_schema["primary_keys"].append(col_name)
                except Exception as e:
                    logger.warning(f"Could not get primary keys for {table}: {e}")
                
                # Get foreign keys
                try:
                    fk_query = f"SHOW IMPORTED KEYS IN TABLE {schema}.{table}"
                    cursor.execute(fk_query)
                    fk_results = cursor.fetchall()
                    for row in fk_results:
                        fk_col = row.get('fk_column_name') or row.get('FK_COLUMN_NAME')
                        pk_table = row.get('pk_table_name') or row.get('PK_TABLE_NAME')
                        pk_col = row.get('pk_column_name') or row.get('PK_COLUMN_NAME')
                        if fk_col and pk_table and pk_col:
                            table_schema["foreign_keys"].append({
                                "column": fk_col,
                                "references_table": pk_table,
                                "references_column": pk_col
                            })
                except Exception as e:
                    logger.warning(f"Could not get foreign keys for {table}: {e}")
                
                # Get unique constraints
                try:
                    unique_query = f"SHOW UNIQUE KEYS IN TABLE {schema}.{table}"
                    cursor.execute(unique_query)
                    unique_results = cursor.fetchall()
                    unique_dict = {}
                    for row in unique_results:
                        constraint_name = row.get('constraint_name') or row.get('CONSTRAINT_NAME', '')
                        column_name = row.get('column_name') or row.get('COLUMN_NAME')
                        if constraint_name and column_name:
                            if constraint_name not in unique_dict:
                                unique_dict[constraint_name] = []
                            unique_dict[constraint_name].append(column_name)
                    table_schema["unique_constraints"] = [
                        {"columns": cols} for cols in unique_dict.values()
                    ]
                except Exception as e:
                    logger.warning(f"Could not get unique keys for {table}: {e}")
                
                # Get column information
                try:
                    col_query = f"DESCRIBE TABLE {schema}.{table}"
                    cursor.execute(col_query)
                    desc_results = cursor.fetchall()
                    for row in desc_results:
                        # Snowflake DictCursor returns uppercase keys
                        col_name = row.get('name') or row.get('NAME', '')
                        col_type = row.get('type') or row.get('TYPE', '')
                        nullable_val = row.get('null?') or row.get('NULL?', 'N')
                        table_schema["columns"].append({
                            "name": col_name,
                            "type": col_type,
                            "nullable": nullable_val == 'Y',
                            "default": row.get('default') or row.get('DEFAULT'),
                            "is_primary_key": col_name in table_schema["primary_keys"]
                        })
                except Exception as e:
                    logger.warning(f"Could not describe table {table}: {e}")
                
                # Get row count
                try:
                    count_query = f"SELECT COUNT(*) as cnt FROM {schema}.{table}"
                    cursor.execute(count_query)
                    count_result = cursor.fetchone()
                    # Snowflake DictCursor returns uppercase keys
                    row_count = count_result.get('cnt') or count_result.get('CNT') if count_result else 0
                    table_schema["row_count"] = row_count
                except Exception as e:
                    logger.warning(f"Could not get row count for {table}: {e}")
                
                schema_data[table] = table_schema
                logger.info(f"✅ Schema for {table}: {len(table_schema['columns'])} cols, "
                           f"{len(table_schema['primary_keys'])} PKs, {len(table_schema['foreign_keys'])} FKs")
            
            cursor.close()
            conn.close()
            
            logger.info(f"✅ Successfully extracted schema for {len(tables)} tables (stored for later use)")
            return True, f"Successfully connected. Found {len(tables)} tables.", tables, schema_data
            
        except ImportError:
            return False, "snowflake-connector-python package is required for Snowflake connections. Please install it: pip install snowflake-connector-python", None, None
        except Exception as e:
            logger.error(f"Snowflake connection test failed: {str(e)}")
            return False, f"Connection failed: {str(e)}", None, None
    
    def get_snowflake_schema_only(
        self,
        account: str,
        user: str,
        password: str,
        warehouse: str,
        database: str,
        schema: str = "PUBLIC",
        role: Optional[str] = None,
        authenticator: str = "snowflake",
        tables: Optional[List[str]] = None
    ) -> Tuple[bool, str, Optional[Dict]]:
        """
        Extract only schema metadata from Snowflake tables (no data extraction).
        Much faster than full data extraction - only retrieves table structure and constraints.
        
        Args:
            account: Snowflake account identifier
            user: Snowflake username
            password: Snowflake password
            warehouse: Snowflake warehouse name
            database: Database name
            schema: Schema name (default: PUBLIC)
            role: Snowflake role (optional)
            authenticator: Authentication method (default: snowflake)
            tables: List of tables to extract schema from (None = all tables)
            
        Returns:
            Tuple of (success, message, schema_dict)
        """
        try:
            import snowflake.connector
            from snowflake.connector import DictCursor
            
            # Build connection parameters
            conn_params = {
                'user': user,
                'password': password,
                'account': account,
                'warehouse': warehouse,
                'database': database,
                'schema': schema,
                'authenticator': authenticator
            }
            
            if role:
                conn_params['role'] = role
            
            # Connect to Snowflake
            conn = snowflake.connector.connect(**conn_params)
            cursor = conn.cursor(DictCursor)
            
            # Get list of tables if not specified
            if not tables:
                cursor.execute("SHOW TABLES")
                tables_result = cursor.fetchall()
                # Handle case sensitivity - Snowflake returns 'name' in lowercase
                tables = [row.get('name') or row.get('NAME') for row in tables_result]
            
            if not tables:
                cursor.close()
                conn.close()
                return False, f"No tables found in schema '{schema}'", None
            
            logger.info(f"Extracting schema for {len(tables)} Snowflake tables...")
            
            # Extract schema for each table
            schema_data = {}
            
            for table in tables:
                table_schema = {
                    "columns": [],
                    "primary_keys": [],
                    "foreign_keys": [],
                    "unique_constraints": [],
                    "check_constraints": []
                }
                
                # Get primary keys
                try:
                    pk_query = f"SHOW PRIMARY KEYS IN TABLE {schema}.{table}"
                    cursor.execute(pk_query)
                    pk_results = cursor.fetchall()
                    for row in pk_results:
                        col_name = row.get('column_name') or row.get('COLUMN_NAME') or row.get('Column_Name')
                        if col_name and col_name not in table_schema["primary_keys"]:
                            table_schema["primary_keys"].append(col_name)
                except Exception as e:
                    logger.warning(f"Could not get primary keys for {table}: {e}")
                
                # Get foreign keys
                try:
                    fk_query = f"SHOW IMPORTED KEYS IN TABLE {schema}.{table}"
                    cursor.execute(fk_query)
                    fk_results = cursor.fetchall()
                    for row in fk_results:
                        fk_col = row.get('fk_column_name') or row.get('FK_COLUMN_NAME')
                        pk_table = row.get('pk_table_name') or row.get('PK_TABLE_NAME')
                        pk_col = row.get('pk_column_name') or row.get('PK_COLUMN_NAME')
                        if fk_col and pk_table and pk_col:
                            table_schema["foreign_keys"].append({
                                "column": fk_col,
                                "references_table": pk_table,
                                "references_column": pk_col
                            })
                except Exception as e:
                    logger.warning(f"Could not get foreign keys for {table}: {e}")
                
                # Get unique constraints
                try:
                    unique_query = f"SHOW UNIQUE KEYS IN TABLE {schema}.{table}"
                    cursor.execute(unique_query)
                    unique_results = cursor.fetchall()
                    unique_dict = {}
                    for row in unique_results:
                        constraint_name = row.get('constraint_name') or row.get('CONSTRAINT_NAME', '')
                        column_name = row.get('column_name') or row.get('COLUMN_NAME')
                        if constraint_name and column_name:
                            if constraint_name not in unique_dict:
                                unique_dict[constraint_name] = []
                            unique_dict[constraint_name].append(column_name)
                    table_schema["unique_constraints"] = [
                        {"columns": cols} for cols in unique_dict.values()
                    ]
                except Exception as e:
                    logger.warning(f"Could not get unique keys for {table}: {e}")
                
                # Get column information
                try:
                    col_query = f"DESCRIBE TABLE {schema}.{table}"
                    cursor.execute(col_query)
                    desc_results = cursor.fetchall()
                    for row in desc_results:
                        # Snowflake DictCursor returns uppercase keys
                        col_name = row.get('name') or row.get('NAME', '')
                        col_type = row.get('type') or row.get('TYPE', '')
                        nullable_val = row.get('null?') or row.get('NULL?', 'N')
                        table_schema["columns"].append({
                            "name": col_name,
                            "type": col_type,
                            "nullable": nullable_val == 'Y',
                            "default": row.get('default') or row.get('DEFAULT'),
                            "is_primary_key": col_name in table_schema["primary_keys"]
                        })
                except Exception as e:
                    logger.warning(f"Could not describe table {table}: {e}")
                
                # Get row count
                try:
                    count_query = f"SELECT COUNT(*) as cnt FROM {schema}.{table}"
                    cursor.execute(count_query)
                    count_result = cursor.fetchone()
                    # Snowflake DictCursor returns uppercase keys
                    row_count = count_result.get('cnt') or count_result.get('CNT') if count_result else 0
                    table_schema["row_count"] = row_count
                except Exception as e:
                    logger.warning(f"Could not get row count for {table}: {e}")
                    table_schema["row_count"] = 0
                
                schema_data[table] = table_schema
                logger.info(f"✅ Extracted schema for {table}: {len(table_schema['columns'])} columns, "
                           f"{len(table_schema['primary_keys'])} PKs, {len(table_schema['foreign_keys'])} FKs")
            
            cursor.close()
            conn.close()
            
            return True, f"Successfully extracted schema for {len(schema_data)} tables", schema_data
            
        except ImportError:
            return False, "snowflake-connector-python package is required", None
        except Exception as e:
            logger.error(f"Snowflake schema extraction failed: {str(e)}")
            return False, f"Schema extraction failed: {str(e)}", None
    
    def get_snowflake_table_preview(
        self,
        account: str,
        user: str,
        password: str,
        warehouse: str,
        database: str,
        table_name: str,
        schema: str = "PUBLIC",
        role: Optional[str] = None,
        authenticator: str = "snowflake",
        limit: int = 100
    ) -> Tuple[bool, str, Optional[pd.DataFrame]]:
        """
        Get preview of Snowflake table data.
        
        Args:
            account: Snowflake account identifier
            user: Snowflake username
            password: Snowflake password
            warehouse: Snowflake warehouse name
            database: Database name
            table_name: Name of table to preview
            schema: Schema name (default: PUBLIC)
            role: Snowflake role (optional)
            authenticator: Authentication type
            limit: Maximum number of rows to retrieve
            
        Returns:
            Tuple of (success, message, dataframe)
        """
        try:
            import snowflake.connector
            
            # Build connection parameters
            conn_params = {
                'user': user,
                'password': password,
                'account': account,
                'warehouse': warehouse,
                'database': database,
                'schema': schema,
                'authenticator': authenticator
            }
            
            if role:
                conn_params['role'] = role
            
            # Connect to Snowflake
            conn = snowflake.connector.connect(**conn_params)
            
            # Query table preview with LIMIT clause
            query = f"SELECT * FROM {table_name} LIMIT {limit}"
            df = pd.read_sql(query, conn)
            conn.close()
            
            return True, f"Retrieved {len(df)} rows from {table_name}", df
            
        except ImportError:
            return False, "snowflake-connector-python package is required for Snowflake connections", None
        except Exception as e:
            logger.error(f"Snowflake table preview failed: {str(e)}")
            return False, f"Failed to preview table: {str(e)}", None
    
    def extract_snowflake_data(
        self,
        account: str,
        user: str,
        password: str,
        warehouse: str,
        database: str,
        schema: str = "PUBLIC",
        role: Optional[str] = None,
        authenticator: str = "snowflake",
        tables: Optional[List[str]] = None,
        sql_query: Optional[str] = None,
        output_format: str = "sqlite",
        output_name: Optional[str] = None,
        pre_extracted_schema: Optional[Dict] = None
    ) -> Tuple[bool, str, Optional[Dict]]:
        """
        Extract data from Snowflake database and save as file with complete constraint preservation.
        VERSION: 2026-01-07 10:40 - WITH PRE-EXTRACTED SCHEMA SUPPORT
        
        Args:
            account: Snowflake account identifier
            user: Snowflake username
            password: Snowflake password
            warehouse: Snowflake warehouse name
            database: Database name
            schema: Schema name (default: PUBLIC)
            role: Snowflake role (optional)
            authenticator: Authentication type
            tables: List of tables to extract
            sql_query: Custom SQL query to execute
            output_format: Format for output file (sqlite, csv, excel)
            output_name: Custom name for output file
            
        Returns:
            Tuple of (success, message, file_info_dict)
        """
        try:
            import snowflake.connector
            from snowflake.connector import DictCursor
            
            # Build connection parameters
            conn_params = {
                'user': user,
                'password': password,
                'account': account,
                'warehouse': warehouse,
                'database': database,
                'schema': schema,
                'authenticator': authenticator
            }
            
            if role:
                conn_params['role'] = role
            
            # Connect to source database
            source_conn = snowflake.connector.connect(**conn_params)
            source_cursor = source_conn.cursor(DictCursor)
            
            # Generate output filename with SESSION ID ONLY
            session_id = uuid.uuid4().hex[:12]
            if output_name:
                base_name = f"{session_id}_{output_name}"
            else:
                base_name = f"{session_id}_extracted_snowflake_{database}"
            
            # Extract data based on method
            total_rows = 0
            extracted_tables = []
            
            if sql_query:
                # Extract using custom SQL query
                df = pd.read_sql(sql_query, source_conn)
                total_rows = len(df)
                extracted_tables = ["custom_query"]
                
                # Save as specified format
                if output_format == "csv":
                    output_file = f"{base_name}.csv"
                    output_path = os.path.join(self.upload_dir, output_file)
                    df.to_csv(output_path, index=False)
                    
                elif output_format == "excel":
                    output_file = f"{base_name}.xlsx"
                    output_path = os.path.join(self.upload_dir, output_file)
                    df.to_excel(output_path, index=False, sheet_name="Query_Result")
                    
                else:  # sqlite
                    output_file = f"{base_name}.db"
                    output_path = os.path.join(self.upload_dir, output_file)
                    output_conn = sqlite3.connect(output_path)
                    df.to_sql("query_result", output_conn, if_exists="replace", index=False)
                    output_conn.close()
                
            elif tables:
                # Extract specified tables
                if output_format == "sqlite":
                    # Multi-table SQLite output with COMPREHENSIVE constraint preservation
                    output_file = f"{base_name}.db"
                    output_path = os.path.join(self.upload_dir, output_file)
                    output_conn = sqlite3.connect(output_path)
                    output_cursor = output_conn.cursor()
                    
                    # Enable foreign key constraints in SQLite
                    output_cursor.execute("PRAGMA foreign_keys = ON")
                    logger.info("Enabled foreign key constraints in SQLite database")
                    
                    for table in tables:
                        logger.info(f"Processing Snowflake table: {table}")
                        
                        # Use pre-extracted schema if available (from Test Connection)
                        if pre_extracted_schema and table in pre_extracted_schema:
                            logger.info(f"✅ Using pre-extracted schema for {table} (from Test Connection)")
                            table_schema = pre_extracted_schema[table]
                            primary_keys = table_schema.get("primary_keys", [])
                            
                            # Convert FK format from pre-extracted schema
                            foreign_keys = []
                            for fk in table_schema.get("foreign_keys", []):
                                foreign_keys.append({
                                    'CONSTRAINT_NAME': '',
                                    'COLUMN_NAME': fk['column'],
                                    'REFERENCED_TABLE': fk['references_table'],
                                    'REFERENCED_COLUMN': fk['references_column']
                                })
                            
                            # Convert unique constraints format
                            unique_constraints = {}
                            for idx, uc in enumerate(table_schema.get("unique_constraints", [])):
                                constraint_name = f"UQ_{table}_{idx+1}"
                                unique_constraints[constraint_name] = uc.get("columns", [])
                            
                            # Use pre-extracted column info
                            columns_info = []
                            for col in table_schema.get("columns", []):
                                columns_info.append({
                                    'COLUMN_NAME': col['name'],
                                    'DATA_TYPE': col['type'],
                                    'IS_NULLABLE': 'Y' if col.get('nullable', True) else 'N',
                                    'COLUMN_DEFAULT': col.get('default')
                                })
                            
                            logger.info(f"Schema from Test Connection: {len(primary_keys)} PKs, {len(foreign_keys)} FKs, {len(unique_constraints)} UQs")
                        else:
                            # Fallback: Query Snowflake for schema (backward compatibility)
                            if pre_extracted_schema:
                                logger.warning(f"Table {table} not found in pre-extracted schema, querying Snowflake...")
                            
                            # Get primary key columns from Snowflake using SHOW PRIMARY KEYS
                            primary_keys = []
                            try:
                                pk_query = f"SHOW PRIMARY KEYS IN TABLE {schema}.{table}"
                                source_cursor.execute(pk_query)
                                pk_results = source_cursor.fetchall()
                                # Handle both uppercase and lowercase column names
                                for row in pk_results:
                                    col_name = row.get('column_name') or row.get('COLUMN_NAME') or row.get('Column_Name')
                                    if col_name:
                                        primary_keys.append(col_name)
                                if primary_keys:
                                    logger.info(f"Found primary keys for {table}: {primary_keys}")
                            except Exception as e:
                                logger.warning(f"Could not get primary keys for {table}: {e}")
                        
                        # Get foreign key constraints from Snowflake using SHOW IMPORTED KEYS
                        if not (pre_extracted_schema and table in pre_extracted_schema):
                            foreign_keys = []
                            try:
                                fk_query = f"SHOW IMPORTED KEYS IN TABLE {schema}.{table}"
                                source_cursor.execute(fk_query)
                                fk_results = source_cursor.fetchall()
                                for row in fk_results:
                                    fk_col = row.get('fk_column_name') or row.get('FK_COLUMN_NAME')
                                    pk_table = row.get('pk_table_name') or row.get('PK_TABLE_NAME')
                                    pk_col = row.get('pk_column_name') or row.get('PK_COLUMN_NAME')
                                    if fk_col and pk_table and pk_col:
                                        foreign_keys.append({
                                            'CONSTRAINT_NAME': row.get('fk_name', row.get('FK_NAME', '')),
                                            'COLUMN_NAME': fk_col,
                                            'REFERENCED_TABLE': pk_table,
                                            'REFERENCED_COLUMN': pk_col
                                        })
                                if foreign_keys:
                                    logger.info(f"Found foreign keys for {table}: {len(foreign_keys)}")
                            except Exception as e:
                                logger.warning(f"Could not get foreign keys for {table}: {e}")
                            
                            # Get unique constraints from Snowflake using SHOW UNIQUE KEYS
                            unique_constraints = {}
                            try:
                                unique_query = f"SHOW UNIQUE KEYS IN TABLE {schema}.{table}"
                                source_cursor.execute(unique_query)
                                unique_results = source_cursor.fetchall()
                                for row in unique_results:
                                    constraint_name = row.get('constraint_name') or row.get('CONSTRAINT_NAME', '')
                                    column_name = row.get('column_name') or row.get('COLUMN_NAME')
                                    if constraint_name and column_name:
                                        if constraint_name not in unique_constraints:
                                            unique_constraints[constraint_name] = []
                                        unique_constraints[constraint_name].append(column_name)
                                if unique_constraints:
                                    logger.info(f"Found unique constraints for {table}: {len(unique_constraints)}")
                            except Exception as e:
                                logger.warning(f"Could not get unique keys for {table}: {e}")
                            
                            # Get column information using DESCRIBE TABLE
                            columns_info = []
                            try:
                                col_query = f"DESCRIBE TABLE {schema}.{table}"
                                source_cursor.execute(col_query)
                                desc_results = source_cursor.fetchall()
                                for row in desc_results:
                                    # Handle case sensitivity - Snowflake DictCursor returns uppercase keys
                                    col_name = row.get('name') or row.get('NAME', '')
                                    col_type = row.get('type') or row.get('TYPE', '')
                                    is_nullable = row.get('null?') or row.get('NULL?', 'Y')
                                    columns_info.append({
                                        'COLUMN_NAME': col_name,
                                        'DATA_TYPE': col_type,
                                        'IS_NULLABLE': is_nullable,
                                        'COLUMN_DEFAULT': row.get('default') or row.get('DEFAULT')
                                    })
                            except Exception as e:
                                logger.warning(f"Could not describe table {table}: {e}")
                        
                        # Check constraints are rarely used in Snowflake, skip for now
                        check_constraints = {}
                        
                        # Read table data
                        query = f"SELECT * FROM {schema}.{table}"
                        df = pd.read_sql(query, source_conn)
                        table_rows = len(df)
                        total_rows += table_rows
                        extracted_tables.append(table)
                        
                        logger.info(f"Extracted {table_rows} rows from {table}")
                        
                        # Build CREATE TABLE statement with all constraints (matching SQL Server pattern)
                        col_defs = []
                        table_constraints = []
                        constraints_summary = []
                        
                        if columns_info:
                            # Build column definitions (WITHOUT PRIMARY KEY at column level)
                            for col in columns_info:
                                col_name = col['COLUMN_NAME']
                                data_type = col['DATA_TYPE']
                                is_nullable = col['IS_NULLABLE']
                                default_value = col['COLUMN_DEFAULT']
                                
                                # Map Snowflake data types to SQLite
                                sqlite_type = self._map_snowflake_to_sqlite_type(data_type)
                                col_def = f'"{col_name}" {sqlite_type}'
                                
                                # Add NOT NULL constraint (but NOT for primary key columns)
                                if is_nullable == 'N' and col_name not in primary_keys:
                                    col_def += " NOT NULL"
                                
                                # Add DEFAULT constraint
                                if default_value and str(default_value).upper() != 'NULL':
                                    col_def += f" DEFAULT {default_value}"
                                
                                col_defs.append(col_def)
                            
                            # Add PRIMARY KEY constraint as TABLE constraint (not column constraint)
                            if primary_keys:
                                pk_constraint = f"PRIMARY KEY ({', '.join([f'\"{pk}\"' for pk in primary_keys])})"
                                table_constraints.append(pk_constraint)
                                constraints_summary.append(f"PK({len(primary_keys)} cols)")
                                logger.info(f"Adding PRIMARY KEY constraint for {table}: {primary_keys}")
                            
                            # Add UNIQUE constraints as TABLE constraints
                            if unique_constraints:
                                for constraint_name, columns in unique_constraints.items():
                                    unique_cols = ', '.join([f'"{col}"' for col in columns])
                                    unique_constraint = f"UNIQUE({unique_cols})"
                                    table_constraints.append(unique_constraint)
                                    logger.info(f"Adding UNIQUE constraint for {table}: {columns}")
                                constraints_summary.append(f"UNIQUE({len(unique_constraints)} constraints)")
                            
                            # Add CHECK constraints as TABLE constraints
                            if check_constraints:
                                for constraint_name, check_clause in check_constraints.items():
                                    check_constraint = f"CHECK({check_clause})"
                                    table_constraints.append(check_constraint)
                                    logger.info(f"Adding CHECK constraint for {table}: {check_clause}")
                                constraints_summary.append(f"CHECK({len(check_constraints)} constraints)")
                            
                            # Add FOREIGN KEY constraints as TABLE constraints
                            if foreign_keys:
                                for fk in foreign_keys:
                                    fk_def = (
                                        f"FOREIGN KEY(\"{fk['COLUMN_NAME']}\") "
                                        f"REFERENCES \"{fk['REFERENCED_TABLE']}\"(\"{fk['REFERENCED_COLUMN']}\")"
                                    )
                                    table_constraints.append(fk_def)
                                    logger.info(f"Adding FOREIGN KEY constraint for {table}: {fk['COLUMN_NAME']} -> {fk['REFERENCED_TABLE']}.{fk['REFERENCED_COLUMN']}")
                                constraints_summary.append(f"FK({len(foreign_keys)} constraints)")
                            
                            # Combine column definitions and table constraints
                            all_definitions = col_defs + table_constraints
                            
                            # Drop table if it exists to ensure clean schema (like Azure SQL does)
                            output_cursor.execute(f"DROP TABLE IF EXISTS \"{table}\"")
                            
                            # Create table with all constraints (using proper format)
                            create_table_sql = f"CREATE TABLE \"{table}\" ({', '.join(all_definitions)})"
                            
                            insertion_successful = False
                            constraint_warnings = []
                            
                            try:
                                logger.info(f"Creating table {table} with constraints: {', '.join(constraints_summary) if constraints_summary else 'none'}")
                                output_cursor.execute(create_table_sql)
                                
                                # Insert data using pandas to existing table
                                if len(df) > 0:
                                    try:
                                        df.to_sql(table, output_conn, if_exists="append", index=False)
                                        logger.info(f"✅ Successfully inserted {table_rows} rows into {table} with all constraints")
                                        insertion_successful = True
                                    except Exception as insert_error:
                                        error_msg = str(insert_error)
                                        
                                        # Handle UNIQUE constraint violation
                                        if "UNIQUE constraint failed" in error_msg:
                                            logger.warning(f"⚠️ UNIQUE constraint violation for {table}: {insert_error}")
                                            constraint_warnings.append("UNIQUE constraints removed due to duplicate data")
                                            
                                            # Drop and recreate without UNIQUE constraints (keep PK and FK)
                                            output_cursor.execute(f"DROP TABLE IF EXISTS \"{table}\"")
                                            
                                            col_defs_no_unique = []
                                            table_constraints_no_unique = []
                                            
                                            for col in columns_info:
                                                col_name = col['COLUMN_NAME']
                                                data_type = col['DATA_TYPE']
                                                is_nullable = col['IS_NULLABLE']
                                                default_value = col['COLUMN_DEFAULT']
                                                
                                                sqlite_type = self._map_snowflake_to_sqlite_type(data_type)
                                                col_def = f'"{col_name}" {sqlite_type}'
                                                
                                                if is_nullable == 'N' and col_name not in primary_keys:
                                                    col_def += " NOT NULL"
                                                
                                                if default_value and str(default_value).upper() != 'NULL':
                                                    col_def += f" DEFAULT {default_value}"
                                                
                                                col_defs_no_unique.append(col_def)
                                            
                                            # Add PRIMARY KEY as table constraint
                                            if primary_keys:
                                                pk_constraint = f"PRIMARY KEY ({', '.join([f'\"{pk}\"' for pk in primary_keys])})"
                                                table_constraints_no_unique.append(pk_constraint)
                                            
                                            # Add CHECK and FK constraints (skip UNIQUE)
                                            if check_constraints:
                                                for constraint_name, check_clause in check_constraints.items():
                                                    table_constraints_no_unique.append(f"CHECK({check_clause})")
                                            
                                            if foreign_keys:
                                                for fk in foreign_keys:
                                                    fk_def = (
                                                        f"FOREIGN KEY(\"{fk['COLUMN_NAME']}\") "
                                                        f"REFERENCES \"{fk['REFERENCED_TABLE']}\"(\"{fk['REFERENCED_COLUMN']}\")"
                                                    )
                                                    table_constraints_no_unique.append(fk_def)
                                            
                                            all_defs_no_unique = col_defs_no_unique + table_constraints_no_unique
                                            create_table_sql_no_unique = f"CREATE TABLE \"{table}\" ({', '.join(all_defs_no_unique)})"
                                            output_cursor.execute(create_table_sql_no_unique)
                                            
                                            try:
                                                df.to_sql(table, output_conn, if_exists="append", index=False)
                                                logger.info(f"✅ Successfully inserted {table_rows} rows (without UNIQUE constraints)")
                                                insertion_successful = True
                                            except Exception as second_error:
                                                # Handle PRIMARY KEY constraint violation
                                                if "PRIMARY KEY" in str(second_error) or "UNIQUE" in str(second_error):
                                                    logger.warning(f"⚠️ PRIMARY KEY constraint also violated: {second_error}")
                                                    constraint_warnings.append("PRIMARY KEY constraints also removed due to duplicate/NULL data")
                                                    
                                                    # Drop and recreate with minimal constraints
                                                    output_cursor.execute(f"DROP TABLE IF EXISTS \"{table}\"")
                                                    
                                                    col_defs_minimal = []
                                                    for col in columns_info:
                                                        col_name = col['COLUMN_NAME']
                                                        data_type = col['DATA_TYPE']
                                                        sqlite_type = self._map_snowflake_to_sqlite_type(data_type)
                                                        col_def = f'"{col_name}" {sqlite_type}'
                                                        col_defs_minimal.append(col_def)
                                                    
                                                    create_table_sql_minimal = f"CREATE TABLE \"{table}\" ({', '.join(col_defs_minimal)})"
                                                    output_cursor.execute(create_table_sql_minimal)
                                                    df.to_sql(table, output_conn, if_exists="append", index=False)
                                                    logger.info(f"✅ Successfully inserted {table_rows} rows (minimal constraints only)")
                                                    insertion_successful = True
                                                else:
                                                    raise
                                        
                                        # Handle PRIMARY KEY constraint violation directly
                                        elif "PRIMARY KEY" in error_msg or ("NOT NULL" in error_msg and any(pk in error_msg for pk in primary_keys)):
                                            logger.warning(f"⚠️ PRIMARY KEY constraint violation for {table}: {insert_error}")
                                            constraint_warnings.append("PRIMARY KEY constraints removed due to duplicate/NULL data")
                                            
                                            # Drop and recreate with minimal constraints
                                            output_cursor.execute(f"DROP TABLE IF EXISTS \"{table}\"")
                                            
                                            col_defs_minimal = []
                                            for col in columns_info:
                                                col_name = col['COLUMN_NAME']
                                                data_type = col['DATA_TYPE']
                                                sqlite_type = self._map_snowflake_to_sqlite_type(data_type)
                                                col_def = f'"{col_name}" {sqlite_type}'
                                                col_defs_minimal.append(col_def)
                                            
                                            create_table_sql_minimal = f"CREATE TABLE \"{table}\" ({', '.join(col_defs_minimal)})"
                                            output_cursor.execute(create_table_sql_minimal)
                                            df.to_sql(table, output_conn, if_exists="append", index=False)
                                            logger.info(f"✅ Successfully inserted {table_rows} rows (minimal constraints only)")
                                            insertion_successful = True
                                        else:
                                            # Unknown error, re-raise
                                            raise
                            
                            except Exception as e:
                                logger.error(f"❌ Failed to create/insert table {table}: {e}")
                                logger.warning(f"SQL attempted: {create_table_sql}")
                                # Final fallback to pandas default
                                if not insertion_successful:
                                    df.to_sql(table, output_conn, if_exists="replace", index=False)
                                    logger.info(f"✅ Inserted {table_rows} rows using pandas default (no constraints)")
                                    constraint_warnings.append("All constraints removed - using pandas default schema")
                            
                            # Log constraint warnings if any
                            if constraint_warnings:
                                logger.warning(f"⚠️ Constraint issues for {table}: {'; '.join(constraint_warnings)}")
                        else:
                            # No column info, use pandas default
                            logger.warning(f"No column info found for table {table}, using pandas default")
                            df.to_sql(table, output_conn, if_exists="replace", index=False)
                        
                        logger.info(f"Inserted {table_rows} rows into {table}")
                    
                    output_conn.commit()
                    output_conn.close()
                    
                elif output_format == "csv":
                    # Multi-table CSV output (one file per table)
                    csv_files = []
                    for table in tables:
                        query = f"SELECT * FROM {schema}.{table}"
                        df = pd.read_sql(query, source_conn)
                        table_rows = len(df)
                        total_rows += table_rows
                        extracted_tables.append(table)
                        
                        csv_file = f"{base_name}_{table}.csv"
                        csv_path = os.path.join(self.upload_dir, csv_file)
                        df.to_csv(csv_path, index=False)
                        csv_files.append(csv_file)
                        
                        logger.info(f"Extracted {table_rows} rows from {table} to {csv_file}")
                    
                    output_file = csv_files[0] if len(csv_files) == 1 else f"{base_name}_multiple.csv"
                    output_path = os.path.join(self.upload_dir, output_file)
                    
                elif output_format == "excel":
                    # Multi-table Excel output (one sheet per table)
                    output_file = f"{base_name}.xlsx"
                    output_path = os.path.join(self.upload_dir, output_file)
                    
                    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
                        for table in tables:
                            query = f"SELECT * FROM {schema}.{table}"
                            df = pd.read_sql(query, source_conn)
                            table_rows = len(df)
                            total_rows += table_rows
                            extracted_tables.append(table)
                            
                            # Excel sheet names are limited to 31 characters
                            sheet_name = table[:31] if len(table) > 31 else table
                            df.to_excel(writer, sheet_name=sheet_name, index=False)
                            
                            logger.info(f"Extracted {table_rows} rows from {table}")
            
            source_cursor.close()
            source_conn.close()
            
            # Save schema metadata if output is SQLite and schema data exists
            if output_format == "sqlite" and pre_extracted_schema and len(pre_extracted_schema) > 0:
                try:
                    from datetime import datetime
                    import json
                    
                    # Find project root
                    backend_dir = Path(__file__).resolve().parent.parent
                    project_root = backend_dir.parent
                    schemas_dir = project_root / "data" / "schemas"
                    schemas_dir.mkdir(parents=True, exist_ok=True)
                    
                    # Build schema structure from pre-extracted schema
                    schema_json = {
                        "metadata": {
                            "total_tables": len(pre_extracted_schema),
                            "total_columns": sum(len(t.get("columns", [])) for t in pre_extracted_schema.values()),
                            "total_foreign_keys": sum(len(t.get("foreign_keys", [])) for t in pre_extracted_schema.values()),
                            "total_rows": total_rows
                        },
                        "tables": pre_extracted_schema,
                        "relationships": {},
                        "topological_order": list(pre_extracted_schema.keys())
                    }
                    
                    # Save schema file with proper naming convention
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    dataset_base_name = output_file.replace('.db', '').replace('.sqlite', '')
                    schema_filename = f"db_schema_{dataset_base_name}_{timestamp}.json"
                    schema_file_path = schemas_dir / schema_filename
                    
                    with open(schema_file_path, 'w', encoding='utf-8') as f:
                        json.dump(schema_json, f, indent=2, ensure_ascii=False)
                    
                    logger.info(f"✅ Schema metadata saved to: {schema_file_path}")
                except Exception as e:
                    logger.warning(f"Could not save schema metadata: {e}")
            
            file_info = {
                "dataset_name": output_file,
                "filename": output_file,
                "filepath": output_path,
                "file_type": output_format,
                "source": "snowflake_connection",
                "tables": extracted_tables,
                "row_count": total_rows
            }
            
            logger.info(f"Successfully extracted {total_rows} rows from Snowflake to {output_path}")
            return True, f"Successfully extracted {total_rows} rows from Snowflake", file_info
            
        except ImportError:
            return False, "snowflake-connector-python package is required for Snowflake connections", None
        except Exception as e:
            logger.error(f"Snowflake extraction failed: {str(e)}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            return False, f"Extraction failed: {str(e)}", None
        finally:
            # Clean up connections safely
            try:
                if 'source_conn' in locals() and source_conn:
                    source_conn.close()
                    logger.info("Snowflake connection closed")
            except Exception as e:
                logger.warning(f"Error closing Snowflake connection: {e}")
    
    def _map_snowflake_to_sqlite_type(self, snowflake_type: str) -> str:
        """
        Map Snowflake data types to SQLite data types.
        
        Args:
            snowflake_type: Snowflake data type string
            
        Returns:
            Corresponding SQLite data type
        """
        snowflake_type_upper = snowflake_type.upper()
        
        # Integer types
        if any(t in snowflake_type_upper for t in ['INT', 'INTEGER', 'BIGINT', 'SMALLINT', 'TINYINT', 'BYTEINT']):
            return "INTEGER"
        
        # Numeric/Decimal types
        if any(t in snowflake_type_upper for t in ['NUMBER', 'DECIMAL', 'NUMERIC']):
            return "REAL"
        
        # Float types
        if any(t in snowflake_type_upper for t in ['FLOAT', 'DOUBLE', 'REAL']):
            return "REAL"
        
        # Boolean
        if 'BOOLEAN' in snowflake_type_upper:
            return "INTEGER"
        
        # Date/Time types
        if any(t in snowflake_type_upper for t in ['DATE', 'DATETIME', 'TIME', 'TIMESTAMP']):
            return "TEXT"
        
        # String types (VARCHAR, CHAR, TEXT, STRING)
        if any(t in snowflake_type_upper for t in ['VARCHAR', 'CHAR', 'STRING', 'TEXT']):
            return "TEXT"
        
        # Binary types
        if any(t in snowflake_type_upper for t in ['BINARY', 'VARBINARY']):
            return "BLOB"
        
        # Variant, Object, Array (Snowflake semi-structured types)
        if any(t in snowflake_type_upper for t in ['VARIANT', 'OBJECT', 'ARRAY']):
            return "TEXT"
        
        # Default to TEXT for unknown types
        logger.warning(f"Unknown Snowflake type: {snowflake_type}, defaulting to TEXT")
        return "TEXT"
