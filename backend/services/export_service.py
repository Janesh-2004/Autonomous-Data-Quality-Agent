"""
Enhanced Export Service
Exports cleaned datasets in multiple formats with relational integrity preservation.

This is an ENHANCEMENT module that extends export capabilities beyond CSV.
"""
import sqlite3
import pandas as pd
from typing import Dict, List, Any, Optional
from pathlib import Path
import logging
from datetime import datetime
import uuid
import zipfile
import shutil

from backend.services.schema_extractor import RelationalSchemaExtractor


logger = logging.getLogger(__name__)


class ExportService:
    """
    Enhanced export service for multi-format output.
    
    Supported formats:
    - CSV (single or multi-file)
    - Excel (multi-sheet)
    - SQLite database (with relationships intact)
    - ZIP bundle (for multi-table exports)
    
    This enhances existing CSV export with additional format support.
    """
    
    def __init__(self, db_path: str, schema_extractor: Optional[RelationalSchemaExtractor] = None):
        """
        Initialize export service.
        
        Args:
            db_path: Path to source SQLite database
            schema_extractor: Optional schema extractor instance
        """
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database file not found: {db_path}")
        
        self.schema_extractor = schema_extractor or RelationalSchemaExtractor(str(db_path))
        
        # Ensure schemas are extracted
        if not self.schema_extractor.tables:
            self.schema_extractor.extract_all_schemas()
        
        logger.info(f"📦 Export service initialized for: {self.db_path}")
    
    def export_single_table_csv(
        self,
        table_name: str,
        output_path: Path
    ) -> Dict[str, Any]:
        """
        Export single table to CSV.
        
        Args:
            table_name: Name of the table
            output_path: Output file path
            
        Returns:
            Export result metadata
        """
        logger.info(f"📄 Exporting '{table_name}' to CSV: {output_path}")
        
        try:
            conn = sqlite3.connect(str(self.db_path))
            df = pd.read_sql_query(f'SELECT * FROM "{table_name}"', conn)
            conn.close()
            
            # Ensure output directory exists
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Export to CSV
            df.to_csv(output_path, index=False)
            
            result = {
                "success": True,
                "table_name": table_name,
                "format": "csv",
                "output_path": str(output_path),
                "rows_exported": len(df),
                "columns_exported": len(df.columns),
                "file_size_bytes": output_path.stat().st_size
            }
            
            logger.info(f"✅ Exported {len(df)} rows to {output_path}")
            return result
        
        except Exception as e:
            logger.error(f"❌ Error exporting '{table_name}': {e}")
            return {
                "success": False,
                "table_name": table_name,
                "error": str(e)
            }
    
    def export_all_tables_csv(
        self,
        output_dir: Path,
        prefix: str = ""
    ) -> Dict[str, Any]:
        """
        Export all tables to separate CSV files.
        
        Args:
            output_dir: Output directory
            prefix: Optional filename prefix
            
        Returns:
            Export results for all tables
        """
        logger.info(f"📄 Exporting all tables to CSV in: {output_dir}")
        
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        results = {}
        session_id = uuid.uuid4().hex[:12]
        
        for table_name in self.schema_extractor.tables.keys():
            filename = f"{session_id}_{prefix}{table_name}.csv" if prefix else f"{session_id}_{table_name}.csv"
            output_path = output_dir / filename
            
            result = self.export_single_table_csv(table_name, output_path)
            results[table_name] = result
        
        summary = {
            "success": all(r.get("success", False) for r in results.values()),
            "total_tables": len(results),
            "successful_exports": sum(1 for r in results.values() if r.get("success", False)),
            "output_directory": str(output_dir),
            "table_results": results
        }
        
        logger.info(
            f"✅ Exported {summary['successful_exports']}/{summary['total_tables']} tables"
        )
        
        return summary
    
    def export_to_excel_multisheet(
        self,
        output_path: Path,
        sheet_order: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Export all tables to a single Excel file with multiple sheets.
        
        Args:
            output_path: Output Excel file path
            sheet_order: Optional list of table names defining sheet order
            
        Returns:
            Export result metadata
        """
        logger.info(f"📊 Exporting to Excel multi-sheet: {output_path}")
        
        try:
            # Ensure output directory exists
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            conn = sqlite3.connect(str(self.db_path))
            
            # Determine sheet order
            if sheet_order:
                tables = [t for t in sheet_order if t in self.schema_extractor.tables]
            else:
                # Use topological order if available
                try:
                    tables = self.schema_extractor.get_topological_order()
                except:
                    tables = sorted(self.schema_extractor.tables.keys())
            
            # Create Excel writer
            with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
                total_rows = 0
                
                for table_name in tables:
                    logger.info(f"  📝 Adding sheet: {table_name}")
                    df = pd.read_sql_query(f'SELECT * FROM "{table_name}"', conn)
                    
                    # Excel sheet names max 31 characters
                    sheet_name = table_name[:31]
                    
                    df.to_excel(writer, sheet_name=sheet_name, index=False)
                    total_rows += len(df)
            
            conn.close()
            
            result = {
                "success": True,
                "format": "excel_multisheet",
                "output_path": str(output_path),
                "total_sheets": len(tables),
                "sheet_names": tables,
                "total_rows": total_rows,
                "file_size_bytes": output_path.stat().st_size
            }
            
            logger.info(f"✅ Exported {len(tables)} sheets to {output_path}")
            return result
        
        except Exception as e:
            logger.error(f"❌ Error exporting to Excel: {e}")
            return {
                "success": False,
                "error": str(e)
            }
    
    def export_to_sqlite_database(
        self,
        output_path: Path,
        preserve_constraints: bool = True
    ) -> Dict[str, Any]:
        """
        Export cleaned data to a new SQLite database with relationships intact.
        
        Args:
            output_path: Output database file path
            preserve_constraints: Whether to preserve FK constraints
            
        Returns:
            Export result metadata
        """
        logger.info(f"🗄️ Exporting to SQLite database: {output_path}")
        
        try:
            # Ensure output directory exists
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Remove existing file if present
            if output_path.exists():
                output_path.unlink()
            
            # Copy source database
            shutil.copy2(str(self.db_path), str(output_path))
            
            # If preserving constraints, enable foreign keys
            if preserve_constraints:
                conn = sqlite3.connect(str(output_path))
                conn.execute("PRAGMA foreign_keys = ON")
                conn.commit()
                conn.close()
            
            # Get statistics
            conn = sqlite3.connect(str(output_path))
            cursor = conn.cursor()
            
            total_tables = len(self.schema_extractor.tables)
            total_rows = 0
            
            for table_name in self.schema_extractor.tables.keys():
                cursor.execute(f'SELECT COUNT(*) FROM "{table_name}"')
                count = cursor.fetchone()[0]
                total_rows += count
            
            conn.close()
            
            result = {
                "success": True,
                "format": "sqlite",
                "output_path": str(output_path),
                "total_tables": total_tables,
                "total_rows": total_rows,
                "constraints_preserved": preserve_constraints,
                "file_size_bytes": output_path.stat().st_size
            }
            
            logger.info(f"✅ Exported database with {total_tables} tables")
            return result
        
        except Exception as e:
            logger.error(f"❌ Error exporting database: {e}")
            return {
                "success": False,
                "error": str(e)
            }
    
    def export_to_zip_bundle(
        self,
        output_path: Path,
        include_formats: List[str] = ['csv', 'excel', 'sqlite']
    ) -> Dict[str, Any]:
        """
        Export to ZIP bundle containing multiple formats.
        
        Args:
            output_path: Output ZIP file path
            include_formats: List of formats to include ('csv', 'excel', 'sqlite')
            
        Returns:
            Export result metadata
        """
        logger.info(f"📦 Creating ZIP bundle: {output_path}")
        
        try:
            # Ensure output directory exists
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Create temporary directory for exports with SESSION ID ONLY
            session_id = uuid.uuid4().hex[:12]
            temp_dir = output_path.parent / f"_temp_{session_id}"
            temp_dir.mkdir(parents=True, exist_ok=True)
            
            export_results = {}
            
            # Export CSVs
            if 'csv' in include_formats:
                csv_dir = temp_dir / "csv"
                csv_result = self.export_all_tables_csv(csv_dir)
                export_results['csv'] = csv_result
            
            # Export Excel
            if 'excel' in include_formats:
                excel_path = temp_dir / "all_tables.xlsx"
                excel_result = self.export_to_excel_multisheet(excel_path)
                export_results['excel'] = excel_result
            
            # Export SQLite
            if 'sqlite' in include_formats:
                sqlite_path = temp_dir / "cleaned_database.db"
                sqlite_result = self.export_to_sqlite_database(sqlite_path)
                export_results['sqlite'] = sqlite_result
            
            # Create ZIP file
            with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                for root, dirs, files in temp_dir.walk():
                    for file in files:
                        file_path = root / file
                        arcname = file_path.relative_to(temp_dir)
                        zipf.write(file_path, arcname)
            
            # Clean up temp directory
            shutil.rmtree(temp_dir)
            
            result = {
                "success": True,
                "format": "zip_bundle",
                "output_path": str(output_path),
                "included_formats": include_formats,
                "export_results": export_results,
                "file_size_bytes": output_path.stat().st_size
            }
            
            logger.info(f"✅ Created ZIP bundle: {output_path}")
            return result
        
        except Exception as e:
            logger.error(f"❌ Error creating ZIP bundle: {e}")
            
            # Clean up temp directory on error
            if temp_dir.exists():
                shutil.rmtree(temp_dir)
            
            return {
                "success": False,
                "error": str(e)
            }


def get_export_service(
    db_path: str,
    schema_extractor: Optional[RelationalSchemaExtractor] = None
) -> ExportService:
    """
    Factory function to create export service instance.
    
    Args:
        db_path: Path to SQLite database
        schema_extractor: Optional schema extractor instance
        
    Returns:
        ExportService instance
    """
    return ExportService(db_path, schema_extractor)
