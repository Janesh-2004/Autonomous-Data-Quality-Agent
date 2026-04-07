"""
Simplified tools for data profiling - using ydata-profiling for analytics
"""
import sqlite3
import pandas as pd
from typing import Optional
from pathlib import Path


class DatabaseTools:
    """Tools for interacting with data files (file-based storage)"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
    
    def get_connection(self):
        """Get database connection (legacy)"""
        return sqlite3.connect(self.db_path)
    
    def get_dataframe(self, table_name: str, limit: Optional[int] = None) -> pd.DataFrame:
        """
        Get dataframe from file-based storage.
        Tries transformations first, then working, then uploads.
        """
        try:
            # Get project root (backend/agents/tools.py -> go up 2 levels)
            backend_dir = Path(__file__).resolve().parent.parent
            project_root = backend_dir.parent
            
            # Try transformations first (latest), then working, then uploads
            transformations_dir = project_root / "data" / "transformations"
            working_dir = project_root / "data" / "working"
            uploads_dir = project_root / "data" / "uploads"
            
            # Check if table_name already has an extension
            table_path = Path(table_name)
            has_extension = table_path.suffix.lower() in ['.csv', '.xlsx', '.xls', '.db']
            
            # Find the dataset file
            file_path = None
            
            if has_extension:
                # If full filename provided, search for exact match
                for directory in [transformations_dir, working_dir, uploads_dir]:
                    potential_path = directory / table_name
                    if potential_path.exists():
                        file_path = potential_path
                        break
            else:
                # If base name provided, try with different extensions
                for directory in [transformations_dir, working_dir, uploads_dir]:
                    for ext in ['.csv', '.xlsx', '.xls', '.db']:
                        potential_path = directory / f"{table_name}{ext}"
                        if potential_path.exists():
                            file_path = potential_path
                            break
                    if file_path:
                        break
            
            if not file_path:
                raise Exception(f"Dataset '{table_name}' not found in data/transformations, data/working, or data/uploads")
            
            # Read file based on format
            suffix = file_path.suffix.lower()
            
            if suffix == '.csv':
                if limit:
                    df = pd.read_csv(file_path, nrows=limit)
                else:
                    df = pd.read_csv(file_path)
            elif suffix in ['.xlsx', '.xls']:
                if limit:
                    df = pd.read_excel(file_path, sheet_name=0, nrows=limit)
                else:
                    df = pd.read_excel(file_path, sheet_name=0)
            elif suffix == '.db':
                # SQLite database file
                conn = sqlite3.connect(str(file_path))
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' LIMIT 1")
                result = cursor.fetchone()
                if not result:
                    conn.close()
                    raise Exception(f"No tables found in database file '{table_name}'")
                db_table_name = result[0]
                query = f'SELECT * FROM "{db_table_name}"'
                if limit:
                    query += f" LIMIT {limit}"
                df = pd.read_sql_query(query, conn)
                conn.close()
            else:
                raise Exception(f"Unsupported file format: {suffix}")
            
            return df
        except Exception as e:
            raise Exception(f"Error loading dataset: {str(e)}")
    
    def query_table_schema(self, table_name: str) -> dict:
        """Get table schema information"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Get column info
            cursor.execute(f'PRAGMA table_info("{table_name}")')
            columns = cursor.fetchall()
            
            # Get row count
            cursor.execute(f'SELECT COUNT(*) FROM "{table_name}"')
            row_count = cursor.fetchone()[0]
            
            conn.close()
            
            schema_info = {
                "table_name": table_name,
                "row_count": row_count,
                "columns": [
                    {
                        "name": col[1],
                        "type": col[2],
                        "nullable": not col[3],
                        "primary_key": col[5]
                    }
                    for col in columns
                ]
            }
            
            return schema_info
        except Exception as e:
            return {"error": str(e)}
    
    def get_table_names(self) -> list:
        """Get all table names in database"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = [row[0] for row in cursor.fetchall()]
            conn.close()
            return tables
        except Exception as e:
            return []
    
    def execute_query(self, query: str) -> dict:
        """Execute a custom SQL query"""
        try:
            conn = self.get_connection()
            result = pd.read_sql_query(query, conn)
            conn.close()
            
            return {
                "success": True,
                "result": result.to_dict(orient='records'),
                "row_count": len(result)
            }
        except Exception as e:
            return {"success": False, "error": str(e)}
