"""
File helper utilities for dropdown formatting and sorting
"""
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Tuple


def get_file_age_hours(file_path: Path) -> float:
    """Get file age in hours"""
    try:
        mtime = file_path.stat().st_mtime
        file_time = datetime.fromtimestamp(mtime)
        age = datetime.now() - file_time
        return age.total_seconds() / 3600
    except:
        return 999999  # Very old if error


def format_file_option(file_name: str, file_path: Path = None, file_type: str = None) -> str:
    """
    Format file option with badges and type
    
    Args:
        file_name: Name of the file
        file_path: Optional Path object for age calculation
        file_type: Optional file type label (e.g., 'CSV', 'Database', 'JSON')
    
    Returns:
        Formatted string with badges and type
    """
    parts = []
    
    # Add file type badge if provided
    if file_type:
        type_badges = {
            'csv': '📊 CSV',
            'excel': '📗 Excel',
            'xlsx': '📗 Excel',
            'xls': '📗 Excel',
            'sqlite_db': '🗄️ Database',
            'db': '🗄️ Database',
            'json': '📄 JSON',
            'database_profile': '🗄️ DB Profile',
            'csv_profile': '📊 CSV Profile',
            'schema': '📐 Schema'
        }
        badge = type_badges.get(file_type.lower(), f'📄 {file_type.upper()}')
        parts.append(badge)
    
    # Add NEW badge for files created in last 24 hours
    if file_path and file_path.exists():
        age_hours = get_file_age_hours(file_path)
        if age_hours < 24:
            parts.append('🆕 NEW')
        elif age_hours < 72:  # 3 days
            parts.append('⭐ RECENT')
    
    # Add filename
    parts.append(file_name)
    
    return ' | '.join(parts)


def sort_files_by_date(files: List[Path], reverse: bool = True) -> List[Path]:
    """
    Sort files by modification time
    
    Args:
        files: List of Path objects
        reverse: If True, newest first (default)
    
    Returns:
        Sorted list of Path objects
    """
    def get_mtime(f):
        try:
            return f.stat().st_mtime
        except:
            return 0
    
    return sorted(files, key=get_mtime, reverse=reverse)


def detect_file_type(file_name: str, file_path: Path = None) -> str:
    """
    Detect file type from filename or content
    
    Args:
        file_name: Name of the file
        file_path: Optional Path for content inspection
    
    Returns:
        File type string
    """
    file_name_lower = file_name.lower()
    
    # Check by filename patterns
    if 'db_ydata_profile' in file_name_lower:
        return 'database_profile'
    elif 'db_schema' in file_name_lower:
        return 'schema'
    elif '_profile' in file_name_lower and file_name_lower.endswith('.json'):
        return 'csv_profile'
    elif file_name_lower.endswith('.csv'):
        return 'csv'
    elif file_name_lower.endswith(('.xlsx', '.xls')):
        return 'excel'
    elif file_name_lower.endswith('.db'):
        return 'sqlite_db'
    elif file_name_lower.endswith('.json'):
        return 'json'
    else:
        # Try to detect from path inspection
        ext = Path(file_name).suffix.lstrip('.')
        return ext if ext else 'unknown'


def format_file_list(files: List[Path], auto_detect_type: bool = True) -> Tuple[List[str], List[str]]:
    """
    Format and sort file list for dropdown display
    
    Args:
        files: List of Path objects
        auto_detect_type: Whether to auto-detect file types
    
    Returns:
        Tuple of (display_options, original_filenames)
    """
    # Sort files by date (newest first)
    sorted_files = sort_files_by_date(files, reverse=True)
    
    display_options = []
    original_filenames = []
    
    for idx, file_path in enumerate(sorted_files):
        file_name = file_path.name
        
        # Detect file type
        file_type = detect_file_type(file_name, file_path) if auto_detect_type else None
        
        # Build formatted option
        parts = []
        
        # Add file type badge
        if file_type:
            type_badges = {
                'csv': '📊 CSV',
                'excel': '📗 Excel',
                'xlsx': '📗 Excel',
                'xls': '📗 Excel',
                'sqlite_db': '🗄️ Database',
                'db': '🗄️ Database',
                'json': '📄 JSON',
                'database_profile': '🗄️ DB Profile',
                'csv_profile': '📊 CSV Profile',
                'schema': '📐 Schema'
            }
            badge = type_badges.get(file_type.lower(), f'📄 {file_type.upper()}')
            parts.append(badge)
        
        # Add NEW badge ONLY for the first file (newest)
        if idx == 0 and len(sorted_files) > 1:
            parts.append('🆕 NEW')
        
        # Add filename
        parts.append(file_name)
        
        formatted = ' | '.join(parts)
        
        display_options.append(formatted)
        original_filenames.append(file_name)
    
    return display_options, original_filenames


def extract_filename_from_option(option: str) -> str:
    """
    Extract original filename from formatted option string
    
    Args:
        option: Formatted option string (e.g., "📊 CSV | 🆕 NEW | myfile.csv")
    
    Returns:
        Original filename
    """
    # The filename is always the last part after the last |
    parts = option.split(' | ')
    return parts[-1].strip()
