"""
Code Validator Agent - Multi-Agent RAG System
Validates Python transformation code for syntax, execution safety, and data compatibility.
Performs dry-run testing without executing on real data.
"""

import ast
import sys
import io
import traceback
import pandas as pd
import numpy as np
from typing import Dict, Any, List, Tuple
import re
import logging
from datetime import datetime
from pathlib import Path

# Setup logging
log_dir = Path(__file__).resolve().parent.parent.parent / "logs"
log_dir.mkdir(exist_ok=True)
log_file = log_dir / f"code_validator_{datetime.now().strftime('%Y%m%d')}.log"

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


class CodeValidatorAgent:
    """
    Agent responsible for validating transformation code.
    
    Validation Levels:
    1. Syntax Check - AST parsing
    2. Dry-run Test - Execute on sample data
    3. Safety Check - Detect dangerous operations
    4. Data Compatibility - Check type operations
    """
    
    def __init__(self):
        self.validation_cache = {}
        logger.info("🔍 Code Validator Agent initialized")
    
    def validate_code(
        self, 
        code: str, 
        column_name: str,
        column_metadata: Dict[str, Any],
        validation_level: str = "dry_run"  # "syntax", "dry_run", "full"
    ) -> Dict[str, Any]:
        """
        Validate transformation code with multiple checks.
        
        Args:
            code: Python code to validate
            column_name: Name of column being transformed
            column_metadata: Metadata about the column (dtype, missing_count, etc.)
            validation_level: Level of validation ("syntax", "dry_run", "full")
        
        Returns:
            Dictionary with validation results:
            {
                "valid": bool,
                "errors": List[str],
                "warnings": List[str],
                "safe_to_execute": bool,
                "estimated_impact": Dict,
                "validation_details": Dict
            }
        """
        logger.info(f"🔍 Validating code for column: {column_name}")
        
        result = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "safe_to_execute": True,
            "estimated_impact": {},
            "validation_details": {}
        }
        
        # 1. Syntax Check
        syntax_result = self._check_syntax(code)
        if not syntax_result["valid"]:
            result["valid"] = False
            result["errors"].extend(syntax_result["errors"])
            result["safe_to_execute"] = False
            logger.warning(f"❌ Syntax check failed for {column_name}")
            return result
        
        logger.info(f"✅ Syntax check passed for {column_name}")
        
        # 2. Safety Check
        safety_result = self._check_safety(code)
        if not safety_result["safe"]:
            result["warnings"].extend(safety_result["warnings"])
            if safety_result["dangerous"]:
                result["safe_to_execute"] = False
                result["errors"].append("Code contains dangerous operations")
                logger.error(f"🚨 Dangerous operations detected in {column_name}")
                return result
        
        logger.info(f"✅ Safety check passed for {column_name}")
        
        # 3. Dry-run Test (if requested)
        if validation_level in ["dry_run", "full"]:
            dryrun_result = self._dry_run_test(code, column_name, column_metadata)
            if not dryrun_result["success"]:
                result["valid"] = False
                result["errors"].extend(dryrun_result["errors"])
                result["safe_to_execute"] = False
                logger.warning(f"❌ Dry-run test failed for {column_name}")
            else:
                result["estimated_impact"] = dryrun_result["impact"]
                logger.info(f"✅ Dry-run test passed for {column_name}")
        
        # 4. Data Compatibility Check
        compatibility_result = self._check_data_compatibility(code, column_metadata)
        if not compatibility_result["compatible"]:
            result["warnings"].extend(compatibility_result["warnings"])
        
        result["validation_details"] = {
            "syntax_check": syntax_result,
            "safety_check": safety_result,
            "compatibility_check": compatibility_result
        }
        
        logger.info(f"🎯 Validation complete for {column_name}: {'PASS' if result['valid'] else 'FAIL'}")
        return result
    
    def _check_syntax(self, code: str) -> Dict[str, Any]:
        """Check Python syntax using AST parsing."""
        try:
            # Clean code
            code = code.strip()
            if not code:
                return {"valid": False, "errors": ["Empty code"]}
            
            # Try to parse as AST
            ast.parse(code)
            return {"valid": True, "errors": []}
        
        except SyntaxError as e:
            return {
                "valid": False,
                "errors": [f"Syntax Error at line {e.lineno}: {e.msg}"]
            }
        except Exception as e:
            return {
                "valid": False,
                "errors": [f"Parsing Error: {str(e)}"]
            }
    
    def _check_safety(self, code: str) -> Dict[str, Any]:
        """Check for dangerous operations."""
        dangerous_patterns = [
            (r'\beval\(', "eval() is dangerous"),
            (r'\bexec\(', "exec() is dangerous"),
            (r'\b__import__\(', "__import__() is dangerous"),
            (r'\bos\.system\(', "os.system() is dangerous"),
            (r'\bsubprocess\.call\(', "subprocess.call() should be reviewed"),
            (r'\bopen\(.*[\'"]w[\'\"]', "File write operations detected"),
            (r'\bdel\s+df\b', "Deleting entire dataframe is dangerous"),
        ]
        
        warnings = []
        dangerous = False
        
        for pattern, message in dangerous_patterns:
            if re.search(pattern, code):
                warnings.append(message)
                if 'dangerous' in message:
                    dangerous = True
        
        # Check for allowed operations
        allowed_operations = [
            'df[', 'df.loc[', 'df.iloc[', 'df.drop(',
            'astype(', 'fillna(', 'replace(', 'apply(',
            'pd.to_datetime(', 'np.', 'median(', 'mean(',
        ]
        
        return {
            "safe": not dangerous,
            "dangerous": dangerous,
            "warnings": warnings
        }
    
    def _dry_run_test(
        self, 
        code: str, 
        column_name: str, 
        column_metadata: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute code on sample data to test functionality.
        Creates a safe sandbox DataFrame similar to real data.
        """
        try:
            # Create sample DataFrame based on metadata
            sample_df = self._create_sample_dataframe(column_name, column_metadata)
            
            # Capture stdout/stderr
            old_stdout = sys.stdout
            old_stderr = sys.stderr
            sys.stdout = io.StringIO()
            sys.stderr = io.StringIO()
            
            # Create execution namespace
            namespace = {
                'df': sample_df.copy(),
                'pd': pd,
                'np': np,
                'sys': sys,
                'subprocess': None,  # Disable subprocess
            }
            
            # Execute code
            exec(code, namespace)
            
            # Restore stdout/stderr
            stdout_output = sys.stdout.getvalue()
            stderr_output = sys.stderr.getvalue()
            sys.stdout = old_stdout
            sys.stderr = old_stderr
            
            # Check if df was modified
            modified_df = namespace.get('df')
            if modified_df is None:
                return {
                    "success": False,
                    "errors": ["Code did not preserve df variable"]
                }
            
            # Analyze impact
            impact = self._analyze_impact(sample_df, modified_df, column_name)
            
            return {
                "success": True,
                "errors": [],
                "impact": impact,
                "stdout": stdout_output,
                "stderr": stderr_output
            }
        
        except Exception as e:
            return {
                "success": False,
                "errors": [f"Execution Error: {str(e)}", traceback.format_exc()],
                "impact": {}
            }
    
    def _create_sample_dataframe(
        self, 
        column_name: str, 
        column_metadata: Dict[str, Any]
    ) -> pd.DataFrame:
        """Create a sample DataFrame for testing with ACTUAL unique values from metadata."""
        dtype = column_metadata.get('dtype', 'object')
        missing_pct = column_metadata.get('missing_percentage', 0)
        unique_count = column_metadata.get('unique_count', 10)
        
        sample_size = 100
        
        # Generate sample data based on type
        if dtype in ['int64', 'int32', 'int']:
            stats = column_metadata.get('statistics', {})
            min_val = int(stats.get('min', 0))
            max_val = int(stats.get('max', 100))
            data = np.random.randint(min_val, max_val, sample_size)
        
        elif dtype in ['float64', 'float32', 'float']:
            stats = column_metadata.get('statistics', {})
            min_val = float(stats.get('min', 0))
            max_val = float(stats.get('max', 100))
            data = np.random.uniform(min_val, max_val, sample_size)
        
        elif dtype == 'object':
            # Categorical data - MUST use actual unique values from metadata
            # Try multiple metadata fields that might contain unique values
            categories = None
            
            # Priority 1: top_values (frequency map)
            top_values = column_metadata.get('top_values', {})
            if top_values and isinstance(top_values, dict) and len(top_values) > 0:
                categories = list(top_values.keys())
                logger.info(f"✅ Using top_values for {column_name}: {categories}")
            
            # Priority 2: sample_values (actual sample from data)
            if not categories:
                sample_values = column_metadata.get('sample_values', [])
                if sample_values and len(sample_values) > 0:
                    categories = list(set(sample_values))  # Remove duplicates
                    logger.info(f"✅ Using sample_values for {column_name}: {categories}")
            
            # Priority 3: most_frequent_values (from analysis)
            if not categories:
                most_frequent = column_metadata.get('most_frequent_values', [])
                if most_frequent and len(most_frequent) > 0:
                    categories = most_frequent
                    logger.info(f"✅ Using most_frequent_values for {column_name}: {categories}")
            
            # Priority 4: unique_values list (only if it's actually a list, not a count)
            if not categories:
                unique_vals = column_metadata.get('unique_values', [])
                # Check if it's actually a list (old format) vs integer count (new format)
                if isinstance(unique_vals, list) and len(unique_vals) > 0:
                    categories = list(unique_vals)[:min(20, len(unique_vals))]  # Limit to 20 for sanity
                    logger.info(f"✅ Using unique_values for {column_name}: {categories}")
            
            # FALLBACK ONLY: Generate safe dummy values matching the description
            if not categories:
                # Last resort - generate based on what we know
                col_desc = column_metadata.get('description', '').lower()
                
                if any(word in col_desc for word in ['gender', 'sex', 'male', 'female']):
                    categories = ['M', 'F', 'Unknown']
                elif any(word in col_desc for word in ['port', 'embark', 'location']):
                    categories = ['S', 'C', 'Q', 'Unknown']
                elif any(word in col_desc for word in ['cabin']):
                    categories = ['A1', 'B2', 'C3', 'Unknown']
                elif unique_count and unique_count <= 10:
                    # For small cardinality, create sensible categories
                    categories = [f'category_{i}' for i in range(min(unique_count, 5))]
                else:
                    # For high cardinality, use safe dummy values
                    categories = [f'value_{i}' for i in range(min(20, unique_count or 10))]
                
                logger.warning(f"⚠️  No unique values in metadata for {column_name}, using fallback: {categories}")
            
            # Now create data from categories
            data = np.random.choice(categories, sample_size)
        
        elif dtype == 'datetime64[ns]':
            data = pd.date_range('2020-01-01', periods=sample_size, freq='D')
        
        else:
            data = [f"sample_{i}" for i in range(sample_size)]
        
        # Add missing values
        if missing_pct > 0:
            missing_count = int(sample_size * missing_pct / 100)
            missing_indices = np.random.choice(sample_size, missing_count, replace=False)
            data = list(data)
            for idx in missing_indices:
                data[idx] = np.nan
        
        # Create DataFrame
        df = pd.DataFrame({column_name: data})
        
        # Add a few other columns for context
        df['id'] = range(sample_size)
        df['dummy'] = 'test'
        
        return df
    
    def _analyze_impact(
        self, 
        original_df: pd.DataFrame, 
        modified_df: pd.DataFrame, 
        column_name: str
    ) -> Dict[str, Any]:
        """Analyze the impact of the transformation."""
        impact = {}
        
        try:
            # Check if column still exists
            if column_name not in modified_df.columns:
                impact['column_dropped'] = True
                return impact
            
            impact['column_dropped'] = False
            
            # Check dtype change
            orig_dtype = original_df[column_name].dtype
            new_dtype = modified_df[column_name].dtype
            impact['dtype_changed'] = str(orig_dtype) != str(new_dtype)
            impact['original_dtype'] = str(orig_dtype)
            impact['new_dtype'] = str(new_dtype)
            
            # Check missing values change
            orig_missing = original_df[column_name].isna().sum()
            new_missing = modified_df[column_name].isna().sum()
            impact['missing_values_before'] = int(orig_missing)
            impact['missing_values_after'] = int(new_missing)
            impact['missing_reduced'] = orig_missing > new_missing
            
            # Check value changes
            if len(original_df) == len(modified_df):
                changes = (original_df[column_name] != modified_df[column_name]).sum()
                impact['values_changed'] = int(changes)
                impact['change_percentage'] = float(changes / len(original_df) * 100)
            
            # Check data loss
            impact['rows_dropped'] = len(original_df) - len(modified_df)
            
        except Exception as e:
            impact['analysis_error'] = str(e)
        
        return impact
    
    def _check_data_compatibility(
        self, 
        code: str, 
        column_metadata: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Check if code operations are compatible with data type."""
        warnings = []
        compatible = True
        
        dtype = column_metadata.get('dtype', 'object')
        missing_pct = column_metadata.get('missing_percentage', 0)
        
        # Check for type conversion issues
        if missing_pct > 0:
            if '.astype(int)' in code and 'fillna' not in code:
                warnings.append(
                    f"Warning: Converting to int with {missing_pct:.1f}% missing values. "
                    "Fill NaN values first or use Int64 (nullable integer)."
                )
            
            if '.astype(float)' in code and dtype == 'object':
                warnings.append(
                    "Warning: Converting object to float with missing values. "
                    "Ensure non-numeric values are handled."
                )
        
        # Check for string operations on numeric columns
        if dtype in ['int64', 'float64']:
            if '.str.' in code:
                warnings.append(
                    f"Warning: String operations on numeric dtype ({dtype}). "
                    "Convert to string first."
                )
        
        # Check for numeric operations on string columns
        if dtype == 'object':
            numeric_ops = ['+', '-', '*', '/', 'mean(', 'median(', 'sum(']
            for op in numeric_ops:
                if op in code and 'astype' not in code:
                    warnings.append(
                        f"Warning: Numeric operation '{op}' on object dtype. "
                        "Convert to numeric first."
                    )
                    break
        
        return {
            "compatible": compatible,
            "warnings": warnings
        }
    
    def validate_batch(
        self, 
        recommendations: Dict[str, Dict], 
        metadata_columns: Dict[str, Dict]
    ) -> Dict[str, Dict]:
        """
        Validate multiple code examples in batch.
        
        Args:
            recommendations: Dict of {column: {code_example, ...}}
            metadata_columns: Dict of {column: metadata}
        
        Returns:
            Dict of {column: validation_result}
        """
        logger.info(f"🔍 Batch validation starting for {len(recommendations)} columns")
        
        results = {}
        for column_name, rec_data in recommendations.items():
            code = rec_data.get('code_example', '')
            column_meta = metadata_columns.get(column_name, {})
            
            if not code or code.strip() == '':
                results[column_name] = {
                    "valid": False,
                    "errors": ["No code example provided"],
                    "safe_to_execute": False
                }
                continue
            
            validation = self.validate_code(code, column_name, column_meta, "dry_run")
            results[column_name] = validation
        
        # Summary statistics
        total = len(results)
        valid = sum(1 for r in results.values() if r['valid'])
        logger.info(f"✅ Batch validation complete: {valid}/{total} passed")
        
        return results


# Singleton instance
_validator_instance = None

def get_validator() -> CodeValidatorAgent:
    """Get singleton validator instance."""
    global _validator_instance
    if _validator_instance is None:
        _validator_instance = CodeValidatorAgent()
    return _validator_instance
