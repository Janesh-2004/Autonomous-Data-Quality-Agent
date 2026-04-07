"""
Constraint Validation Service
Validates relational integrity constraints (PKs, FKs) in SQLite databases.

This is an ENHANCEMENT module that works alongside existing data quality checks.
"""
import sqlite3
import pandas as pd
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass, asdict
import logging

from backend.services.schema_extractor import (
    RelationalSchemaExtractor, 
    TableSchema,
    ForeignKeyConstraint
)


logger = logging.getLogger(__name__)


@dataclass
class ConstraintViolation:
    """Represents a constraint violation"""
    table: str
    constraint_type: str  # 'PK_DUPLICATE', 'FK_ORPHAN', 'NULL_IN_NOT_NULL'
    column: str
    violation_count: int
    sample_values: List[Any]
    severity: str  # 'critical', 'high', 'medium', 'low'
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TableValidationReport:
    """Validation report for a single table"""
    table_name: str
    total_rows: int
    violations: List[ConstraintViolation]
    is_valid: bool
    validation_timestamp: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "table_name": self.table_name,
            "total_rows": self.total_rows,
            "violations": [v.to_dict() for v in self.violations],
            "is_valid": self.is_valid,
            "validation_timestamp": self.validation_timestamp,
            "violation_count": len(self.violations)
        }


class ConstraintValidator:
    """
    Validates relational integrity constraints in SQLite databases.
    
    Features:
    - Primary key uniqueness validation
    - Foreign key integrity checks (orphaned records)
    - NOT NULL constraint validation
    - Composite key validation
    - Pre/post transformation validation
    
    This enhances existing quality checks with relational constraint verification.
    """
    
    def __init__(self, db_path: str, schema_extractor: Optional[RelationalSchemaExtractor] = None):
        """
        Initialize constraint validator.
        
        Args:
            db_path: Path to SQLite database
            schema_extractor: Optional schema extractor instance (will create if None)
        """
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database file not found: {db_path}")
        
        self.schema_extractor = schema_extractor or RelationalSchemaExtractor(str(db_path))
        
        # Ensure schemas are extracted
        if not self.schema_extractor.tables:
            self.schema_extractor.extract_all_schemas()
        
        logger.info(f"✅ Constraint validator initialized for: {self.db_path}")
    
    def validate_primary_key_uniqueness(self, table_name: str) -> List[ConstraintViolation]:
        """
        Validate primary key uniqueness for a table.
        
        Args:
            table_name: Name of the table
            
        Returns:
            List of violations (empty if valid)
        """
        violations = []
        schema = self.schema_extractor.tables.get(table_name)
        
        if not schema or not schema.primary_keys:
            logger.warning(f"⚠️ Table '{table_name}' has no primary key")
            return violations
        
        conn = sqlite3.connect(str(self.db_path))
        
        # Build PK columns string
        pk_columns = ', '.join(f'"{col}"' for col in schema.primary_keys)
        
        # Find duplicates
        query = f"""
            SELECT {pk_columns}, COUNT(*) as cnt
            FROM "{table_name}"
            GROUP BY {pk_columns}
            HAVING cnt > 1
        """
        
        try:
            df_duplicates = pd.read_sql_query(query, conn)
            
            if not df_duplicates.empty:
                duplicate_count = len(df_duplicates)
                sample_values = df_duplicates.head(5).to_dict('records')
                
                violation = ConstraintViolation(
                    table=table_name,
                    constraint_type='PK_DUPLICATE',
                    column=', '.join(schema.primary_keys),
                    violation_count=duplicate_count,
                    sample_values=sample_values,
                    severity='critical'
                )
                violations.append(violation)
                
                logger.warning(
                    f"❌ PK duplicates in '{table_name}': {duplicate_count} duplicate keys"
                )
            else:
                logger.info(f"✅ No PK duplicates in '{table_name}'")
        
        except Exception as e:
            logger.error(f"❌ Error validating PK for '{table_name}': {e}")
        
        finally:
            conn.close()
        
        return violations
    
    def validate_foreign_key_integrity(self, table_name: str) -> List[ConstraintViolation]:
        """
        Validate foreign key integrity for a table.
        Detects orphaned records (FK values that don't exist in parent table).
        
        Args:
            table_name: Name of the table
            
        Returns:
            List of violations (empty if valid)
        """
        violations = []
        schema = self.schema_extractor.tables.get(table_name)
        
        if not schema or not schema.foreign_keys:
            logger.info(f"ℹ️ Table '{table_name}' has no foreign keys")
            return violations
        
        conn = sqlite3.connect(str(self.db_path))
        
        for fk in schema.foreign_keys:
            # Find orphaned records
            query = f"""
                SELECT "{fk.from_column}", COUNT(*) as cnt
                FROM "{table_name}" AS child
                WHERE "{fk.from_column}" IS NOT NULL
                AND NOT EXISTS (
                    SELECT 1 FROM "{fk.to_table}" AS parent
                    WHERE parent."{fk.to_column}" = child."{fk.from_column}"
                )
                GROUP BY "{fk.from_column}"
            """
            
            try:
                df_orphans = pd.read_sql_query(query, conn)
                
                if not df_orphans.empty:
                    orphan_count = len(df_orphans)
                    total_orphaned_rows = df_orphans['cnt'].sum()
                    sample_values = df_orphans.head(5).to_dict('records')
                    
                    violation = ConstraintViolation(
                        table=table_name,
                        constraint_type='FK_ORPHAN',
                        column=f"{fk.from_column} -> {fk.to_table}.{fk.to_column}",
                        violation_count=int(total_orphaned_rows),
                        sample_values=sample_values,
                        severity='high'
                    )
                    violations.append(violation)
                    
                    logger.warning(
                        f"❌ FK orphans in '{table_name}.{fk.from_column}': "
                        f"{total_orphaned_rows} orphaned records"
                    )
                else:
                    logger.info(
                        f"✅ No FK orphans in '{table_name}.{fk.from_column}'"
                    )
            
            except Exception as e:
                logger.error(
                    f"❌ Error validating FK '{table_name}.{fk.from_column}': {e}"
                )
        
        conn.close()
        return violations
    
    def validate_not_null_constraints(self, table_name: str) -> List[ConstraintViolation]:
        """
        Validate NOT NULL constraints for a table.
        
        Args:
            table_name: Name of the table
            
        Returns:
            List of violations (empty if valid)
        """
        violations = []
        schema = self.schema_extractor.tables.get(table_name)
        
        if not schema:
            return violations
        
        conn = sqlite3.connect(str(self.db_path))
        
        # Check each NOT NULL column
        not_null_columns = [col for col in schema.columns if col.notnull]
        
        for col in not_null_columns:
            query = f"""
                SELECT COUNT(*) as null_count
                FROM "{table_name}"
                WHERE "{col.name}" IS NULL
            """
            
            try:
                result = pd.read_sql_query(query, conn)
                null_count = int(result['null_count'].iloc[0])
                
                if null_count > 0:
                    violation = ConstraintViolation(
                        table=table_name,
                        constraint_type='NULL_IN_NOT_NULL',
                        column=col.name,
                        violation_count=null_count,
                        sample_values=[],
                        severity='high'
                    )
                    violations.append(violation)
                    
                    logger.warning(
                        f"❌ NULL values in NOT NULL column '{table_name}.{col.name}': "
                        f"{null_count} nulls"
                    )
            
            except Exception as e:
                logger.error(
                    f"❌ Error validating NOT NULL for '{table_name}.{col.name}': {e}"
                )
        
        conn.close()
        return violations
    
    def validate_table(self, table_name: str) -> TableValidationReport:
        """
        Run all validation checks for a single table.
        
        Args:
            table_name: Name of the table
            
        Returns:
            TableValidationReport with all violations
        """
        from datetime import datetime
        
        logger.info(f"🔍 Validating table: {table_name}")
        
        all_violations = []
        
        # 1. Primary key validation
        pk_violations = self.validate_primary_key_uniqueness(table_name)
        all_violations.extend(pk_violations)
        
        # 2. Foreign key validation
        fk_violations = self.validate_foreign_key_integrity(table_name)
        all_violations.extend(fk_violations)
        
        # 3. NOT NULL validation
        nn_violations = self.validate_not_null_constraints(table_name)
        all_violations.extend(nn_violations)
        
        schema = self.schema_extractor.tables.get(table_name)
        total_rows = schema.row_count if schema else 0
        
        report = TableValidationReport(
            table_name=table_name,
            total_rows=total_rows,
            violations=all_violations,
            is_valid=len(all_violations) == 0,
            validation_timestamp=datetime.now().isoformat()
        )
        
        if report.is_valid:
            logger.info(f"✅ Table '{table_name}' passed all validation checks")
        else:
            logger.warning(
                f"⚠️ Table '{table_name}' has {len(all_violations)} constraint violations"
            )
        
        return report
    
    def validate_all_tables(self) -> Dict[str, TableValidationReport]:
        """
        Validate all tables in the database.
        
        Returns:
            Dictionary mapping table names to validation reports
        """
        logger.info("🔍 Validating all tables in database")
        
        reports = {}
        for table_name in self.schema_extractor.tables.keys():
            reports[table_name] = self.validate_table(table_name)
        
        # Summary
        total_tables = len(reports)
        valid_tables = sum(1 for r in reports.values() if r.is_valid)
        total_violations = sum(len(r.violations) for r in reports.values())
        
        logger.info(
            f"📊 Validation complete: {valid_tables}/{total_tables} tables valid, "
            f"{total_violations} total violations"
        )
        
        return reports
    
    def get_validation_summary(self, reports: Dict[str, TableValidationReport]) -> Dict[str, Any]:
        """
        Generate summary statistics from validation reports.
        
        Args:
            reports: Dictionary of table validation reports
            
        Returns:
            Summary statistics
        """
        total_tables = len(reports)
        valid_tables = [name for name, r in reports.items() if r.is_valid]
        invalid_tables = [name for name, r in reports.items() if not r.is_valid]
        
        violation_counts = {
            'PK_DUPLICATE': 0,
            'FK_ORPHAN': 0,
            'NULL_IN_NOT_NULL': 0
        }
        
        severity_counts = {
            'critical': 0,
            'high': 0,
            'medium': 0,
            'low': 0
        }
        
        for report in reports.values():
            for violation in report.violations:
                violation_counts[violation.constraint_type] = \
                    violation_counts.get(violation.constraint_type, 0) + 1
                severity_counts[violation.severity] = \
                    severity_counts.get(violation.severity, 0) + 1
        
        summary = {
            "total_tables": total_tables,
            "valid_tables_count": len(valid_tables),
            "invalid_tables_count": len(invalid_tables),
            "valid_tables": valid_tables,
            "invalid_tables": invalid_tables,
            "total_violations": sum(violation_counts.values()),
            "violations_by_type": violation_counts,
            "violations_by_severity": severity_counts,
            "database_has_integrity_issues": len(invalid_tables) > 0
        }
        
        return summary
    
    def export_validation_json(self) -> Dict[str, Any]:
        """
        Export complete validation results as JSON.
        
        Returns:
            Complete validation report with all tables and violations
        """
        reports = self.validate_all_tables()
        summary = self.get_validation_summary(reports)
        
        export_data = {
            "database_path": str(self.db_path),
            "summary": summary,
            "table_reports": {
                name: report.to_dict() 
                for name, report in reports.items()
            }
        }
        
        return export_data


def get_constraint_validator(
    db_path: str, 
    schema_extractor: Optional[RelationalSchemaExtractor] = None
) -> ConstraintValidator:
    """
    Factory function to create constraint validator instance.
    
    Args:
        db_path: Path to SQLite database
        schema_extractor: Optional schema extractor instance
        
    Returns:
        ConstraintValidator instance
    """
    return ConstraintValidator(db_path, schema_extractor)
