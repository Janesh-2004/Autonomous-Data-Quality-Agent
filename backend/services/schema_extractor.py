"""
Relational Schema Extractor Service
Extracts database schema metadata including PKs, FKs, and builds dependency graphs
for multi-table SQLite databases.

This is an ENHANCEMENT module that works alongside existing single-table processing.
"""
import sqlite3
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass, asdict
import logging
from collections import defaultdict

try:
    import networkx as nx
    NETWORKX_AVAILABLE = True
except ImportError:
    NETWORKX_AVAILABLE = False
    logging.warning("NetworkX not available. Dependency graph features will be limited.")


logger = logging.getLogger(__name__)


@dataclass
class ForeignKeyConstraint:
    """Represents a foreign key relationship"""
    id: int
    seq: int
    table: str
    from_column: str
    to_table: str
    to_column: str
    on_update: str
    on_delete: str
    match: str
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ColumnInfo:
    """Represents a column's schema information"""
    cid: int
    name: str
    type: str
    notnull: bool
    default_value: Any
    is_primary_key: bool
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TableSchema:
    """Complete schema information for a single table"""
    name: str
    columns: List[ColumnInfo]
    primary_keys: List[str]
    foreign_keys: List[ForeignKeyConstraint]
    row_count: int
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "columns": [col.to_dict() for col in self.columns],
            "primary_keys": self.primary_keys,
            "foreign_keys": [fk.to_dict() for fk in self.foreign_keys],
            "row_count": self.row_count
        }


class RelationalSchemaExtractor:
    """
    Extracts comprehensive schema metadata from SQLite databases.
    
    Features:
    - Auto-discovers all tables
    - Extracts primary keys (including composite)
    - Extracts foreign key constraints
    - Builds dependency graph
    - Generates topological sorting for safe cleaning order
    
    This service enhances the existing single-table workflow with multi-table capabilities.
    """
    
    def __init__(self, db_path: str):
        """
        Initialize schema extractor.
        
        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database file not found: {db_path}")
        
        self.tables: Dict[str, TableSchema] = {}
        self.dependency_graph: Optional[Any] = None
        logger.info(f"🔍 Schema extractor initialized for: {self.db_path}")
    
    def extract_all_tables(self) -> List[str]:
        """
        Discover all user tables in the database (excludes sqlite_* system tables).
        
        Returns:
            List of table names
        """
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT name FROM sqlite_master 
            WHERE type='table' 
            AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """)
        
        tables = [row[0] for row in cursor.fetchall()]
        conn.close()
        
        logger.info(f"📋 Discovered {len(tables)} tables: {', '.join(tables)}")
        return tables
    
    def extract_table_schema(self, table_name: str) -> TableSchema:
        """
        Extract complete schema information for a single table.
        
        Args:
            table_name: Name of the table
            
        Returns:
            TableSchema object with all metadata
        """
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        # 1. Get column information
        cursor.execute(f'PRAGMA table_info("{table_name}")')
        columns_raw = cursor.fetchall()
        
        columns = []
        primary_keys = []
        
        for col in columns_raw:
            col_info = ColumnInfo(
                cid=col[0],
                name=col[1],
                type=col[2],
                notnull=bool(col[3]),
                default_value=col[4],
                is_primary_key=bool(col[5])
            )
            columns.append(col_info)
            
            if col_info.is_primary_key:
                primary_keys.append(col_info.name)
        
        # 2. Get foreign key constraints
        cursor.execute(f'PRAGMA foreign_key_list("{table_name}")')
        fks_raw = cursor.fetchall()
        
        foreign_keys = []
        for fk in fks_raw:
            fk_constraint = ForeignKeyConstraint(
                id=fk[0],
                seq=fk[1],
                table=fk[2],
                from_column=fk[3],
                to_table=fk[2],
                to_column=fk[4],
                on_update=fk[5],
                on_delete=fk[6],
                match=fk[7]
            )
            foreign_keys.append(fk_constraint)
        
        # 3. Get row count
        cursor.execute(f'SELECT COUNT(*) FROM "{table_name}"')
        row_count = cursor.fetchone()[0]
        
        conn.close()
        
        schema = TableSchema(
            name=table_name,
            columns=columns,
            primary_keys=primary_keys,
            foreign_keys=foreign_keys,
            row_count=row_count
        )
        
        logger.info(
            f"✅ Extracted schema for '{table_name}': "
            f"{len(columns)} columns, {len(primary_keys)} PKs, {len(foreign_keys)} FKs, {row_count} rows"
        )
        
        return schema
    
    def extract_all_schemas(self) -> Dict[str, TableSchema]:
        """
        Extract schema information for all tables in the database.
        
        Returns:
            Dictionary mapping table names to TableSchema objects
        """
        tables = self.extract_all_tables()
        
        for table in tables:
            self.tables[table] = self.extract_table_schema(table)
        
        logger.info(f"📊 Extracted schemas for {len(self.tables)} tables")
        return self.tables
    
    def build_dependency_graph(self) -> Optional[Any]:
        """
        Build directed graph of table dependencies based on foreign keys.
        Parent tables point to child tables.
        
        Returns:
            NetworkX DiGraph if available, else None
        """
        if not NETWORKX_AVAILABLE:
            logger.warning("⚠️ NetworkX not installed. Cannot build dependency graph.")
            return None
        
        if not self.tables:
            self.extract_all_schemas()
        
        graph = nx.DiGraph()
        
        # Add all tables as nodes
        for table_name in self.tables:
            graph.add_node(table_name)
        
        # Add edges: parent -> child (FK relationship)
        for table_name, schema in self.tables.items():
            for fk in schema.foreign_keys:
                # Edge from referenced table (parent) to this table (child)
                parent_table = fk.to_table
                child_table = table_name
                
                if parent_table in graph and child_table in graph:
                    graph.add_edge(parent_table, child_table, constraint=fk.to_dict())
        
        self.dependency_graph = graph
        
        logger.info(
            f"🔗 Built dependency graph: {graph.number_of_nodes()} nodes, "
            f"{graph.number_of_edges()} edges"
        )
        
        return graph
    
    def get_topological_order(self) -> List[str]:
        """
        Get topological sorting of tables for safe processing order.
        Parent tables come before child tables.
        
        Returns:
            List of table names in processing order
            
        Raises:
            ValueError: If circular dependencies detected
        """
        if not NETWORKX_AVAILABLE:
            logger.warning("⚠️ NetworkX not available. Returning alphabetical order.")
            return sorted(self.tables.keys())
        
        if self.dependency_graph is None:
            self.build_dependency_graph()
        
        try:
            # Topological sort: parents before children
            order = list(nx.topological_sort(self.dependency_graph))
            logger.info(f"📋 Topological order: {' → '.join(order)}")
            return order
        except nx.NetworkXError as e:
            logger.error(f"❌ Circular dependency detected: {e}")
            raise ValueError(f"Circular dependency in database schema: {e}")
    
    def get_table_dependencies(self, table_name: str) -> Dict[str, List[str]]:
        """
        Get dependencies for a specific table.
        
        Args:
            table_name: Name of the table
            
        Returns:
            Dictionary with 'parents' and 'children' lists
        """
        if not NETWORKX_AVAILABLE or self.dependency_graph is None:
            self.build_dependency_graph()
        
        if not NETWORKX_AVAILABLE:
            # Fallback: use FK information directly
            schema = self.tables.get(table_name)
            if not schema:
                return {"parents": [], "children": []}
            
            parents = list(set(fk.to_table for fk in schema.foreign_keys))
            
            # Find children by scanning all tables
            children = []
            for t_name, t_schema in self.tables.items():
                if any(fk.to_table == table_name for fk in t_schema.foreign_keys):
                    children.append(t_name)
            
            return {"parents": parents, "children": children}
        
        # Use NetworkX for accurate dependency tracking
        parents = list(self.dependency_graph.predecessors(table_name))
        children = list(self.dependency_graph.successors(table_name))
        
        return {"parents": parents, "children": children}
    
    def detect_composite_keys(self) -> Dict[str, List[str]]:
        """
        Detect tables with composite primary keys.
        
        Returns:
            Dictionary mapping table names to their composite key columns
        """
        composite_keys = {}
        
        for table_name, schema in self.tables.items():
            if len(schema.primary_keys) > 1:
                composite_keys[table_name] = schema.primary_keys
        
        if composite_keys:
            logger.info(f"🔑 Detected composite keys in: {', '.join(composite_keys.keys())}")
        
        return composite_keys
    
    def get_summary(self) -> Dict[str, Any]:
        """
        Get comprehensive summary of database schema.
        
        Returns:
            Dictionary with schema statistics and metadata
        """
        if not self.tables:
            self.extract_all_schemas()
        
        total_columns = sum(len(schema.columns) for schema in self.tables.values())
        total_rows = sum(schema.row_count for schema in self.tables.values())
        total_fks = sum(len(schema.foreign_keys) for schema in self.tables.values())
        
        tables_with_fks = [
            name for name, schema in self.tables.items() 
            if schema.foreign_keys
        ]
        
        composite_keys = self.detect_composite_keys()
        
        summary = {
            "database_path": str(self.db_path),
            "total_tables": len(self.tables),
            "total_columns": total_columns,
            "total_rows": total_rows,
            "total_foreign_keys": total_fks,
            "tables_with_foreign_keys": tables_with_fks,
            "composite_keys": composite_keys,
            "has_relationships": total_fks > 0,
            "networkx_available": NETWORKX_AVAILABLE
        }
        
        if NETWORKX_AVAILABLE and self.dependency_graph:
            try:
                cleaning_order = self.get_topological_order()
                summary["recommended_cleaning_order"] = cleaning_order
            except ValueError as e:
                summary["recommended_cleaning_order"] = None
                summary["circular_dependency_error"] = str(e)
        
        return summary
    
    def export_schema_json(self) -> Dict[str, Any]:
        """
        Export complete schema information as JSON-serializable dictionary.
        
        Returns:
            Complete schema metadata
        """
        if not self.tables:
            self.extract_all_schemas()
        
        schema_json = {
            "metadata": self.get_summary(),
            "tables": {
                name: schema.to_dict() 
                for name, schema in self.tables.items()
            }
        }
        
        # Add relationship map
        relationship_map = {}
        for table_name in self.tables:
            relationship_map[table_name] = self.get_table_dependencies(table_name)
        
        schema_json["relationships"] = relationship_map
        
        return schema_json


def get_schema_extractor(db_path: str) -> RelationalSchemaExtractor:
    """
    Factory function to create schema extractor instance.
    
    Args:
        db_path: Path to SQLite database
        
    Returns:
        RelationalSchemaExtractor instance
    """
    return RelationalSchemaExtractor(db_path)
