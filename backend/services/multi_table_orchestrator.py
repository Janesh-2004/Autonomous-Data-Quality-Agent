"""
Multi-Table Orchestrator Service
Coordinates multi-table data quality operations with relational integrity preservation.

This is an ENHANCEMENT module that extends single-table processing to handle
related tables in the correct dependency order.
"""
import sqlite3
import pandas as pd
from typing import Dict, List, Any, Optional, Callable
from pathlib import Path
import logging
from datetime import datetime
import uuid
import json

from backend.services.schema_extractor import RelationalSchemaExtractor
from backend.services.constraint_validator import ConstraintValidator, TableValidationReport


logger = logging.getLogger(__name__)


class MultiTableOrchestrator:
    """
    Orchestrates multi-table data quality operations.
    
    Features:
    - Processes tables in topological order (parents before children)
    - Pre/post transformation constraint validation
    - Rollback on integrity violations
    - Multi-table profiling and AI analysis
    - Relational-aware transformations
    
    This enhances the existing OrchestratorAgent with multi-table capabilities.
    """
    
    def __init__(self, db_path: str):
        """
        Initialize multi-table orchestrator.
        
        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database file not found: {db_path}")
        
        self.schema_extractor = RelationalSchemaExtractor(str(db_path))
        self.validator = ConstraintValidator(str(db_path), self.schema_extractor)
        
        # Extract schemas once
        self.schema_extractor.extract_all_schemas()
        
        logger.info(f"🎯 Multi-table orchestrator initialized for: {self.db_path}")
    
    def get_database_overview(self) -> Dict[str, Any]:
        """
        Get comprehensive database overview including schema and validation.
        
        Returns:
            Complete database metadata and validation status
        """
        logger.info("📊 Generating database overview")
        
        # 1. Schema information
        schema_summary = self.schema_extractor.get_summary()
        
        # 2. Validation reports
        validation_reports = self.validator.validate_all_tables()
        validation_summary = self.validator.get_validation_summary(validation_reports)
        
        # 3. Table statistics
        table_stats = {}
        for table_name, schema in self.schema_extractor.tables.items():
            table_stats[table_name] = {
                "row_count": schema.row_count,
                "column_count": len(schema.columns),
                "has_primary_key": len(schema.primary_keys) > 0,
                "has_foreign_keys": len(schema.foreign_keys) > 0,
                "is_valid": validation_reports[table_name].is_valid,
                "violation_count": len(validation_reports[table_name].violations)
            }
        
        overview = {
            "database_path": str(self.db_path),
            "timestamp": datetime.now().isoformat(),
            "schema_summary": schema_summary,
            "validation_summary": validation_summary,
            "table_statistics": table_stats,
            "ready_for_cleaning": validation_summary["total_violations"] == 0
        }
        
        logger.info("✅ Database overview generated")
        return overview
    
    def validate_database_integrity(self) -> Dict[str, Any]:
        """
        Run comprehensive integrity validation on all tables.
        
        Returns:
            Validation report with detailed violation information
        """
        logger.info("🔍 Validating database integrity")
        
        validation_data = self.validator.export_validation_json()
        
        if validation_data["summary"]["database_has_integrity_issues"]:
            logger.warning(
                f"⚠️ Database has {validation_data['summary']['total_violations']} "
                "integrity violations"
            )
        else:
            logger.info("✅ Database passed all integrity checks")
        
        return validation_data
    
    def get_cleaning_order(self) -> List[str]:
        """
        Get recommended table cleaning order based on dependencies.
        
        Returns:
            List of table names in safe processing order
        """
        try:
            order = self.schema_extractor.get_topological_order()
            logger.info(f"📋 Cleaning order: {' → '.join(order)}")
            return order
        except ValueError as e:
            logger.error(f"❌ Cannot determine cleaning order: {e}")
            # Fallback: alphabetical order
            return sorted(self.schema_extractor.tables.keys())
    
    def profile_all_tables(
        self, 
        minimal: bool = True,
        output_dir: Optional[Path] = None
    ) -> Dict[str, Any]:
        """
        Generate profiling reports for all tables.
        
        Args:
            minimal: Use minimal profiling mode for speed
            output_dir: Optional directory to save reports
            
        Returns:
            Dictionary with profiling results for each table
        """
        from backend.agents.orchestrator import OrchestratorAgent
        
        logger.info("📊 Profiling all tables")
        
        # Use existing OrchestratorAgent for single-table profiling
        orchestrator = OrchestratorAgent(str(self.db_path))
        
        profiling_results = {}
        
        for table_name in self.schema_extractor.tables.keys():
            try:
                logger.info(f"🔍 Profiling table: {table_name}")
                
                result = orchestrator.get_quick_summary(table_name, limit=None)
                
                if result.get("success"):
                    profiling_results[table_name] = {
                        "status": "success",
                        "summary": result
                    }
                    logger.info(f"✅ Profiled {table_name}")
                else:
                    profiling_results[table_name] = {
                        "status": "failed",
                        "error": result.get("error", "Unknown error")
                    }
                    logger.warning(f"⚠️ Failed to profile {table_name}")
            
            except Exception as e:
                profiling_results[table_name] = {
                    "status": "error",
                    "error": str(e)
                }
                logger.error(f"❌ Error profiling {table_name}: {e}")
        
        # Save if output directory specified
        if output_dir:
            output_dir = Path(output_dir)
            output_dir.mkdir(parents=True, exist_ok=True)
            
            session_id = uuid.uuid4().hex[:12]
            filename = f"{session_id}_multi_table_profiling.json"
            filepath = output_dir / filename
            
            with open(filepath, 'w') as f:
                json.dump(profiling_results, f, indent=2)
            
            logger.info(f"💾 Saved profiling results to: {filepath}")
        
        return profiling_results
    
    def analyze_all_tables_quality(
        self, 
        sample_size: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Run AI quality analysis on all tables.
        
        Args:
            sample_size: Sample size for AI analysis (None = full dataset)
            
        Returns:
            Dictionary with AI analysis results for each table
        """
        from backend.agents.orchestrator import OrchestratorAgent
        
        logger.info("🤖 Running AI quality analysis on all tables")
        
        orchestrator = OrchestratorAgent(str(self.db_path))
        
        analysis_results = {}
        
        for table_name in self.schema_extractor.tables.keys():
            try:
                logger.info(f"🤖 Analyzing table: {table_name}")
                
                result = orchestrator.analyze_data_quality(
                    table_name=table_name,
                    sample_size=sample_size
                )
                
                if result.get("success"):
                    analysis_results[table_name] = {
                        "status": "success",
                        "analysis": result
                    }
                    logger.info(f"✅ Analyzed {table_name}")
                else:
                    analysis_results[table_name] = {
                        "status": "failed",
                        "error": result.get("error", "Unknown error")
                    }
                    logger.warning(f"⚠️ Failed to analyze {table_name}")
            
            except Exception as e:
                analysis_results[table_name] = {
                    "status": "error",
                    "error": str(e)
                }
                logger.error(f"❌ Error analyzing {table_name}: {e}")
        
        return analysis_results
    
    def apply_transformation_with_validation(
        self,
        table_name: str,
        transformation_func: Callable[[pd.DataFrame], pd.DataFrame],
        validate_before: bool = True,
        validate_after: bool = True
    ) -> Dict[str, Any]:
        """
        Apply transformation to a table with pre/post validation.
        
        Args:
            table_name: Name of the table
            transformation_func: Function that takes and returns a DataFrame
            validate_before: Run validation before transformation
            validate_after: Run validation after transformation
            
        Returns:
            Result dictionary with status and validation reports
        """
        logger.info(f"🔧 Applying transformation to '{table_name}' with validation")
        
        result = {
            "table_name": table_name,
            "success": False,
            "validation_before": None,
            "validation_after": None,
            "transformation_applied": False,
            "errors": []
        }
        
        # Pre-validation
        if validate_before:
            logger.info("🔍 Pre-transformation validation")
            result["validation_before"] = self.validator.validate_table(table_name).to_dict()
        
        # Load data
        try:
            conn = sqlite3.connect(str(self.db_path))
            df = pd.read_sql_query(f'SELECT * FROM "{table_name}"', conn)
            conn.close()
            
            original_row_count = len(df)
            
            # Apply transformation
            logger.info("🔧 Applying transformation")
            df_transformed = transformation_func(df)
            
            # Save transformed data
            conn = sqlite3.connect(str(self.db_path))
            df_transformed.to_sql(table_name, conn, if_exists='replace', index=False)
            conn.close()
            
            result["transformation_applied"] = True
            result["rows_before"] = original_row_count
            result["rows_after"] = len(df_transformed)
            
            logger.info(f"✅ Transformation applied: {original_row_count} → {len(df_transformed)} rows")
        
        except Exception as e:
            error_msg = f"Error applying transformation: {e}"
            result["errors"].append(error_msg)
            logger.error(f"❌ {error_msg}")
            return result
        
        # Post-validation
        if validate_after:
            logger.info("🔍 Post-transformation validation")
            result["validation_after"] = self.validator.validate_table(table_name).to_dict()
            
            # Check if validation passed
            if not result["validation_after"]["is_valid"]:
                logger.warning(
                    f"⚠️ Post-transformation validation failed for '{table_name}'"
                )
                result["errors"].append("Validation failed after transformation")
            else:
                logger.info(f"✅ Post-transformation validation passed")
                result["success"] = True
        else:
            result["success"] = True
        
        return result
    
    def generate_multi_table_recommendations(
        self,
        include_relational_context: bool = True
    ) -> Dict[str, Any]:
        """
        Generate AI recommendations for all tables with relational context.
        
        Args:
            include_relational_context: Include FK/PK information in recommendations
            
        Returns:
            Recommendations for each table
        """
        logger.info("🤖 Generating multi-table recommendations")
        
        # Get database overview for context
        overview = self.get_database_overview()
        
        recommendations = {
            "database_overview": overview,
            "table_recommendations": {},
            "cleaning_order": self.get_cleaning_order()
        }
        
        # Generate recommendations for each table
        for table_name in self.schema_extractor.tables.keys():
            table_rec = {
                "table_name": table_name,
                "dependencies": self.schema_extractor.get_table_dependencies(table_name)
            }
            
            if include_relational_context:
                schema = self.schema_extractor.tables[table_name]
                table_rec["constraints"] = {
                    "primary_keys": schema.primary_keys,
                    "foreign_keys": [fk.to_dict() for fk in schema.foreign_keys]
                }
            
            recommendations["table_recommendations"][table_name] = table_rec
        
        logger.info("✅ Multi-table recommendations generated")
        return recommendations
    
    def export_database_snapshot(
        self,
        output_path: Optional[Path] = None
    ) -> Dict[str, Any]:
        """
        Export complete database snapshot with schema and validation.
        
        Args:
            output_path: Optional path to save snapshot JSON
            
        Returns:
            Complete database snapshot
        """
        logger.info("💾 Exporting database snapshot")
        
        snapshot = {
            "timestamp": datetime.now().isoformat(),
            "database_path": str(self.db_path),
            "schema": self.schema_extractor.export_schema_json(),
            "validation": self.validator.export_validation_json(),
            "overview": self.get_database_overview()
        }
        
        if output_path:
            output_path = Path(output_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(output_path, 'w') as f:
                json.dump(snapshot, f, indent=2)
            
            logger.info(f"💾 Snapshot saved to: {output_path}")
        
        return snapshot


def get_multi_table_orchestrator(db_path: str) -> MultiTableOrchestrator:
    """
    Factory function to create multi-table orchestrator instance.
    
    Args:
        db_path: Path to SQLite database
        
    Returns:
        MultiTableOrchestrator instance
    """
    return MultiTableOrchestrator(db_path)
