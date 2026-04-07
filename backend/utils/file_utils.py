"""
File handling utilities
"""
import pandas as pd
from pathlib import Path
from typing import Optional
from fastapi import HTTPException


def load_dataset_from_file(dataset_name: str, data_root: Path, limit: Optional[int] = None) -> pd.DataFrame:
    """
    Load a dataset from the data folder.
    Tries transformations first (latest), then uploads.
    Supports CSV, Excel, and SQLite DB files.
    
    Args:
        dataset_name: Name of the dataset (with or without extension)
        data_root: Root path to data directory
        limit: Optional row limit
        
    Returns:
        pandas DataFrame
        
    Raises:
        HTTPException: If dataset not found or cannot be read
    """
    transformations_dir = data_root / "transformations"
    uploads_dir = data_root / "uploads"
    
    # Check if dataset_name already has an extension
    dataset_path = Path(dataset_name)
    has_extension = dataset_path.suffix.lower() in ['.csv', '.xlsx', '.xls', '.db']
    
    file_path = None
    
    if has_extension:
        # Search for exact match
        for directory in [transformations_dir, uploads_dir]:
            potential_path = directory / dataset_name
            if potential_path.exists():
                file_path = potential_path
                break
    else:
        # Try with different extensions
        for directory in [transformations_dir, uploads_dir]:
            for ext in ['.csv', '.xlsx', '.xls', '.db']:
                potential_path = directory / f"{dataset_name}{ext}"
                if potential_path.exists():
                    file_path = potential_path
                    break
            if file_path:
                break
    
    if not file_path:
        raise HTTPException(
            status_code=404,
            detail=f"Dataset '{dataset_name}' not found in data/transformations or data/uploads"
        )
    
    # Read file based on format
    suffix = file_path.suffix.lower()
    
    try:
        if suffix == '.csv':
            df = pd.read_csv(file_path, nrows=limit) if limit else pd.read_csv(file_path)
        elif suffix in ['.xlsx', '.xls']:
            df = pd.read_excel(file_path, sheet_name=0, nrows=limit) if limit else pd.read_excel(file_path, sheet_name=0)
        elif suffix == '.db':
            import sqlite3
            conn = sqlite3.connect(str(file_path))
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' LIMIT 1")
            result = cursor.fetchone()
            if not result:
                conn.close()
                raise HTTPException(
                    status_code=404,
                    detail=f"No tables found in database file '{dataset_name}'"
                )
            table_name = result[0]
            query = f'SELECT * FROM "{table_name}"'
            if limit:
                query += f" LIMIT {limit}"
            df = pd.read_sql_query(query, conn)
            conn.close()
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file format: {suffix}"
            )
        
        return df
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error reading dataset '{dataset_name}': {str(e)}"
        )


def save_dataset_to_file(
    df: pd.DataFrame,
    dataset_name: str,
    data_root: Path,
    version: Optional[str] = None,
    folder: str = "transformations"
) -> Path:
    """
    Save a DataFrame to file with versioning support.
    
    Args:
        df: DataFrame to save
        dataset_name: Base name for the dataset
        data_root: Root path to data directory
        version: Optional version string
        folder: Target folder ("transformations", "uploads")
        
    Returns:
        Path to saved file
    """
    target_dir = data_root / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    
    # Get original file extension
    uploads_dir = data_root / "uploads"
    
    file_ext = '.csv'  # Default
    for ext in ['.csv', '.xlsx', '.xls']:
        if (uploads_dir / f"{dataset_name}{ext}").exists():
            file_ext = ext
            break
    
    # Create filename with optional version
    filename = f"{dataset_name}_{version}{file_ext}" if version else f"{dataset_name}{file_ext}"
    file_path = target_dir / filename
    
    # Save based on format
    if file_ext == '.csv':
        df.to_csv(file_path, index=False)
    elif file_ext in ['.xlsx', '.xls']:
        df.to_excel(file_path, index=False, engine='openpyxl')
    
    return file_path
