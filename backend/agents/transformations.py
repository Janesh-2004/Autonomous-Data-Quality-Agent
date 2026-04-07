"""
Transformation Endpoints for Data Quality Management
This module handles JSON parsing, individual transformation application,
and batch transformation processing with error recovery.
"""
from fastapi import FastAPI, Query, HTTPException
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime
import json
import pandas as pd
import numpy as np
import traceback

from backend.utils import fix_code_with_llm
from backend.services.azure_openai_service import get_azure_openai_service


def convert_numpy_types(obj: Any) -> Any:
    """
    Recursively convert numpy types to native Python types for JSON serialization.
    Handles all numpy types, pandas types, and nested structures.
    """
    if obj is None:
        return None
    
    # Handle numpy numeric types
    if isinstance(obj, (np.integer, np.floating)):
        return obj.item()
    
    # Handle numpy bool
    if isinstance(obj, np.bool_):
        return bool(obj)
    
    # Handle numpy string (np.unicode_ removed in NumPy 2.0, use np.str_ instead)
    if isinstance(obj, np.str_):
        return str(obj)
    
    # Handle numpy arrays
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    
    # Handle pandas Series
    if isinstance(obj, pd.Series):
        return obj.to_dict()
    
    # Handle pandas DataFrame
    if isinstance(obj, pd.DataFrame):
        return obj.to_dict(orient='records')
    
    # Handle datetime
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    
    # Handle dict - recurse through values
    if isinstance(obj, dict):
        return {key: convert_numpy_types(value) for key, value in obj.items()}
    
    # Handle list/tuple - recurse through items
    if isinstance(obj, (list, tuple)):
        return [convert_numpy_types(item) for item in obj]
    
    # Return as-is for other types
    return obj


def register_transformation_routes(app: FastAPI):
    """
    Register all transformation-related endpoints.
    
    Endpoints:
    - POST /parse-transformation-json: Load and parse transformation JSON
    - POST /apply-transformation: Apply single transformation with error recovery
    - POST /apply-all-transformations: Batch apply all transformations
    """
    
    # Get project root for data folder access
    backend_dir = Path(__file__).parent.parent
    project_root = backend_dir.parent
    data_transformations_dir = project_root / "data" / "transformations"
    data_uploads_dir = project_root / "data" / "uploads"
    
    # Ensure directories exist
    data_transformations_dir.mkdir(parents=True, exist_ok=True)
    data_uploads_dir.mkdir(parents=True, exist_ok=True)

    @app.post("/parse-transformation-json")
    async def parse_transformation_json(json_path: str = Query(..., description="Path to recommendations JSON file")):
        """
        Parse transformation recommendations from JSON file.
        
        Args:
            json_path: Full path to the JSON file containing recommendations
        
        Returns:
            JSON with dataset_name, metadata, transformations array, and total count
        
        Raises:
            HTTPException: If file not found or JSON parsing fails
        """
        try:
            json_file_path = Path(json_path)
            
            if not json_file_path.exists():
                raise HTTPException(
                    status_code=404,
                    detail=f"JSON file not found: {json_path}"
                )
            
            with open(json_file_path, 'r') as f:
                json_data = json.load(f)
            
            # Extract dataset name from filename
            dataset_name = json_file_path.stem.replace('_final_recommendations_', '').split('_')[0]
            
            # Detect if this is a database or CSV file
            dataset_type = json_data.get('dataset_type', 'single_table')
            is_database = dataset_type == 'database' or 'recommendations_by_table' in json_data
            
            # Build transformations array
            transformations = []
            transformation_id = 1
            
            if is_database:
                # DATABASE FORMAT: recommendations organized by table > column
                recommendations_by_table = json_data.get('recommendations_by_table', {})
                
                for table_name, table_recommendations in recommendations_by_table.items():
                    if isinstance(table_recommendations, dict):
                        for column_name, column_recommendations in table_recommendations.items():
                            if isinstance(column_recommendations, dict):
                                # Get data_type from recommendations
                                data_type = column_recommendations.get('data_type') or column_recommendations.get('dtype') or 'unknown'
                                
                                # Generate description if missing
                                if 'description' not in column_recommendations:
                                    # Create description from type field
                                    rec_type = column_recommendations.get('type', 'Data Transformation')
                                    reason = column_recommendations.get('reason', 'Data quality improvement')
                                    description = f"{rec_type}: {reason}" if reason else rec_type
                                else:
                                    description = column_recommendations.get('description', '')
                                
                                transformation = {
                                    'id': transformation_id,
                                    'table': table_name,
                                    'column': column_name,
                                    'description': description,  # Use generated or existing description
                                    'reason': column_recommendations.get('reason', ''),
                                    'expected_outcome': column_recommendations.get('expected_outcome', ''),
                                    'quality_impact': column_recommendations.get('quality_impact', ''),
                                    'code_example': column_recommendations.get('code_example', ''),
                                    'status': 'pending',
                                    'dtype': data_type
                                }
                                transformations.append(transformation)
                                transformation_id += 1
            else:
                # CSV FORMAT: recommendations organized by column (existing logic)
                recommendations = json_data.get('recommendations', {})
                
                for column_name, column_recommendations in recommendations.items():
                    if isinstance(column_recommendations, dict):
                        # Get data_type from recommendations (check both 'data_type' and 'dtype' for compatibility)
                        data_type = column_recommendations.get('data_type') or column_recommendations.get('dtype') or 'unknown'
                        
                        # Generate description if missing
                        if 'description' not in column_recommendations:
                            # Create description from type field
                            rec_type = column_recommendations.get('type', 'Data Transformation')
                            reason = column_recommendations.get('reason', 'Data quality improvement')
                            description = f"{rec_type}: {reason}" if reason else rec_type
                        else:
                            description = column_recommendations.get('description', '')
                        
                        transformation = {
                            'id': transformation_id,
                            'column': column_name,
                            'description': description,  # Use generated or existing description
                            'reason': column_recommendations.get('reason', ''),
                            'expected_outcome': column_recommendations.get('expected_outcome', ''),
                            'quality_impact': column_recommendations.get('quality_impact', ''),
                            'code_example': column_recommendations.get('code_example', ''),
                            'status': 'pending',
                            'dtype': data_type
                        }
                        transformations.append(transformation)
                        transformation_id += 1
            
            # Prepare metadata summary
            metadata_summary = {
                'total_transformations': len(transformations),
                'generated_at': json_data.get('generated_at', 'unknown'),
                'dataset_type': dataset_type
            }
            
            if is_database:
                recommendations_by_table = json_data.get('recommendations_by_table', {})
                metadata_summary['database_name'] = dataset_name
                metadata_summary['total_tables'] = len(recommendations_by_table)
                metadata_summary['tables'] = list(recommendations_by_table.keys())
            else:
                metadata_summary['total_columns'] = len(json_data.get('recommendations', {}))
            
            response_data = {
                'success': True,
                'dataset_name': dataset_name,
                'dataset_type': dataset_type,
                'metadata_summary': metadata_summary,
                'transformations': transformations,
                'total_transformations': len(transformations)
            }
            
            return convert_numpy_types(response_data)
        
        except json.JSONDecodeError as e:
            raise HTTPException(
                status_code=400,
                detail={
                    'error': f'JSON parsing error: {str(e)}',
                    'file': json_path
                }
            )
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail={
                    'error': str(e),
                    'traceback': traceback.format_exc()
                }
            )

    @app.post("/apply-transformation")
    async def apply_transformation(
        table_name: str = Query(..., description="Dataset name"),
        transformation_id: int = Query(..., description="Transformation ID to apply"),
        json_path: str = Query(..., description="Path to recommendations JSON")
    ):
        """
        Apply a single transformation to a dataset with automatic error recovery.
        Supports both CSV files and database files (multi-table).
        
        Args:
            table_name: Name of the dataset (e.g., "Titanic-Dataset")
            transformation_id: ID of the transformation to apply
            json_path: Path to the recommendations JSON file
        
        Returns:
            JSON with success status, rows affected, changes detected, and file path
        
        Raises:
            HTTPException: If transformation fails even after LLM auto-fix attempt
        """
        try:
            # Load JSON
            json_file_path = Path(json_path)
            if not json_file_path.exists():
                raise HTTPException(status_code=404, detail=f"JSON file not found: {json_path}")
            
            with open(json_file_path, 'r') as f:
                json_data = json.load(f)
            
            # Detect dataset type
            dataset_type = json_data.get('dataset_type', 'single_table')
            is_database = dataset_type == 'database' or 'recommendations_by_table' in json_data
            
            # Find target transformation by ID
            target_transformation = None
            target_column = None
            target_table = None
            transformation_counter = 1
            
            if is_database:
                # DATABASE FORMAT: Find transformation in recommendations_by_table
                recommendations_by_table = json_data.get('recommendations_by_table', {})
                
                for tbl_name, table_recommendations in recommendations_by_table.items():
                    if isinstance(table_recommendations, dict):
                        for column_name, column_rec in table_recommendations.items():
                            if transformation_counter == transformation_id:
                                target_table = tbl_name
                                target_column = column_name
                                target_transformation = column_rec
                                break
                            transformation_counter += 1
                    if target_transformation:
                        break
            else:
                # CSV FORMAT: Find transformation in recommendations
                recommendations = json_data.get('recommendations', {})
                
                for column_name, column_rec in recommendations.items():
                    if transformation_counter == transformation_id:
                        target_column = column_name
                        target_transformation = column_rec
                        break
                    transformation_counter += 1
            
            if target_transformation is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Transformation ID {transformation_id} not found"
                )
            
            # Handle DATABASE FILES (multi-table)
            if is_database:
                import sqlite3
                from pandas import ExcelWriter, ExcelFile
                
                # Find original database file
                possible_exts = [".db", ".sqlite"]
                dataset_file = None
                for ext in possible_exts:
                    candidate = data_uploads_dir / f"{table_name}{ext}"
                    if candidate.exists():
                        dataset_file = candidate
                        break
                
                if not dataset_file:
                    # Try glob for any file starting with table_name
                    files = list(data_uploads_dir.glob(f"{table_name}*"))
                    db_files = [f for f in files if f.suffix in [".db", ".sqlite"]]
                    if not db_files:
                        raise HTTPException(
                            status_code=404,
                            detail=f"Database file {table_name} not found in uploads folder"
                        )
                    dataset_file = db_files[0]
                
                # Check if transformed Excel file already exists
                transformed_excel_path = data_transformations_dir / f"{table_name}_transformed_individual.xlsx"
                
                if transformed_excel_path.exists():
                    # Load existing transformed Excel file
                    print(f"[DB Individual] Loading existing transformed file: {transformed_excel_path}")
                    xls = pd.ExcelFile(transformed_excel_path)
                    all_tables = {sheet_name: pd.read_excel(xls, sheet_name=sheet_name) for sheet_name in xls.sheet_names}
                    xls.close()
                    source_info = f"Existing transformed Excel file: {transformed_excel_path.name}"
                else:
                    # Create new transformed file by loading all tables from original database
                    print(f"[DB Individual] Creating new transformed file from: {dataset_file}")
                    conn = sqlite3.connect(dataset_file)
                    table_list = pd.read_sql_query("SELECT name FROM sqlite_master WHERE type='table'", conn)
                    
                    if table_list.empty:
                        conn.close()
                        raise HTTPException(status_code=400, detail="No tables found in database.")
                    
                    all_tables = {}
                    for _, row in table_list.iterrows():
                        tbl_name = row['name']
                        all_tables[tbl_name] = pd.read_sql_query(f"SELECT * FROM [{tbl_name}]", conn)
                    
                    conn.close()
                    source_info = f"Original database file: {dataset_file.name}"
                
                # Get the specific table to transform
                if target_table not in all_tables:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Table '{target_table}' not found in database. Available tables: {list(all_tables.keys())}"
                    )
                
                df = all_tables[target_table].copy()
                
                # Verify column exists
                if target_column not in df.columns:
                    raise HTTPException(
                        status_code=400,
                        detail={
                            'error': f'Column "{target_column}" not found in table "{target_table}"',
                            'available_columns': df.columns.tolist()
                        }
                    )
                
                # Store before-state
                original_missing = df[target_column].isnull().sum()
                
                # Extract code
                code_example = target_transformation.get('code_example', '')
                if not code_example or not code_example.strip():
                    raise HTTPException(
                        status_code=400,
                        detail="No code example provided for this transformation"
                    )
                
                code_clean = code_example.strip()
                
                # Filter out sample DataFrame creation lines
                code_lines = code_clean.splitlines()
                filtered_lines = []
                for line in code_lines:
                    if line.strip().startswith('df = pd.DataFrame') or line.strip().startswith('df=pd.DataFrame'):
                        continue
                    filtered_lines.append(line)
                safe_code = '\n'.join(filtered_lines)
                
                # Attempt execution
                llm_auto_fixed = False
                fixed_code = None
                original_error = None
                
                try:
                    exec_context = {'df': df, 'pd': pd, 'np': np, '__builtins__': __builtins__}
                    exec(safe_code, exec_context)
                    df = exec_context.get('df', df)
                
                except Exception as e:
                    # Try LLM auto-fix
                    original_error = str(e)
                    df_info = {
                        'shape': df.shape,
                        'columns': df.columns.tolist(),
                        'dtypes': {col: str(dtype) for col, dtype in df.dtypes.items()},
                        'column_exists': target_column in df.columns
                    }
                    
                    try:
                        # Get Azure OpenAI client
                        azure_service = get_azure_openai_service()
                        if not azure_service.is_configured():
                            raise Exception("Azure OpenAI service not configured. Cannot auto-fix code.")
                        
                        fixed_result = fix_code_with_llm(
                            code_example,
                            original_error,
                            target_column,
                            target_transformation.get('description', ''),
                            azure_service.client,
                            df_info
                        )
                        
                        if not fixed_result.get('success', False):
                            raise Exception(f"LLM fix failed: {fixed_result.get('explanation', 'Unknown error')}")
                        
                        fixed_code = fixed_result.get('fixed_code', code_example)
                        
                        # Try fixed code
                        exec_context = {'df': df, 'pd': pd, 'np': np, '__builtins__': __builtins__}
                        exec(fixed_code, exec_context)
                        df = exec_context.get('df', df)
                        llm_auto_fixed = True
                    
                    except Exception as llm_error:
                        raise HTTPException(
                            status_code=400,
                            detail={
                                'error': f'Transformation failed and LLM auto-fix also failed: {str(llm_error)}',
                                'original_error': original_error,
                                'traceback': traceback.format_exc(),
                                'original_code': code_clean
                            }
                        )
                
                # Calculate after-state (safely handle if column no longer exists)
                try:
                    if target_column in df.columns:
                        new_missing = df[target_column].isnull().sum()
                        changes_detected = (original_missing != new_missing)
                    else:
                        # Column was transformed away (e.g., get_dummies, drop, rename)
                        new_missing = 0
                        changes_detected = True  # Definitely changed if column is gone
                except Exception:
                    # Fallback if any error checking column
                    new_missing = 0
                    changes_detected = True
                
                # Update the specific table in all_tables dict
                all_tables[target_table] = df
                
                # Save all tables to Excel file (overwrite if exists)
                with ExcelWriter(transformed_excel_path) as writer:
                    for tbl_name, tbl_df in all_tables.items():
                        tbl_df.to_excel(writer, sheet_name=tbl_name, index=False)
                
                print(f"[DB Individual] Saved transformed file: {transformed_excel_path}")
                
                return convert_numpy_types({
                    'success': True,
                    'rows_affected': len(df),
                    'changes_detected': changes_detected,
                    'missing_before': int(original_missing),
                    'missing_after': int(new_missing),
                    'llm_auto_fixed': llm_auto_fixed,
                    'fixed_code': fixed_code,
                    'code_executed': safe_code if not llm_auto_fixed else fixed_code,
                    'source_dataset': source_info,
                    'target_table': target_table,
                    'target_column': target_column,
                    'working_file': str(transformed_excel_path.relative_to(project_root)),
                    'dataset_type': 'database'
                })
            
            # Handle CSV and EXCEL FILES (single table)
            else:
                # Load the LATEST transformed dataset if available, otherwise use original
                # This ensures sequential/chained transformations where each builds on the previous
                
                # Determine file type from original upload
                original_file_type = None
                original_dataset_file = None
                
                # Check for CSV file first
                csv_file = data_uploads_dir / f"{table_name}.csv"
                if csv_file.exists():
                    original_file_type = 'csv'
                    original_dataset_file = csv_file
                else:
                    # Check for CSV with glob pattern
                    csv_files = list(data_uploads_dir.glob(f"{table_name}*.csv"))
                    if csv_files:
                        original_file_type = 'csv'
                        original_dataset_file = csv_files[0]
                
                # Check for Excel file if CSV not found
                if not original_file_type:
                    for ext in ['.xlsx', '.xls']:
                        excel_file = data_uploads_dir / f"{table_name}{ext}"
                        if excel_file.exists():
                            original_file_type = 'excel'
                            original_dataset_file = excel_file
                            break
                    
                    # Try glob pattern for Excel
                    if not original_file_type:
                        excel_files = list(data_uploads_dir.glob(f"{table_name}*.xlsx")) + list(data_uploads_dir.glob(f"{table_name}*.xls"))
                        if excel_files:
                            original_file_type = 'excel'
                            original_dataset_file = excel_files[0]
                
                if not original_file_type or not original_dataset_file:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Dataset {table_name} not found in uploads folder (checked .csv, .xlsx, .xls)"
                    )
                
                # First, try to find the individual transformed file (created by previous transformations)
                # Use appropriate extension based on original file type
                if original_file_type == 'csv':
                    individual_transformed_file_path = data_transformations_dir / f"{table_name}_transformed_individual.csv"
                else:  # excel
                    individual_transformed_file_path = data_transformations_dir / f"{table_name}_transformed_individual.xlsx"
                
                if individual_transformed_file_path.exists():
                    # Load from individual transformed file (result of previous transformation)
                    if original_file_type == 'csv':
                        df = pd.read_csv(individual_transformed_file_path)
                    else:  # excel
                        df = pd.read_excel(individual_transformed_file_path)
                    source_info = f"Individual transformation dataset from previous step: {individual_transformed_file_path.name}"
                else:
                    # Fallback to original dataset from uploads if no transformations exist yet
                    if original_file_type == 'csv':
                        df = pd.read_csv(original_dataset_file)
                    else:  # excel
                        df = pd.read_excel(original_dataset_file)
                    source_info = f"Original uploaded dataset: {original_dataset_file.name}"
                
                # Verify column exists
                if target_column not in df.columns:
                    raise HTTPException(
                        status_code=400,
                        detail={
                            'error': f'Column "{target_column}" not found in dataset',
                            'available_columns': df.columns.tolist()
                        }
                    )
                
                # Store before-state
                original_missing = df[target_column].isnull().sum()
                
                # Extract code
                code_example = target_transformation.get('code_example', '')
                if not code_example or not code_example.strip():
                    raise HTTPException(
                        status_code=400,
                        detail="No code example provided for this transformation"
                    )
                
                code_clean = code_example.strip()
                
                # Attempt execution
                llm_auto_fixed = False
                fixed_code = None
                original_error = None
                
                try:
                    exec_context = {'df': df, 'pd': pd, 'np': np, '__builtins__': __builtins__}
                    exec(code_clean, exec_context)
                    df = exec_context.get('df', df)  # Update df from exec_context
                
                except Exception as e:
                    # Try LLM auto-fix
                    original_error = str(e)
                    df_info = {
                        'shape': df.shape,
                        'columns': df.columns.tolist(),
                        'dtypes': {col: str(dtype) for col, dtype in df.dtypes.items()},
                        'column_exists': target_column in df.columns
                    }
                    
                    try:
                        # Get Azure OpenAI client
                        azure_service = get_azure_openai_service()
                        if not azure_service.is_configured():
                            raise Exception("Azure OpenAI service not configured. Cannot auto-fix code.")
                        
                        fixed_result = fix_code_with_llm(
                            code_example,
                            original_error,
                            target_column,
                            target_transformation.get('description', ''),
                            azure_service.client,
                            df_info
                        )
                        
                        if not fixed_result.get('success', False):
                            raise Exception(f"LLM fix failed: {fixed_result.get('explanation', 'Unknown error')}")
                        
                        fixed_code = fixed_result.get('fixed_code', code_example)
                        
                        # Try fixed code
                        exec_context = {'df': df, 'pd': pd, 'np': np, '__builtins__': __builtins__}
                        exec(fixed_code, exec_context)
                        df = exec_context.get('df', df)
                        llm_auto_fixed = True
                    
                    except Exception as llm_error:
                        raise HTTPException(
                            status_code=400,
                            detail={
                                'error': f'Transformation failed and LLM auto-fix also failed: {str(llm_error)}',
                                'original_error': original_error,
                                'traceback': traceback.format_exc(),
                                'original_code': code_clean
                            }
                        )
                
                # Calculate after-state (safely handle if column no longer exists)
                try:
                    if target_column in df.columns:
                        new_missing = df[target_column].isnull().sum()
                        changes_detected = (original_missing != new_missing)
                    else:
                        # Column was transformed away (e.g., get_dummies, drop, rename)
                        new_missing = 0
                        changes_detected = True  # Definitely changed if column is gone
                except Exception:
                    # Fallback if any error checking column
                    new_missing = 0
                    changes_detected = True
                
                # Save to a consistent file for sequential individual transformations
                # Use format: {table_name}_transformed_individual.{ext} - this gets overwritten with each transformation
                # Use appropriate extension based on original file type
                if original_file_type == 'csv':
                    individual_transformed_filename = f"{table_name}_transformed_individual.csv"
                    individual_transformed_file = data_transformations_dir / individual_transformed_filename
                    df.to_csv(individual_transformed_file, index=False)
                else:  # excel
                    individual_transformed_filename = f"{table_name}_transformed_individual.xlsx"
                    individual_transformed_file = data_transformations_dir / individual_transformed_filename
                    df.to_excel(individual_transformed_file, index=False)
                
                return convert_numpy_types({
                    'success': True,
                    'rows_affected': len(df),
                    'changes_detected': changes_detected,
                    'missing_before': int(original_missing),
                    'missing_after': int(new_missing),
                    'llm_auto_fixed': llm_auto_fixed,
                    'fixed_code': fixed_code,
                    'code_executed': code_clean,
                    'source_dataset': source_info,
                    'working_file': str(individual_transformed_file.relative_to(project_root)),
                    'dataset_type': 'single_table',
                    'file_type': original_file_type
                })
        
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail={
                    'error': str(e),
                    'traceback': traceback.format_exc()
                }
            )

    @app.post("/apply-all-transformations")
    async def apply_all_transformations(
        table_name: str = Query(..., description="Dataset name"),
        json_path: str = Query(..., description="Path to recommendations JSON")
    ):
        """
        Apply all transformations to a dataset sequentially.
        Continues on individual transformation failures.
        
        Args:
            table_name: Name of the dataset
            json_path: Path to the recommendations JSON file
        
        Returns:
            JSON with summary counts and per-transformation status/results
        
        Raises:
            HTTPException: If critical errors occur (file not found, etc.)
        """
        try:
            # Load JSON
            json_file_path = Path(json_path)
            if not json_file_path.exists():
                raise HTTPException(status_code=404, detail=f"JSON file not found: {json_path}")
            
            with open(json_file_path, 'r') as f:
                json_data = json.load(f)
            
            recommendations = json_data.get('recommendations', {})
            
            # Load original dataset from uploads
            # Try .csv, .xlsx, .xls, .db, .sqlite extensions
            possible_exts = [".csv", ".xlsx", ".xls", ".db", ".sqlite"]
            dataset_file = None
            for ext in possible_exts:
                candidate = data_uploads_dir / f"{table_name}{ext}"
                if candidate.exists():
                    dataset_file = candidate
                    break
            if not dataset_file:
                # Try glob for any file starting with table_name
                files = list(data_uploads_dir.glob(f"{table_name}*"))
                if not files:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Dataset {table_name} not found in uploads folder"
                    )
                dataset_file = files[0]

            # CSV logic
            if dataset_file.suffix == ".csv":
                # Use CSV filename (without extension) as table name
                csv_table_name = dataset_file.stem
                df = pd.read_csv(dataset_file)
                original_shape = df.shape
                successful_count = 0
                failed_count = 0
                skipped_count = 0
                execution_summary = []
                transformation_id = 1
                df_transformed = df.copy()
                # For status JSON
                status_json = {
                    "db_name": csv_table_name,
                    "tables": {
                        csv_table_name: {}
                    }
                }
                for column_name, column_rec in recommendations.items():
                    if not isinstance(column_rec, dict):
                        continue
                    code_example = column_rec.get('code_example', '')
                    if not code_example or not code_example.strip():
                        print(f"[CSV] Skipping transformation: table={csv_table_name}, column={column_name} (no code example)")
                        execution_summary.append({
                            'id': transformation_id,
                            'table': csv_table_name,
                            'column': column_name,
                            'status': 'skipped',
                            'message': 'No code example provided',
                            'changes': None
                        })
                        skipped_count += 1
                        transformation_id += 1
                        continue
                    try:
                        if column_name in df_transformed.columns:
                            missing_before = df_transformed[column_name].isnull().sum()
                        else:
                            missing_before = 0
                        print(f"[CSV] Before: table={csv_table_name}, column={column_name}, missing={missing_before}")
                        code_clean = code_example.strip()
                        code_lines = code_clean.splitlines()
                        filtered_lines = []
                        for line in code_lines:
                            if line.strip().startswith('df = pd.DataFrame') or line.strip().startswith('df=pd.DataFrame'):
                                continue
                            filtered_lines.append(line)
                        safe_code = '\n'.join(filtered_lines)
                        exec_context = {'df': df_transformed, 'pd': pd, 'np': np, '__builtins__': __builtins__}
                        exec(safe_code, exec_context)
                        # Ensure df_transformed is updated if code reassigns df (e.g., with get_dummies)
                        df_transformed = exec_context.get('df', df_transformed)
                        if column_name in df_transformed.columns:
                            missing_after = df_transformed[column_name].isnull().sum()
                        else:
                            missing_after = 0
                        print(f"[CSV] After: table={csv_table_name}, column={column_name}, missing={missing_after}")
                        changes = {
                            'missing_before': int(missing_before),
                            'missing_after': int(missing_after),
                            'difference': int(missing_before - missing_after)
                        }
                        print(f"[CSV] Success: table={csv_table_name}, column={column_name}, changes={changes}")
                        execution_summary.append({
                            'id': transformation_id,
                            'table': csv_table_name,
                            'column': column_name,
                            'status': 'success',
                            'message': f'Successfully transformed {column_name}',
                            'changes': changes
                        })
                        status_json["tables"][csv_table_name][column_name] = "success"
                        successful_count += 1
                    except Exception as e:
                        print(f"[CSV] Failed: table={csv_table_name}, column={column_name}, error={str(e)}")
                        execution_summary.append({
                            'id': transformation_id,
                            'table': csv_table_name,
                            'column': column_name,
                            'status': 'failed',
                            'message': f'Error: {str(e)[:100]}',
                            'changes': None,
                            'error_details': str(e)
                        })
                        status_json["tables"][csv_table_name][column_name] = "failed"
                        failed_count += 1
                    transformation_id += 1
                # Save final dataset to transformations folder with timestamp
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                output_filename = f"{csv_table_name}_transformed_all_{timestamp}.csv"
                output_file = data_transformations_dir / output_filename
                df_transformed.to_csv(output_file, index=False)
                final_shape = df_transformed.shape
                # Save status JSON
                status_dir = project_root / "data" / "status"
                status_dir.mkdir(parents=True, exist_ok=True)
                status_file = status_dir / f"{csv_table_name}_transformation_status.json"
                with open(status_file, "w") as sf:
                    json.dump(status_json, sf, indent=2)
                return convert_numpy_types({
                    'message': 'Successfully applied all transformations',
                    'summary': {
                        'total': successful_count + failed_count + skipped_count,
                        'successful': successful_count,
                        'failed': failed_count,
                        'skipped': skipped_count
                    },
                    'transformations': execution_summary,
                    'dataset_info': {
                        'original_shape': list(original_shape),
                        'final_shape': list(final_shape),
                        'working_file': str(output_file.relative_to(project_root)),
                        'status_file': str(status_file.relative_to(project_root))
                    }
                })
            # Excel logic (similar to CSV but with Excel read/write)
            elif dataset_file.suffix in [".xlsx", ".xls"]:
                # Use Excel filename (without extension) as table name
                excel_table_name = dataset_file.stem
                df = pd.read_excel(dataset_file)
                original_shape = df.shape
                successful_count = 0
                failed_count = 0
                skipped_count = 0
                execution_summary = []
                transformation_id = 1
                df_transformed = df.copy()
                # For status JSON
                status_json = {
                    "db_name": excel_table_name,
                    "tables": {
                        excel_table_name: {}
                    }
                }
                for column_name, column_rec in recommendations.items():
                    if not isinstance(column_rec, dict):
                        continue
                    code_example = column_rec.get('code_example', '')
                    if not code_example or not code_example.strip():
                        print(f"[EXCEL] Skipping transformation: table={excel_table_name}, column={column_name} (no code example)")
                        execution_summary.append({
                            'id': transformation_id,
                            'table': excel_table_name,
                            'column': column_name,
                            'status': 'skipped',
                            'message': 'No code example provided',
                            'changes': None
                        })
                        skipped_count += 1
                        transformation_id += 1
                        continue
                    try:
                        if column_name in df_transformed.columns:
                            missing_before = df_transformed[column_name].isnull().sum()
                        else:
                            missing_before = 0
                        print(f"[EXCEL] Before: table={excel_table_name}, column={column_name}, missing={missing_before}")
                        code_clean = code_example.strip()
                        code_lines = code_clean.splitlines()
                        filtered_lines = []
                        for line in code_lines:
                            if line.strip().startswith('df = pd.DataFrame') or line.strip().startswith('df=pd.DataFrame'):
                                continue
                            filtered_lines.append(line)
                        safe_code = '\n'.join(filtered_lines)
                        exec_context = {'df': df_transformed, 'pd': pd, 'np': np, '__builtins__': __builtins__}
                        exec(safe_code, exec_context)
                        # Ensure df_transformed is updated if code reassigns df (e.g., with get_dummies)
                        df_transformed = exec_context.get('df', df_transformed)
                        if column_name in df_transformed.columns:
                            missing_after = df_transformed[column_name].isnull().sum()
                        else:
                            missing_after = 0
                        print(f"[EXCEL] After: table={excel_table_name}, column={column_name}, missing={missing_after}")
                        changes = {
                            'missing_before': int(missing_before),
                            'missing_after': int(missing_after),
                            'difference': int(missing_before - missing_after)
                        }
                        print(f"[EXCEL] Success: table={excel_table_name}, column={column_name}, changes={changes}")
                        execution_summary.append({
                            'id': transformation_id,
                            'table': excel_table_name,
                            'column': column_name,
                            'status': 'success',
                            'message': f'Successfully transformed {column_name}',
                            'changes': changes
                        })
                        status_json["tables"][excel_table_name][column_name] = "success"
                        successful_count += 1
                    except Exception as e:
                        print(f"[EXCEL] Failed: table={excel_table_name}, column={column_name}, error={str(e)}")
                        execution_summary.append({
                            'id': transformation_id,
                            'table': excel_table_name,
                            'column': column_name,
                            'status': 'failed',
                            'message': f'Error: {str(e)[:100]}',
                            'changes': None,
                            'error_details': str(e)
                        })
                        status_json["tables"][excel_table_name][column_name] = "failed"
                        failed_count += 1
                    transformation_id += 1
                # Save final dataset to transformations folder with timestamp (as Excel)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                output_filename = f"{excel_table_name}_transformed_all_{timestamp}.xlsx"
                output_file = data_transformations_dir / output_filename
                df_transformed.to_excel(output_file, index=False)
                final_shape = df_transformed.shape
                # Save status JSON
                status_dir = project_root / "data" / "status"
                status_dir.mkdir(parents=True, exist_ok=True)
                status_file = status_dir / f"{excel_table_name}_transformation_status.json"
                with open(status_file, "w") as sf:
                    json.dump(status_json, sf, indent=2)
                return convert_numpy_types({
                    'message': 'Successfully applied all transformations',
                    'summary': {
                        'total': successful_count + failed_count + skipped_count,
                        'successful': successful_count,
                        'failed': failed_count,
                        'skipped': skipped_count
                    },
                    'transformations': execution_summary,
                    'dataset_info': {
                        'original_shape': list(original_shape),
                        'final_shape': list(final_shape),
                        'working_file': str(output_file.relative_to(project_root)),
                        'status_file': str(status_file.relative_to(project_root))
                    }
                })
            # DB logic: apply transformations to all tables, output Excel
            elif dataset_file.suffix in [".db", ".sqlite"]:
                import sqlite3
                from pandas import ExcelWriter
                conn = sqlite3.connect(dataset_file)
                table_list = pd.read_sql_query("SELECT name FROM sqlite_master WHERE type='table'", conn)
                if table_list.empty:
                    raise HTTPException(status_code=400, detail="No tables found in database.")
                # Load recommendations by table
                with open(json_file_path, 'r') as f:
                    json_data = json.load(f)
                recommendations_by_table = json_data.get('recommendations_by_table', {})
                all_execution_summary = []
                original_shapes = {}
                final_shapes = {}
                transformed_tables = {}
                # For status JSON
                db_name = dataset_file.stem
                status_json = {
                    "db_name": db_name,
                    "tables": {}
                }
                for _, row in table_list.iterrows():
                    tbl_name = row['name']
                    status_json["tables"][tbl_name] = {}
                    df = pd.read_sql_query(f"SELECT * FROM [{tbl_name}]", conn)
                    original_shapes[tbl_name] = df.shape
                    table_recs = recommendations_by_table.get(tbl_name, {})
                    successful_count = 0
                    failed_count = 0
                    skipped_count = 0
                    execution_summary = []
                    transformation_id = 1
                    # Make a copy to apply only successful transformations
                    df_transformed = df.copy()
                    # Always process all columns in recommendations, even if not present in DataFrame
                    for column_name, column_rec in table_recs.items():
                        if not isinstance(column_rec, dict):
                            execution_summary.append({
                                'id': transformation_id,
                                'table': tbl_name,
                                'column': column_name,
                                'status': 'skipped',
                                'message': 'Recommendation not a dict',
                                'changes': None
                            })
                            skipped_count += 1
                            transformation_id += 1
                            continue
                        code_example = column_rec.get('code_example', '')
                        if not code_example or not code_example.strip():
                            print(f"[DB] Skipping transformation: table={tbl_name}, column={column_name} (no code example)")
                            execution_summary.append({
                                'id': transformation_id,
                                'table': tbl_name,
                                'column': column_name,
                                'status': 'skipped',
                                'message': 'No code example provided',
                                'changes': None
                            })
                            skipped_count += 1
                            transformation_id += 1
                            continue
                        try:
                            if column_name in df_transformed.columns:
                                missing_before = df_transformed[column_name].isnull().sum()
                            else:
                                missing_before = 0
                            print(f"[DB] Before: table={tbl_name}, column={column_name}, missing={missing_before}")
                            code_clean = code_example.strip()
                            code_lines = code_clean.splitlines()
                            filtered_lines = []
                            for line in code_lines:
                                if line.strip().startswith('df = pd.DataFrame') or line.strip().startswith('df=pd.DataFrame'):
                                    continue
                                filtered_lines.append(line)
                            safe_code = '\n'.join(filtered_lines)
                            exec_context = {'df': df_transformed, 'pd': pd, 'np': np, '__builtins__': __builtins__}
                            exec(safe_code, exec_context)
                            # Ensure df_transformed is updated if code reassigns df (e.g., with get_dummies)
                            df_transformed = exec_context.get('df', df_transformed)
                            if column_name in df_transformed.columns:
                                missing_after = df_transformed[column_name].isnull().sum()
                            else:
                                missing_after = 0
                            print(f"[DB] After: table={tbl_name}, column={column_name}, missing={missing_after}")
                            changes = {
                                'missing_before': int(missing_before),
                                'missing_after': int(missing_after),
                                'difference': int(missing_before - missing_after)
                            }
                            print(f"[DB] Success: table={tbl_name}, column={column_name}, changes={changes}")
                            execution_summary.append({
                                'id': transformation_id,
                                'table': tbl_name,
                                'column': column_name,
                                'status': 'success',
                                'message': f'Successfully transformed {column_name}',
                                'changes': changes
                            })
                            status_json["tables"][tbl_name][column_name] = "success"
                            successful_count += 1
                        except Exception as e:
                            print(f"[DB] Failed: table={tbl_name}, column={column_name}, error={str(e)}")
                            execution_summary.append({
                                'id': transformation_id,
                                'table': tbl_name,
                                'column': column_name,
                                'status': 'failed',
                                'message': f'Error: {str(e)[:100]}',
                                'changes': None,
                                'error_details': str(e)
                            })
                            status_json["tables"][tbl_name][column_name] = "failed"
                            failed_count += 1
                        transformation_id += 1
                    # Also mark columns in DataFrame but not in recommendations as skipped
                    for column_name in df_transformed.columns:
                        if column_name not in table_recs:
                            execution_summary.append({
                                'id': transformation_id,
                                'table': tbl_name,
                                'column': column_name,
                                'status': 'skipped',
                                'message': 'No recommendation for this column',
                                'changes': None
                            })
                            status_json["tables"][tbl_name][column_name] = "skipped"
                            skipped_count += 1
                            transformation_id += 1
                    final_shapes[tbl_name] = df_transformed.shape
                    transformed_tables[tbl_name] = df_transformed
                    all_execution_summary.extend(execution_summary)
                conn.close()
                # Save all tables to Excel
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                output_filename = f"{table_name}_transformed_all_{timestamp}.xlsx"
                output_file = data_transformations_dir / output_filename
                with ExcelWriter(output_file) as writer:
                    for tbl_name, df in transformed_tables.items():
                        df.to_excel(writer, sheet_name=tbl_name, index=False)
                # Save status JSON
                status_dir = project_root / "data" / "status"
                status_dir.mkdir(parents=True, exist_ok=True)
                status_file = status_dir / f"{db_name}_transformation_status.json"
                with open(status_file, "w") as sf:
                    json.dump(status_json, sf, indent=2)
                return convert_numpy_types({
                    'message': 'Successfully applied all transformations to all tables',
                    'summary': {
                        'total': len(all_execution_summary),
                        'successful': sum(1 for x in all_execution_summary if x['status'] == 'success'),
                        'failed': sum(1 for x in all_execution_summary if x['status'] == 'failed'),
                        'skipped': sum(1 for x in all_execution_summary if x['status'] == 'skipped')
                    },
                    'transformations': all_execution_summary,
                    'dataset_info': {
                        'original_shape': {k: list(v) for k,v in original_shapes.items()},
                        'final_shape': {k: list(v) for k,v in final_shapes.items()},
                        'working_file': str(output_file.relative_to(project_root)),
                        'status_file': str(status_file.relative_to(project_root))
                    }
                })
            else:
                raise HTTPException(status_code=400, detail=f"Unsupported file type: {dataset_file.suffix}")
        
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail={
                    'error': str(e),
                    'traceback': traceback.format_exc()
                }
            )
