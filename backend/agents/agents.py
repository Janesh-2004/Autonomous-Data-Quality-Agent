import pandas as pd
from typing import Dict, Any, Optional, List
import os
import json
from .tools import DatabaseTools
from ydata_profiling import ProfileReport
from pathlib import Path
from openai import AzureOpenAI
from dotenv import load_dotenv
from datetime import datetime
# Load environment variables
load_dotenv()


class DataProfiler:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.db_tools = DatabaseTools(db_path)
    
    def generate_profile_report(self, table_name: str, minimal: bool = False, explorative: bool = True, limit: Optional[int] = None) -> Dict[str, Any]:
        try:
            df = self.db_tools.get_dataframe(table_name, limit=limit)
            if df.empty:
                return {"success": False, "error": f"Table '{table_name}' is empty or doesn't exist"}
            
            profile = ProfileReport(df, title=f"Data Profile: {table_name}", minimal=minimal, explorative=explorative,
                samples={"head": 10, "tail": 10},
                correlations={"auto": {"calculate": explorative}, "pearson": {"calculate": explorative}, "spearman": {"calculate": explorative}, "kendall": {"calculate": False}, "phi_k": {"calculate": False}, "cramers": {"calculate": False}},
                interactions={"continuous": explorative, "targets": []},
                missing_diagrams={"bar": True, "matrix": True, "heatmap": True})
            
            html_report = profile.to_html()
            stats = {"table_name": table_name, "total_rows": len(df), "total_columns": len(df.columns), "memory_size": df.memory_usage(deep=True).sum(), "missing_cells": df.isnull().sum().sum(), "duplicate_rows": df.duplicated().sum(), "column_types": df.dtypes.value_counts().to_dict()}
            return {"success": True, "table_name": table_name, "html_report": html_report, "statistics": stats, "report_type": "minimal" if minimal else "full"}
        except Exception as e:
            import traceback
            return {"success": False, "error": str(e), "traceback": traceback.format_exc()}
    
    def save_report_to_file(self, table_name: str, output_path: str = None, minimal: bool = False) -> Dict[str, Any]:
        try:
            result = self.generate_profile_report(table_name, minimal=minimal)
            if not result["success"]:
                return result
            if output_path is None:
                output_dir = Path("reports")
                output_dir.mkdir(exist_ok=True)
                output_path = output_dir / f"{table_name}_profile.html"
            else:
                output_path = Path(output_path)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result["html_report"])
            
            return {"success": True, "file_path": str(output_path), "statistics": result["statistics"]}
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def save_profiling_json(self, table_name: str, minimal: bool = False, explorative: bool = True, limit: Optional[int] = None) -> Dict[str, Any]:
        """
        Generate comprehensive profiling report and save as JSON to project root's report_results directory
        
        Args:
            table_name: Name of the table to profile
            minimal: Generate minimal report (faster)
            explorative: Include explorative analysis
            limit: Optional limit on rows analyzed
            
        Returns:
            Dictionary with success status and file path
        """
        try:
            # Get the dataframe
            df = self.db_tools.get_dataframe(table_name, limit=limit)
            if df.empty:
                return {"success": False, "error": f"Table '{table_name}' is empty"}
            
            # Get project root directory
            current_file = Path(__file__).resolve()
            backend_dir = current_file.parent.parent
            project_root = backend_dir.parent
            report_results_dir = project_root / "report_results"
            report_results_dir.mkdir(exist_ok=True, parents=True)
            
            # Create timestamp for metadata and filename
            analysis_timestamp = datetime.now().isoformat()
            file_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            
            # Build comprehensive profiling data structure
            profiling_data = self._build_comprehensive_profile(df, table_name, analysis_timestamp, minimal)
            
            # Generate filename with timestamp and dataset name
            filename = f"{table_name}_profile_{file_timestamp}.json"
            file_path = report_results_dir / filename
            
            # Save the JSON file
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(profiling_data, f, indent=2, ensure_ascii=False)
            
            return {
                "success": True,
                "file_path": str(file_path),
                "filename": filename,
                "directory": str(report_results_dir),
                "statistics": profiling_data.get("dataset_overview", {})
            }
        except Exception as e:
            import traceback
            return {
                "success": False,
                "error": str(e),
                "traceback": traceback.format_exc()
            }
    
    def _build_comprehensive_profile(self, df: pd.DataFrame, table_name: str, timestamp: str, minimal: bool = False) -> Dict[str, Any]:
        """
        Build comprehensive profiling data structure with detailed column statistics.
        Follows standardized format matching reference JSON structure.
        
        Args:
            df: DataFrame to profile
            table_name: Name of the table
            timestamp: Analysis timestamp
            minimal: Whether to use minimal mode
            
        Returns:
            Comprehensive profiling dictionary in standardized format
        """
        # Calculate basic dataset metrics
        total_rows = len(df)
        total_columns = len(df.columns)
        total_cells = total_rows * total_columns
        missing_cells = int(df.isnull().sum().sum())
        missing_percentage = round((missing_cells / total_cells * 100) if total_cells > 0 else 0, 2)
        duplicate_rows = int(df.duplicated().sum())
        duplicate_percentage = round((duplicate_rows / total_rows * 100) if total_rows > 0 else 0, 2)
        
        # Count complete rows (rows with no missing values)
        complete_rows = int((~df.isnull().any(axis=1)).sum())
        complete_rows_percentage = round((complete_rows / total_rows * 100) if total_rows > 0 else 0, 2)
        
        # Calculate memory usage
        memory_bytes = int(df.memory_usage(deep=True).sum())
        memory_mb = round(memory_bytes / (1024 * 1024), 2)
        
        # Analyze column types
        column_type_counts = self._count_column_types(df)
        
        # Build main profiling data in STANDARDIZED FORMAT
        profiling_data = {
            "metadata_info": {
                "timestamp": timestamp,
                "table_name": table_name,
                "report_type": "minimal" if minimal else "full",
                "generated_by": "Comprehensive Profiler",
                "description": "Complete dataset profiling metadata with all statistics",
                "version": "2.0"
            },
            "dataset_overview": {
                "name": table_name,
                "rows": total_rows,
                "columns": total_columns,
                "memory_usage_bytes": memory_bytes,
                "memory_usage_mb": memory_mb,
                "column_names": list(df.columns)
            },
            "data_quality": {
                "total_cells": total_cells,
                "missing_cells": missing_cells,
                "missing_percentage": missing_percentage,
                "duplicate_rows": duplicate_rows,
                "duplicate_percentage": duplicate_percentage,
                "complete_rows": complete_rows,
                "complete_rows_percentage": complete_rows_percentage
            },
            "column_types": column_type_counts,
            "columns": {}
        }
        
        # Add detailed statistics for each column
        for col_name in df.columns:
            column_data = self._analyze_column(df, col_name)
            profiling_data["columns"][col_name] = column_data
        
        return profiling_data
    
    def _count_column_types(self, df: pd.DataFrame) -> Dict[str, int]:
        """Count the number of each column type"""
        numeric_cols = len(df.select_dtypes(include=['number']).columns)
        categorical_cols = len(df.select_dtypes(include=['object']).columns)
        datetime_cols = len(df.select_dtypes(include=['datetime']).columns)
        boolean_cols = len(df.select_dtypes(include=['bool']).columns)
        
        return {
            "numeric": numeric_cols,
            "categorical": categorical_cols,
            "datetime": datetime_cols,
            "boolean": boolean_cols
        }
    
    def _analyze_column(self, df: pd.DataFrame, col_name: str) -> Dict[str, Any]:
        """
        Analyze a single column and return detailed statistics
        
        Args:
            df: DataFrame
            col_name: Column name to analyze
            
        Returns:
            Dictionary with column statistics
        """
        col = df[col_name]
        col_type = str(col.dtype)
        total_count = len(col)
        missing_count = int(col.isnull().sum())
        missing_pct = round((missing_count / total_count * 100) if total_count > 0 else 0, 2)
        unique_count = int(col.nunique())
        unique_pct = round((unique_count / total_count * 100) if total_count > 0 else 0, 2)
        
        column_data = {
            "name": col_name,
            "type": col_type,
            "count": total_count,
            "missing": missing_count,
            "missing_pct": missing_pct,
            "unique_values": unique_count,
            "unique_pct": unique_pct
        }
        
        # Add statistics based on column type
        if pd.api.types.is_numeric_dtype(col):
            column_data["statistics"] = self._get_numeric_statistics(col)
            column_data["zeros_count"] = int((col == 0).sum())
            column_data["zeros_pct"] = round((column_data["zeros_count"] / total_count * 100) if total_count > 0 else 0, 2)
            column_data["negative_count"] = int((col < 0).sum())
            column_data["positive_count"] = int((col > 0).sum())
        
        elif pd.api.types.is_object_dtype(col) or pd.api.types.is_categorical_dtype(col):
            column_data["statistics"] = self._get_categorical_statistics(col)
            # Get value counts with proper JSON serialization
            value_counts = col.value_counts()
            
            # Convert value_counts to JSON-serializable dict
            value_counts_dict = {}
            for key, value in value_counts.head(10).items():
                value_counts_dict[str(key)] = int(value)
            column_data["value_counts"] = value_counts_dict
            
            column_data["mode"] = str(col.mode()[0]) if len(col.mode()) > 0 else None
            
            # Add top_values as a dict for code validation/generation (CRITICAL for LLM code generation)
            top_values_dict = {}
            for key, value in value_counts.head(20).items():
                top_values_dict[str(key)] = int(value)
            column_data["top_values"] = top_values_dict
        
        # Add sample values
        non_null_sample = col.dropna().unique()[:10].tolist()
        column_data["sample_values"] = [float(v) if isinstance(v, (int, float)) else str(v) for v in non_null_sample]
        
        return column_data
    
    def _get_numeric_statistics(self, col: pd.Series) -> Dict[str, Any]:
        """Get detailed statistics for a numeric column"""
        col_clean = col.dropna()
        
        if len(col_clean) == 0:
            return {}
        
        try:
            from scipy import stats
            skewness = float(stats.skew(col_clean))
            kurtosis = float(stats.kurtosis(col_clean))
        except:
            skewness = None
            kurtosis = None
        
        stats_dict = {
            "mean": round(float(col_clean.mean()), 4) if len(col_clean) > 0 else None,
            "median": round(float(col_clean.median()), 4) if len(col_clean) > 0 else None,
            "std": round(float(col_clean.std()), 4) if len(col_clean) > 0 else None,
            "variance": round(float(col_clean.var()), 4) if len(col_clean) > 0 else None,
            "min": float(col_clean.min()),
            "max": float(col_clean.max()),
            "q25": round(float(col_clean.quantile(0.25)), 4),
            "q50": round(float(col_clean.quantile(0.50)), 4),
            "q75": round(float(col_clean.quantile(0.75)), 4),
            "range": round(float(col_clean.max() - col_clean.min()), 4),
            "iqr": round(float(col_clean.quantile(0.75) - col_clean.quantile(0.25)), 4),
            "skewness": round(skewness, 4) if skewness is not None else None,
            "kurtosis": round(kurtosis, 4) if kurtosis is not None else None
        }
        
        return stats_dict
    
    def _get_categorical_statistics(self, col: pd.Series) -> Dict[str, Any]:
        """Get detailed statistics for a categorical column"""
        col_clean = col.dropna()
        
        if len(col_clean) == 0:
            return {}
        
        value_counts = col_clean.value_counts()
        
        # Convert frequency dict to ensure JSON serializable keys and values
        frequency_dict = {}
        for key, value in value_counts.head(10).items():
            # Convert key to string to ensure JSON serialization
            key_str = str(key)
            # Convert value to int to ensure JSON serialization
            value_int = int(value)
            frequency_dict[key_str] = value_int
        
        stats_dict = {
            "unique_count": int(col.nunique()),
            "top_value": str(value_counts.index[0]) if len(value_counts) > 0 else None,
            "top_value_frequency": int(value_counts.iloc[0]) if len(value_counts) > 0 else 0,
            "top_value_percentage": round((value_counts.iloc[0] / len(col_clean) * 100) if len(value_counts) > 0 else 0, 2),
            "frequency": frequency_dict
        }
        
        return stats_dict
    
    def get_quick_summary(self, table_name: str, limit: int = None) -> Dict[str, Any]:
        """
        Get comprehensive summary statistics for the entire dataset
        
        Args:
            table_name: Name of the table
            limit: Optional limit (None = analyze entire dataset)
        """
        try:
            # Get FULL dataset (no limit by default)
            df = self.db_tools.get_dataframe(table_name, limit=limit)
            if df.empty:
                return {"success": False, "error": "Table is empty"}
            
            summary = {
                "success": True,
                "table_name": table_name,
                "rows": len(df),
                "columns": len(df.columns),
                "missing_cells": int(df.isnull().sum().sum()),
                "missing_percentage": round(df.isnull().sum().sum() / df.size * 100, 2),
                "duplicates": int(df.duplicated().sum()),
                "duplicate_percentage": round(df.duplicated().sum() / len(df) * 100, 2),
                "memory_usage_mb": round(df.memory_usage(deep=True).sum() / 1024 / 1024, 2),
                "numeric_columns": len(df.select_dtypes(include=['number']).columns),
                "categorical_columns": len(df.select_dtypes(include=['object']).columns),
                "datetime_columns": len(df.select_dtypes(include=['datetime']).columns),
                "analyzed_full_dataset": limit is None
            }
            return summary
        except Exception as e:
            return {"success": False, "error": str(e)}


class AIAnalyzer:
    """
    AI-powered analyzer that uses Azure OpenAI to detect anomalies,
    classify data quality issues, and provide recommendations
    """
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.db_tools = DatabaseTools(db_path)
        
        # Get Azure OpenAI configuration from environment
        api_key = os.getenv("AZURE_OPENAI_KEY")
        api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-01-preview")
        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
        deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT")
        
        # Validate configuration
        if not api_key:
            raise ValueError("AZURE_OPENAI_KEY environment variable is not set")
        if not endpoint:
            raise ValueError("AZURE_OPENAI_ENDPOINT environment variable is not set")
        if not deployment:
            raise ValueError("AZURE_OPENAI_DEPLOYMENT environment variable is not set")
        
        # Log configuration (without sensitive data)
        print(f"[AIAnalyzer] Initializing Azure OpenAI client")
        print(f"[AIAnalyzer] Endpoint: {endpoint}")
        print(f"[AIAnalyzer] Deployment: {deployment}")
        print(f"[AIAnalyzer] API Version: {api_version}")
        
        # Initialize Azure OpenAI client
        try:
            self.client = AzureOpenAI(
                api_key=api_key,
                api_version=api_version,
                azure_endpoint=endpoint
            )
            self.deployment = deployment
            self.temperature = float(os.getenv("AGENT_TEMPERATURE", "0"))
            print(f"[AIAnalyzer] Azure OpenAI client initialized successfully")
        except Exception as e:
            print(f"[AIAnalyzer] ERROR: Failed to initialize Azure OpenAI client: {e}")
            raise ValueError(f"Failed to initialize Azure OpenAI client: {e}")
    
    def analyze_data_quality(self, table_name: str, profiling_stats: Dict[str, Any], sample_size: int = None) -> Dict[str, Any]:
        """
        Analyze data quality using AI to detect anomalies and issues on FULL DATASET
        
        Args:
            table_name: Name of the table to analyze
            profiling_stats: Statistics from ydata-profiling (full dataset)
            sample_size: Number of rows to sample for detailed inspection (None = full dataset)
            
        Returns:
            Dictionary with anomalies, quality issues, and recommendations with expected improvements
        """
        try:
            # Get FULL dataset for analysis (no limit by default)
            df = self.db_tools.get_dataframe(table_name, limit=sample_size)
            if df.empty:
                return {"success": False, "error": "Table is empty"}
            
            total_rows = len(df)
            
            # Prepare data summary for AI (includes full dataset statistics)
            data_summary = self._prepare_data_summary(df, profiling_stats)
            
            # Detect anomalies using AI
            anomalies = self._detect_anomalies(data_summary, df)
            
            # Classify data quality issues
            quality_issues = self._classify_quality_issues(data_summary, profiling_stats)
            
            # Generate recommendations WITH expected quality improvements
            recommendations = self._generate_recommendations_with_improvements(
                anomalies, quality_issues, data_summary, profiling_stats
            )
            
            # Calculate overall quality score
            quality_score = self._calculate_quality_score(profiling_stats, anomalies, quality_issues)
            
            return {
                "success": True,
                "table_name": table_name,
                "total_rows_analyzed": total_rows,
                "full_dataset_analysis": sample_size is None,
                "quality_score": quality_score,
                "anomalies": anomalies,
                "quality_issues": quality_issues,
                "recommendations": recommendations,
                "analysis_timestamp": pd.Timestamp.now().isoformat()
            }
            
        except Exception as e:
            import traceback
            return {
                "success": False,
                "error": str(e),
                "traceback": traceback.format_exc()
            }
            
            # Detect anomalies using AI
            anomalies = self._detect_anomalies(data_summary, df)
            
            # Classify data quality issues
            quality_issues = self._classify_quality_issues(data_summary, profiling_stats)
            
            # Generate recommendations
            recommendations = self._generate_recommendations(anomalies, quality_issues, data_summary)
            
            # Calculate overall quality score
            quality_score = self._calculate_quality_score(profiling_stats, anomalies, quality_issues)
            
            return {
                "success": True,
                "table_name": table_name,
                "quality_score": quality_score,
                "anomalies": anomalies,
                "quality_issues": quality_issues,
                "recommendations": recommendations,
                "analysis_timestamp": pd.Timestamp.now().isoformat()
            }
            
        except Exception as e:
            import traceback
            return {
                "success": False,
                "error": str(e),
                "traceback": traceback.format_exc()
            }
    
    def _prepare_data_summary(self, df: pd.DataFrame, profiling_stats: Dict[str, Any]) -> Dict[str, Any]:
        """Prepare a concise data summary for AI analysis"""
        
        summary = {
            "row_count": len(df),
            "column_count": len(df.columns),
            "columns": [],
            "statistics": profiling_stats
        }
        
        for col in df.columns:
            col_info = {
                "name": col,
                "dtype": str(df[col].dtype),
                "null_count": int(df[col].isnull().sum()),
                "null_percentage": round(df[col].isnull().sum() / len(df) * 100, 2),
                "unique_count": int(df[col].nunique()),
                "sample_values": df[col].dropna().head(5).tolist()
            }
            
            # Add numeric stats if applicable
            if pd.api.types.is_numeric_dtype(df[col]):
                col_info.update({
                    "min": float(df[col].min()) if not df[col].isnull().all() else None,
                    "max": float(df[col].max()) if not df[col].isnull().all() else None,
                    "mean": float(df[col].mean()) if not df[col].isnull().all() else None,
                    "std": float(df[col].std()) if not df[col].isnull().all() else None
                })
            
            summary["columns"].append(col_info)
        
        return summary
    
    def _detect_anomalies(self, data_summary: Dict[str, Any], df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Use AI to detect anomalies in the data"""
        
        # Convert data to JSON string first to avoid formatting conflicts
        data_summary_json = json.dumps(data_summary, indent=2)
        
        prompt = f"""You are a data quality expert. Analyze the following dataset and identify anomalies.

Dataset Summary:
{data_summary_json}

Please identify:
1. Outliers in numeric columns
2. Unexpected null patterns
3. Data type inconsistencies
4. Unusual value distributions
5. Potential data entry errors

Return a JSON array of anomalies with this structure:
[
  {{
    "type": "outlier|null_pattern|data_type|distribution|entry_error",
    "severity": "high|medium|low",
    "column": "column_name",
    "description": "Clear description of the anomaly",
    "affected_rows": number or percentage
  }}
]

Return ONLY the JSON array, no other text."""

        try:
            response = self.client.chat.completions.create(
                model=self.deployment,
                messages=[
                    {"role": "system", "content": "You are a data quality expert specializing in anomaly detection. Always respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=self.temperature,
                response_format={"type": "json_object"}
            )
            
            result = json.loads(response.choices[0].message.content)
            
            # Handle both array and object responses
            if isinstance(result, dict):
                if "anomalies" in result:
                    return result["anomalies"]
                elif "data" in result:
                    return result["data"]
                # If dict has a list as first value, use it
                elif result:
                    first_value = next(iter(result.values()))
                    if isinstance(first_value, list):
                        return first_value
            elif isinstance(result, list):
                return result
            
            # If we got here, log the response and return empty
            print(f"Unexpected anomaly detection response format: {result}")
            return []
                
        except Exception as e:
            print(f"Error detecting anomalies: {e}")
            return []
    
    def _classify_quality_issues(self, data_summary: Dict[str, Any], profiling_stats: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Classify data quality issues using AI"""
        
        # Convert data to JSON strings first to avoid formatting conflicts
        profiling_stats_json = json.dumps(profiling_stats, indent=2)
        columns_json = json.dumps(data_summary.get('columns', {}), indent=2)
        
        prompt = f"""You are a data quality expert. Classify data quality issues in this dataset.

Dataset Statistics:
{profiling_stats_json}

Column Details:
{columns_json}

Classify issues into these categories:
1. Completeness: Missing or null values
2. Consistency: Data format or type inconsistencies
3. Accuracy: Potential incorrect values
4. Validity: Values outside expected ranges or patterns
5. Uniqueness: Duplicate records or values

Return a JSON array with this structure:
[
  {{
    "category": "completeness|consistency|accuracy|validity|uniqueness",
    "severity": "critical|high|medium|low",
    "column": "column_name or 'dataset'",
    "issue": "Brief issue description",
    "impact": "Description of business impact",
    "count": number of affected records
  }}
]

Return ONLY the JSON array, no other text."""

        try:
            response = self.client.chat.completions.create(
                model=self.deployment,
                messages=[
                    {"role": "system", "content": "You are a data quality expert. Always respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=self.temperature,
                response_format={"type": "json_object"}
            )
            
            result = json.loads(response.choices[0].message.content)
            
            # Handle both array and object responses  
            if isinstance(result, dict):
                if "issues" in result:
                    return result["issues"]
                elif "quality_issues" in result:
                    return result["quality_issues"]
                elif "data" in result:
                    return result["data"]
                # If dict has a list as first value, use it
                elif result:
                    first_value = next(iter(result.values()))
                    if isinstance(first_value, list):
                        return first_value
            elif isinstance(result, list):
                return result
            
            # If we got here, log the response and return empty
            print(f"Unexpected quality issues response format: {result}")
            return []
                
        except Exception as e:
            print(f"Error classifying quality issues: {e}")
            return []
    
    def _generate_recommendations(self, anomalies: List[Dict], quality_issues: List[Dict], data_summary: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Generate actionable recommendations using AI"""
        
        # Convert to JSON strings safely
        anomalies_json = json.dumps(anomalies, indent=2)
        quality_issues_json = json.dumps(quality_issues, indent=2)
        
        prompt = f"""You are a data quality expert. Based on the detected anomalies and quality issues, provide actionable recommendations.

Anomalies:
{anomalies_json}

Quality Issues:
{quality_issues_json}

For each significant issue, provide:
1. A clear recommendation
2. Priority level
3. Expected impact of implementing the fix

Return a JSON array with this structure:
[
  {{
    "priority": "critical|high|medium|low",
    "recommendation": "Clear, actionable recommendation",
    "rationale": "Why this is important",
    "expected_impact": "Expected improvement",
    "implementation": "Brief implementation guidance"
  }}
]

Return ONLY the JSON array, no other text."""

        try:
            response = self.client.chat.completions.create(
                model=self.deployment,
                messages=[
                    {"role": "system", "content": "You are a data quality expert providing actionable recommendations. Always respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=self.temperature,
                response_format={"type": "json_object"}
            )
            
            result = json.loads(response.choices[0].message.content)
            
            # Handle both array and object responses
            if isinstance(result, dict) and "recommendations" in result:
                return result["recommendations"]
            elif isinstance(result, list):
                return result
            else:
                return []
                
        except Exception as e:
            print(f"Error generating recommendations: {e}")
            return []
    
    def _generate_recommendations_with_improvements(
        self, 
        anomalies: List[Dict], 
        quality_issues: List[Dict], 
        data_summary: Dict[str, Any],
        profiling_stats: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """
        Generate enhanced actionable recommendations with quantitative quality improvement predictions
        """
        
        # If no issues at all, return empty
        if not anomalies and not quality_issues:
            return []
        
        current_quality_metrics = {
            "completeness": round(100 - profiling_stats.get("missing_percentage", 0), 2),
            "uniqueness": round(100 - profiling_stats.get("duplicate_percentage", 0), 2),
            "total_rows": profiling_stats.get("rows", 0),
            "missing_cells": profiling_stats.get("missing_cells", 0),
            "duplicates": profiling_stats.get("duplicates", 0)
        }
        
        # Convert to JSON strings safely
        metrics_json = json.dumps(current_quality_metrics, indent=2)
        anomalies_json = json.dumps(anomalies, indent=2)
        quality_issues_json = json.dumps(quality_issues, indent=2)
        data_summary_json = json.dumps(data_summary, indent=2)
        
        prompt = f"""You are a data quality expert. Based on the detected anomalies and quality issues, provide actionable recommendations with QUANTITATIVE quality improvement predictions.

IMPORTANT: You MUST provide at least one recommendation for each issue or anomaly detected.

Current Quality Metrics:
{metrics_json}

Anomalies Detected ({len(anomalies)} total):
{anomalies_json}

Quality Issues ({len(quality_issues)} total):
{quality_issues_json}

Dataset Summary:
{data_summary_json}

For EACH significant issue, provide:
1. Clear, actionable recommendation
2. Priority level (critical/high/medium/low)
3. Rationale explaining why this matters
4. QUANTITATIVE expected quality improvement (be specific with numbers/percentages)
5. Implementation guidance (SQL/Python code snippets where applicable)
6. Estimated effort (hours/days)
7. Expected quality score increase (points out of 100)

Return a JSON array with this structure:
[
  {{
    "priority": "critical|high|medium|low",
    "recommendation": "Clear, specific, actionable recommendation",
    "rationale": "Why this is important for data quality",
    "affected_records": number of rows affected,
    "current_metric": "Current value (e.g., '85% complete')",
    "expected_improvement": "Quantitative prediction (e.g., 'Improve to 98% complete, reducing missing values by 13%')",
    "quality_score_increase": number (expected score increase out of 100),
    "implementation": "Detailed implementation steps with SQL/Python code if applicable",
    "estimated_effort": "Time estimate (e.g., '2-4 hours', '1 day')",
    "dependencies": ["List of prerequisites or dependencies"],
    "validation_method": "How to verify the fix worked"
  }}
]

Be SPECIFIC with numbers. Example:
- "Reduce missing emails from 150 (15%) to <10 (1%)"
- "Remove 47 duplicate records, improving uniqueness from 95.3% to 100%"
- "Fix 23 salary outliers, reducing data quality score loss by 5 points"

CRITICAL: Return a JSON object with a 'recommendations' key containing an array.
Format: {{"recommendations": [ ...array of recommendations... ]}}"""

        try:
            response = self.client.chat.completions.create(
                model=self.deployment,
                messages=[
                    {"role": "system", "content": "You are a senior data quality expert providing detailed, quantitative recommendations. You MUST provide at least one recommendation for each detected issue or anomaly. Always respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=self.temperature,
                response_format={"type": "json_object"},
                max_tokens=4000  # Allow longer responses for detailed recommendations
            )
            
            result = json.loads(response.choices[0].message.content)
            
            # Handle both array and object responses
            if isinstance(result, dict):
                if "recommendations" in result:
                    recs = result["recommendations"]
                    return recs
                elif "data" in result:
                    return result["data"]
                # If dict has a list as first value, use it
                elif result:
                    first_value = next(iter(result.values()))
                    if isinstance(first_value, list):
                        return first_value
            elif isinstance(result, list):
                return result
            
            # If we got here, log and fallback
            print(f"Unexpected recommendations response format: {result}")
            return self._generate_recommendations(anomalies, quality_issues, data_summary)
                
        except Exception as e:
            print(f"Error generating enhanced recommendations: {e}")
            import traceback
            traceback.print_exc()
            # Fallback to basic recommendations
            return self._generate_recommendations(anomalies, quality_issues, data_summary)
    
    def _calculate_quality_score(self, profiling_stats: Dict[str, Any], anomalies: List[Dict], quality_issues: List[Dict]) -> Dict[str, Any]:
        """Calculate overall data quality score"""
        
        # Base score starts at 100
        score = 100.0
        
        # Deduct for missing data
        missing_pct = profiling_stats.get("missing_percentage", 0)
        score -= min(missing_pct * 0.5, 20)  # Max 20 points deduction
        
        # Deduct for duplicates
        duplicate_pct = profiling_stats.get("duplicate_percentage", 0)
        score -= min(duplicate_pct * 0.3, 15)  # Max 15 points deduction
        
        # Deduct for anomalies
        high_severity_anomalies = sum(1 for a in anomalies if a.get("severity") == "high")
        medium_severity_anomalies = sum(1 for a in anomalies if a.get("severity") == "medium")
        score -= (high_severity_anomalies * 5 + medium_severity_anomalies * 2)
        
        # Deduct for quality issues
        critical_issues = sum(1 for i in quality_issues if i.get("severity") == "critical")
        high_issues = sum(1 for i in quality_issues if i.get("severity") == "high")
        score -= (critical_issues * 10 + high_issues * 5)
        
        # Ensure score is between 0 and 100
        score = max(0, min(100, score))
        
        # Determine quality grade
        if score >= 90:
            grade = "Excellent"
            color = "green"
        elif score >= 75:
            grade = "Good"
            color = "blue"
        elif score >= 60:
            grade = "Fair"
            color = "orange"
        elif score >= 40:
            grade = "Poor"
            color = "red"
        else:
            grade = "Critical"
            color = "darkred"
        
        return {
            "score": round(score, 2),
            "grade": grade,
            "color": color,
            "breakdown": {
                "completeness": round(100 - missing_pct, 2),
                "uniqueness": round(100 - duplicate_pct, 2),
                "anomalies_detected": len(anomalies),
                "quality_issues": len(quality_issues)
            }
        }
    
    def analyze_from_metadata_json(self, metadata_json_path: str) -> Dict[str, Any]:
        """
        Analyze dataset quality from a comprehensive metadata JSON file.
        Uses Azure OpenAI to provide intelligent analysis without needing database access.
        
        Args:
            metadata_json_path: Path to comprehensive metadata JSON file
            
        Returns:
            Dictionary with AI analysis results including quality score, anomalies, and recommendations
        """
        try:
            import json
            from pathlib import Path
            
            print(f"[AI-ANALYZE] Starting analysis for: {metadata_json_path}")
            
            # Read metadata JSON
            metadata_path = Path(metadata_json_path)
            if not metadata_path.exists():
                return {
                    "success": False,
                    "error": f"Metadata JSON not found: {metadata_json_path}"
                }
            
            with open(metadata_path, 'r', encoding='utf-8') as f:
                metadata = json.load(f)
            
            print(f"[AI-ANALYZE] Successfully loaded metadata. Keys: {list(metadata.keys())}")
            
            # Extract information - handle both metadata_jsons and report_results formats
            metadata_info = metadata.get('metadata_info', {})
            dataset_summary = metadata.get('dataset_summary', {})
            
            # If dataset_summary is empty, try dataset_overview (report_results format)
            if not dataset_summary:
                dataset_summary = metadata.get('dataset_overview', {})
            
            columns = metadata.get('columns', {})
            
            # Handle different field names between formats
            dataset_name = metadata_info.get('table_name') or dataset_summary.get('name', 'Unknown')
            total_rows = dataset_summary.get('total_rows') or dataset_summary.get('rows', 0)
            total_columns = dataset_summary.get('total_columns') or dataset_summary.get('columns', 0)
            
            # Missing percentage might be in dataset_summary or data_quality section
            missing_pct = dataset_summary.get('missing_percentage', 0)
            if not missing_pct:
                data_quality = metadata.get('data_quality', {})
                missing_pct = data_quality.get('missing_percentage', 0)
            
            # Build LLM prompt for intelligent analysis
            system_prompt = """ROLE: Senior Data Quality Engineer specializing in production data pipelines
OBJECTIVE: Ensure data is clean, correctly typed, properly formatted, and ready for ETL/ELT pipelines
CONTEXT: Building reliable data pipelines for analytics, reporting, and downstream consumption

You are a STRICT data quality engineer with HIGH STANDARDS for production pipelines. Your job is to find data engineering problems that would break pipelines or cause downstream issues.

CRITICAL INSTRUCTIONS - MANDATORY ENFORCEMENT:
- Be CRITICAL and REALISTIC - most real-world data has quality issues
- Focus on DATA ENGINEERING concerns: types, formats, constraints, pipeline readiness
- Look for ACTUAL problems: wrong data types, inconsistent formats, missing constraints, NULL violations
- DO NOT give perfect scores (100/100) or near-perfect (90+) unless MATHEMATICALLY justified
- Base quality_score on REAL metrics using EXACT FORMULA below
- If ANY column has missing values: quality_score MUST be < 90
- If missing_percentage > 1%: quality_score MUST be < 85
- If missing_percentage > 5%: quality_score MUST be < 75
- If missing_percentage > 10%: quality_score MUST be < 65
- ALWAYS find at least 3-5 recommendations for improvement

STRICT Scoring Formula (MANDATORY):
quality_score = 100 - (missing_percentage * 1.0) - (duplicate_percentage * 2.0) - (anomaly_count * 2) - (type_issues * 3)

Examples:
- 2% missing, 0% dupes, 0 anomalies, 0 type issues → Score = 100 - 2 = 98
- 5% missing, 1% dupes, 2 anomalies, 1 type issue → Score = 100 - 5 - 2 - 4 - 3 = 86
- 10% missing, 0% dupes, 3 anomalies, 2 type issues → Score = 100 - 10 - 6 - 6 = 78
- 15% missing, 2% dupes, 5 anomalies, 3 type issues → Score = 100 - 15 - 4 - 10 - 9 = 62
- 25% missing, 3% dupes, 8 anomalies, 5 type issues → Score = 100 - 25 - 6 - 16 - 15 = 38

Grade Mapping (STRICT):
- 95-100: A (Production-ready - extremely rare in raw data)
- 85-94: B (Good quality with minor fixes needed)
- 70-84: C (Acceptable but requires data engineering work)
- 50-69: D (Poor quality, significant pipeline risks)
- 0-49: F (Critical issues, not pipeline-ready)

DATA ENGINEERING FOCUS AREAS:
1. Type Correctness: Are columns using correct data types? (dates as DATE, not VARCHAR)
2. Format Consistency: Are formats standardized? (phone numbers, emails, IDs)
3. Constraint Enforcement: Are constraints defined? (NOT NULL, UNIQUE, CHECK, FK)
4. NULL Handling: Are NULLs appropriate or should columns be NOT NULL?
5. Referential Integrity: Are relationships properly defined?
6. Naming Conventions: Do column names follow standards?
7. Value Ranges: Are values within expected business rules?

Return ONLY valid JSON. No extra text. No markdown. No explanations outside JSON.

Follow this JSON structure EXACTLY:
{
  "analysis_summary": {
    "quality_score": <0-100, BE REALISTIC>,
    "quality_grade": "<A/B/C/D/F>",
    "data_maturity": "<raw/bronze/silver/gold>",
    "pipeline_readiness": "<production_ready|needs_fixes|critical_issues>",
    "etl_complexity": "<low|medium|high|very_high>",
    "estimated_cleaning_effort": "<low|medium|high|very_high>"
  },
  "anomalies": [
    {
      "type": "<type_mismatch|format_inconsistency|constraint_violation|null_violation|referential_integrity|outlier>",
      "severity": "<critical|high|medium|low>",
      "column": "column_name",
      "description": "Specific description with numbers",
      "affected_records": <number or percentage>,
      "data_engineering_impact": "How this affects pipelines/ETL"
    }
  ],
  "quality_issues": {
    "type_correctness": {
      "score": <0-100>,
      "issues": ["Columns with wrong data types", "String dates that should be DATE type"],
      "affected_columns": ["col1", "col2"]
    },
    "format_compliance": {
      "score": <0-100>,
      "issues": ["Inconsistent phone formats", "Email validation issues"],
      "affected_columns": []
    },
    "constraint_adherence": {
      "score": <0-100>,
      "issues": ["Missing NOT NULL constraints", "No UNIQUE constraints"],
      "affected_columns": []
    },
    "completeness": {
      "score": <0-100>,
      "issues": ["Missing values in critical columns"],
      "affected_columns": ["col1", "col2"]
    },
    "uniqueness": {
      "score": <0-100>,
      "issues": ["Duplicate records", "No primary key"],
      "affected_columns": []
    }
  },
  "recommendations": [
    {
      "priority": "<critical|high|medium|low>",
      "category": "<type_conversion|format_standardization|constraint_addition|null_handling|indexing|pipeline_optimization>",
      "action": "Specific data engineering action with column names and SQL/code",
      "rationale": "Why this matters for data pipelines",
      "expected_improvement": "Quantitative improvement (e.g., '15% → 2% missing', 'Query time: 5s → 0.5s')",
      "implementation": "SQL DDL/DML or Python code to fix",
      "pipeline_impact": "How this improves ETL/downstream consumption"
    }
  ],
  "insights": {
    "key_findings": ["Data engineering finding 1", "Type issue 2", "Format problem 3"],
    "pipeline_risks": ["Risk 1 that could break ETL", "Risk 2 for downstream"],
    "quick_wins": ["Quick fix 1 (e.g., add NOT NULL)", "Quick fix 2 (e.g., create index)"],
    "schema_improvements": ["Schema change 1", "Normalization suggestion 2"]
  }
}

REQUIREMENTS:
- Quality score MUST be based on actual metrics (missing %, duplicates, type issues)
- Find AT LEAST 3 anomalies if missing data > 5% OR type issues detected
- Find AT LEAST 5 DATA ENGINEERING recommendations for any dataset
- Be SPECIFIC with column names, data types, and SQL/Python code
- NO perfect scores unless truly justified
- Focus on PIPELINE READINESS, not ML readiness
- Suggest concrete DDL changes (ALTER TABLE, CREATE INDEX, etc.)
- Identify format standardization needs (regex patterns, transformations)
- Flag constraint violations (NULL in NOT NULL columns, duplicates in UNIQUE)"""
            
            user_prompt = f"""Analyze this dataset metadata with CRITICAL EVALUATION from a DATA ENGINEERING perspective:

OVERVIEW:
- Name: {dataset_name}
- Records: {total_rows:,}
- Features: {total_columns}
- Missing Data: {missing_pct:.2f}%

DATA ENGINEERING CONCERNS:
- Missing data of {missing_pct:.2f}% indicates potential NULL handling issues
- Check for columns that should have NOT NULL constraints
- Identify string columns that should be DATE, NUMERIC, or other types
- Look for format inconsistencies (phone, email, IDs, etc.)
- Detect duplicate records that violate uniqueness constraints

PIPELINE QUALITY RULES:
- If missing > 10%: quality_score should be < 70
- If missing > 20%: quality_score should be < 60
- If missing > 30%: quality_score should be < 50
- Deduct points for type mismatches and format issues

COLUMN DETAILS:
"""
            
            missing_columns = []
            high_missing_columns = []
            all_columns_list = []
            
            # Process ALL columns (no limit)
            for col_name, col_data in columns.items():
                try:
                    col_type = col_data.get('type', 'Unknown')
                    missing_count = col_data.get('missing', 0)
                    missing_pct_col = col_data.get('missing_pct', 0)
                    unique_count = col_data.get('unique_values', 0)
                    
                    # Ensure these are numeric
                    missing_count = int(missing_count) if missing_count else 0
                    missing_pct_col = float(missing_pct_col) if missing_pct_col else 0.0
                    unique_count = int(unique_count) if unique_count else 0
                    
                    # Track columns with missing data
                    if missing_pct_col > 0:
                        missing_columns.append(col_name)
                    if missing_pct_col > 10:
                        high_missing_columns.append(f"{col_name} ({missing_pct_col:.1f}%)")
                    
                    all_columns_list.append(col_name)
                    
                    user_prompt += f"\n- {col_name} ({col_type}): {missing_count} missing ({missing_pct_col:.1f}%), {unique_count} unique"
                    
                    if 'statistics' in col_data:
                        stats = col_data['statistics']
                        mean_val = float(stats.get('mean', 0)) if stats.get('mean') is not None else 0
                        skew_val = float(stats.get('skewness', 0)) if stats.get('skewness') is not None else 0
                        user_prompt += f", Mean={mean_val:.2f}, Skew={skew_val:.2f}"
                except Exception as col_error:
                    # Skip columns with errors
                    print(f"Warning: Error processing column {col_name}: {col_error}")
                    continue
            
            # Add explicit quality analysis instructions
            user_prompt += f"""

CRITICAL DATA ENGINEERING ANALYSIS REQUIRED:
- Total columns to analyze: {len(all_columns_list)}
- {len(missing_columns)} columns have missing values
- Columns with HIGH missing data (>10%): {', '.join(high_missing_columns) if high_missing_columns else 'None'}
- Overall missing rate: {missing_pct:.2f}%

MANDATORY DATA ENGINEERING CHECKS:
1. **Type Correctness**: Identify columns with wrong data types
   - String columns containing only numbers → should be NUMERIC
   - String columns with date patterns → should be DATE/DATETIME
   - Mixed types in same column → needs type casting

2. **Format Standardization**: Check for inconsistent formats
   - Phone numbers: different formats (+1-XXX, (XXX), XXX-XXX-XXXX)
   - Email addresses: validation and standardization
   - IDs: leading zeros, mixed alphanumeric formats
   - Dates: MM/DD/YYYY vs YYYY-MM-DD vs timestamps

3. **Constraint Enforcement**: Missing database constraints
   - Columns with no NULLs → should have NOT NULL constraint
   - Columns with all unique values → should have UNIQUE constraint
   - ID columns → should be PRIMARY KEY
   - Reference columns → should have FOREIGN KEY

4. **NULL Handling**: Inappropriate NULL values
   - Critical columns (IDs, keys) with NULLs
   - Numeric columns with NULLs that should be 0 or default value
   - Date columns with NULLs that should be sentinel values

5. **Quality Score Calculation** (STRICT FORMULA):
   quality_score = 100 - (missing_pct * 0.5) - (high_missing_cols * 5) - (type_issues * 3) - (format_issues * 2)

6. **Recommendations Must Include**:
   - SQL ALTER TABLE statements for type changes
   - SQL UPDATE statements for format standardization
   - SQL ALTER TABLE ADD CONSTRAINT for constraints
   - Python/Pandas code for data cleaning
   - Index creation suggestions (CREATE INDEX)
   - Partitioning strategies for large tables

7. **Focus on PIPELINE IMPACT**:
   - Will this break downstream ETL jobs?
   - Will this cause query performance issues?
   - Will this violate data contracts?
   - Will this cause integration failures?

COLUMNS TO ANALYZE (Top 50):
{', '.join(all_columns_list[:50])}
{'...' if len(all_columns_list) > 50 else ''}

Provide comprehensive DATA ENGINEERING analysis with REALISTIC quality score and ACTIONABLE pipeline fixes."""
            
            print(f"[AI-ANALYZE] Prompt ready. Calling Azure with deployment: {self.deployment}")
            print(f"[AI-ANALYZE] User prompt length: {len(user_prompt)} characters")
            
            # Call Azure OpenAI with error handling
            try:
                response = self.client.chat.completions.create(
                    model=self.deployment,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=self.temperature,
                    max_tokens=2000
                )
                
                llm_output = response.choices[0].message.content
                print(f"[AI-ANALYZE] Received response from Azure OpenAI")
            except Exception as llm_error:
                print(f"ERROR: Azure OpenAI call failed: {llm_error}")
                import traceback as tb
                print(tb.format_exc())
                raise
            
            # Parse JSON from LLM output with better error handling
            try:
                if "```json" in llm_output:
                    llm_output = llm_output.split("```json")[1].split("```")[0].strip()
                elif "```" in llm_output:
                    llm_output = llm_output.split("```")[1].split("```")[0].strip()
                
                analysis = json.loads(llm_output)
                if not isinstance(analysis, dict):
                    raise ValueError("Parsed output is not a dictionary")
            except Exception as parse_error:
                print(f"WARNING: Failed to parse LLM JSON response: {parse_error}")
                print(f"LLM Output: {llm_output[:500]}")
                raise
            
            # Save to profiling_results folder
            backend_dir = Path(__file__).resolve().parent.parent
            project_root = backend_dir.parent
            results_dir = project_root / "profiling_results"
            results_dir.mkdir(exist_ok=True, parents=True)
            
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{dataset_name}_analysis_{timestamp}.json"
            file_path = results_dir / filename
            
            # Add metadata to analysis
            analysis['metadata_info'] = {
                'timestamp': datetime.now().isoformat(),
                'dataset_name': dataset_name,
                'source': 'AI Analysis from Metadata',
                'metadata_file': metadata_path.name
            }
            
            # Save to JSON
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(analysis, f, indent=2, ensure_ascii=False)
            
            print(f"[AI-ANALYZE] Analysis saved to: {file_path}")
            
            return {
                "success": True,
                "message": "AI analysis completed from metadata",
                "analysis": analysis,
                "json_path": str(file_path),
                "filename": filename
            }
        
        except Exception as e:
            import traceback as tb
            return {
                "success": False,
                "error": str(e),
                "error_type": type(e).__name__,
                "traceback": tb.format_exc()
            }

    def analyze_database_from_metadata(self, db_profile_path: str, db_schema_path: str) -> Dict[str, Any]:
        """
        Analyze database quality from profiling metadata and schema JSON files.
        Performs per-table analysis with schema context. Does NOT assume joined data or hallucinate relationships.
        
        Args:
            db_profile_path: Path to db_ydata_profile_*.json file
            db_schema_path: Path to db_schema_*.json file
            
        Returns:
            Dictionary with table-wise AI analysis results
        """
        try:
            import json
            from pathlib import Path
            
            print(f"[DB-AI-ANALYZE] Starting database analysis")
            print(f"[DB-AI-ANALYZE] Profile: {db_profile_path}")
            print(f"[DB-AI-ANALYZE] Schema: {db_schema_path}")
            
            # Read profiling JSON
            profile_path = Path(db_profile_path)
            if not profile_path.exists():
                return {
                    "success": False,
                    "error": f"Database profile JSON not found: {db_profile_path}"
                }
            
            with open(profile_path, 'r', encoding='utf-8') as f:
                profile_data = json.load(f)
            
            # Read schema JSON
            schema_path = Path(db_schema_path)
            if not schema_path.exists():
                return {
                    "success": False,
                    "error": f"Database schema JSON not found: {db_schema_path}"
                }
            
            with open(schema_path, 'r', encoding='utf-8') as f:
                schema_data = json.load(f)
            
            print(f"[DB-AI-ANALYZE] Successfully loaded profile and schema")
            
            # Extract database info
            dataset_name = profile_data.get('dataset_name', 'Unknown')
            dataset_type = profile_data.get('dataset_type', 'sqlite_db')
            total_tables = profile_data.get('total_tables', 0)
            profiled_tables_count = profile_data.get('profiled_tables_count', 0)
            tables_data = profile_data.get('tables', {})
            schema_tables = schema_data.get('tables', {})
            
            print(f"[DB-AI-ANALYZE] Database: {dataset_name}, Tables: {total_tables}, Profiled: {profiled_tables_count}")
            
            # Initialize results structure
            analysis_results = {
                "dataset_type": "sqlite_db",
                "dataset_name": dataset_name,
                "analyzed_at": datetime.now().isoformat(),
                "total_tables": total_tables,
                "analyzed_tables_count": 0,
                "overall_summary": {},
                "tables": {}
            }
            
            # Analyze each table independently
            for table_name, table_profile in tables_data.items():
                try:
                    print(f"[DB-AI-ANALYZE] Analyzing table: {table_name}")
                    
                    # Get schema for this table
                    table_schema = schema_tables.get(table_name, {})
                    schema_columns = table_schema.get('columns', [])
                    foreign_keys = table_schema.get('foreign_keys', [])
                    
                    # Get profiling data - STANDARDIZED STRUCTURE with backward compatibility
                    # NEW structure: tables → {table_name} → {success, profile_data, ...}
                    # OLD structure: tables → {table_name} → {profiling_data, ...}
                    
                    # Check success flag (NEW format)
                    if 'success' in table_profile and not table_profile.get('success', False):
                        # Handle failed profiling (NEW format)
                        error_msg = table_profile.get('error', 'Unknown error')
                        analysis_results["tables"][table_name] = {
                            "table_name": table_name,
                            "error": error_msg,
                            "profiling_failed": True
                        }
                        continue
                    
                    # Get profile data with fallback for old format
                    if 'profile_data' in table_profile:
                        # NEW format
                        profile_data = table_profile['profile_data']
                    elif 'profiling_data' in table_profile:
                        # OLD format (fallback)
                        profile_data = table_profile['profiling_data']
                    else:
                        # No profiling data found
                        analysis_results["tables"][table_name] = {
                            "table_name": table_name,
                            "error": "No profiling data found",
                            "profiling_failed": True
                        }
                        continue
                    
                    # Handle BOTH old ydata-profiling format AND new comprehensive format
                    table_stats = profile_data.get('table', {})
                    variables_data = profile_data.get('variables', {})
                    
                    # NEW FORMAT: Check if 'columns' exists (comprehensive profiler format)
                    if not variables_data and 'columns' in profile_data:
                        # Use columns from new format
                        variables_data = profile_data['columns']
                    
                    # Extract table-level statistics (with fallback to new format fields)
                    if table_stats:
                        # OLD ydata-profiling format
                        total_rows = table_stats.get('n', table_profile.get('row_count', 0))
                        total_columns = table_stats.get('n_var', table_profile.get('column_count', 0))
                        n_cells_missing = table_stats.get('n_cells_missing', 0)
                        p_cells_missing = table_stats.get('p_cells_missing', 0)
                        missing_pct = p_cells_missing * 100  # Convert to percentage
                    else:
                        # NEW comprehensive format - get from data_quality section
                        data_quality = profile_data.get('data_quality', {})
                        dataset_overview = profile_data.get('dataset_overview', {})
                        total_rows = dataset_overview.get('rows', table_profile.get('row_count', 0))
                        total_columns = dataset_overview.get('columns', table_profile.get('column_count', 0))
                        missing_pct = data_quality.get('missing_percentage', 0.0)
                    
                    print(f"[DB-AI-ANALYZE] Table {table_name}: {total_rows} rows, {total_columns} cols, {missing_pct:.2f}% missing")
                    
                    # Build schema context string
                    schema_context = f"TABLE: {table_name}\n"
                    schema_context += f"SCHEMA:\n"
                    for col in schema_columns:
                        col_name = col.get('name', 'unknown')
                        col_type = col.get('type', 'unknown')
                        is_pk = col.get('is_primary_key', False)
                        not_null = col.get('notnull', False)
                        schema_context += f"  - {col_name} ({col_type})"
                        if is_pk:
                            schema_context += " [PRIMARY KEY]"
                        if not_null:
                            schema_context += " [NOT NULL]"
                        schema_context += "\n"
                    
                    if foreign_keys:
                        schema_context += f"FOREIGN KEYS:\n"
                        for fk in foreign_keys:
                            schema_context += f"  - {fk.get('from_column')} -> {fk.get('to_table')}.{fk.get('to_column')}\n"
                    
                    # Build LLM prompt for this table ONLY
                    system_prompt = """ROLE: Senior Database Quality Engineer and Data Pipeline Architect
OBJECTIVE: Ensure database tables are clean, properly typed, constrained, and optimized for production ETL/ELT pipelines
CONTEXT: Analyzing production database tables for data quality, schema integrity, and pipeline readiness

You are a STRICT database quality engineer analyzing a SINGLE database table for PRODUCTION DATA PIPELINE use.

CRITICAL ANALYSIS RULES - MANDATORY ENFORCEMENT:
1. Analyze ONLY the provided table - do NOT assume relationships or joined data exist
2. Do NOT hallucinate cross-table relationships beyond explicit foreign keys shown in schema
3. Focus on THIS table's data quality, schema design, constraint compliance, and PIPELINE READINESS
4. Base ALL observations on actual statistics provided - no speculation
5. Provide SPECIFIC, ACTIONABLE recommendations with SQL DDL/DML and Python code
6. Be CRITICAL and REALISTIC - real-world database tables usually have quality issues
7. DO NOT give perfect scores (100/100) or near-perfect (95+) unless MATHEMATICALLY justified
8. If ANY column has missing values: quality_score MUST be < 95
9. If missing_percentage > 1%: quality_score MUST be < 90
10. If missing_percentage > 5%: quality_score MUST be < 80
11. If missing_percentage > 10%: quality_score MUST be < 70
12. If ANY constraint violations (NOT NULL, PK, FK): deduct at least 15 points
13. If type mismatches detected (string dates, etc.): deduct 10 points per issue
14. **MANDATORY**: Generate 'column_observations' for EVERY SINGLE column provided
15. Check profiling stats for ALL columns - missing %, unique count, type, constraints

STRICT SCORING FORMULA (MANDATORY - MUST FOLLOW):
quality_score = 100 - (missing_percentage * 1.0) - (constraint_violations * 15) - (anomaly_count * 3) - (type_issues * 10)

Examples:
- 0% missing, 0 violations, 0 anomalies, 0 type issues → Score = 100 (Perfect, very rare)
- 3% missing, 0 violations, 2 anomalies, 0 type issues → Score = 100 - 3 - 6 = 91
- 8% missing, 1 violation, 3 anomalies, 1 type issue → Score = 100 - 8 - 15 - 9 - 10 = 58
- 15% missing, 2 violations, 5 anomalies, 2 type issues → Score = 100 - 15 - 30 - 15 - 20 = 20

DATA ENGINEERING QUALITY CRITERIA:
- **Type Correctness**: Proper data types (DATE not VARCHAR, INT not TEXT)
- **Schema Compliance**: PRIMARY KEY, NOT NULL, FOREIGN KEY, UNIQUE constraints
- **Format Standardization**: Consistent formats (phone, email, IDs, dates)
- **Constraint Enforcement**: No violations of declared constraints
- **NULL Handling**: Appropriate NULL usage, sentinel values
- **Indexing**: Performance optimization for queries and joins
- **Data Completeness**: Missing value patterns, critical column coverage
- **Referential Integrity**: Foreign key validity (if FKs exist)
- **Pipeline Readiness**: Can this table be consumed by ETL without errors?

GRADE MAPPING (STRICT):
- 95-100: A (Production-ready, extremely rare in raw data)
- 85-94: B (Good quality, minor ETL adjustments needed)
- 70-84: C (Acceptable, requires data engineering work)
- 50-69: D (Poor quality, significant pipeline risks)
- 0-49: F (Critical issues, not pipeline-ready)

COLUMN OBSERVATIONS - ABSOLUTE REQUIREMENT:
- MUST provide 'column_observations' entry for EVERY column in the data profile
- DO NOT skip any columns - even if they appear healthy
- For columns with missing values (even 1%): note missing data with exact count and percentage
- For problematic columns (>5% missing, violations): detailed observation + specific fix
- For healthy columns: brief note with stats (e.g., "Clean: 0 missing, {n_distinct} unique")
- Always include: missing count/%, unique values, constraint compliance, TYPE CORRECTNESS
- NEVER say "no issues" if missing values exist - report actual missing count
- FLAG type issues: "date_string VARCHAR contains dates → should be DATE type"

DATA ENGINEERING RECOMMENDATION GUIDELINES:
- Be SPECIFIC with SQL: "ALTER TABLE users ADD CONSTRAINT email_unique UNIQUE (email);"
- Include type conversions: "ALTER TABLE orders ALTER COLUMN order_date TYPE DATE USING order_date::date;"
- Suggest format standardization with UPDATE statements or Python code
- Recommend indexing: "CREATE INDEX idx_customer_id ON orders(customer_id);"
- Provide NULL handling strategies: default values, sentinel dates, validation rules
- Address constraint gaps: missing PKs, missing NOT NULL, no unique constraints
- Prioritize by PIPELINE IMPACT: data loss prevention > ETL failures > performance
- Consider trade-offs: normalization vs denormalization, indexing overhead
- Suggest data cleaning steps with thresholds (e.g., "Remove rows where age > 150")

OUTPUT REQUIREMENTS:
Return ONLY valid JSON. No markdown. No code blocks. No extra text.

Follow this JSON structure EXACTLY:
{
  "table_summary": {
    "quality_score": <0-100, integer>,
    "quality_grade": "<A/B/C/D/F>",
    "completeness": "<complete/mostly_complete/incomplete/severely_incomplete>",
    "schema_compliance": "<compliant/minor_issues/major_violations>",
    "key_findings": [
      "Specific finding 1 with numbers",
      "Specific finding 2 with percentages",
      "Specific finding 3 with impact"
    ]
  },
  "quality_breakdown": {
    "good_quality_pct": <0-100, percentage of data cells with good quality>,
    "missing_data_pct": <0-100, percentage of missing/null cells>,
    "duplicates_pct": <0-100, percentage of duplicate records>,
    "inconsistencies_pct": <0-100, percentage of type/constraint violations>,
    "outliers_pct": <0-100, percentage of statistical outliers>
  },
  "anomalies": [
    {
      "column": "column_name",
      "issue": "Brief issue description",
      "severity": "high/medium/low",
      "details": "Specific details with numbers and impact"
    }
  ],
  "quality_issues": {
    "missing_data": {
      "description": "Overall missing data pattern",
      "affected_columns": ["col1", "col2"],
      "impact": "Specific business/analytical impact"
    },
    "constraint_violations": {
      "description": "Constraint violation summary",
      "violations": ["Specific violation 1", "Specific violation 2"]
    },
    "data_type_issues": {
      "description": "Type consistency problems",
      "affected_columns": ["col1", "col2"]
    },
    "cardinality_issues": {
      "description": "Uniqueness or cardinality problems",
      "affected_columns": ["col1", "col2"]
    }
  },
  "column_observations": [
    {
      "column": "column_name",
      "observation": "Specific observation with statistics",
      "recommendation": "Actionable fix if needed"
    }
  ],
  "recommendations": [
    {
      "action": "Specific action to take",
      "rationale": "Why this matters with impact quantification",
      "priority": "high/medium/low",
      "sql_example": "ALTER TABLE ... (if schema change needed, otherwise omit)"
    }
  ]
}"""
                    
                    user_prompt = f"""Analyze this database table with CRITICAL EVALUATION and STRICT standards:

{schema_context}

DATA PROFILE STATISTICS:
- Total Records: {total_rows:,}
- Total Columns: {total_columns}
- Overall Missing Data: {missing_pct:.2f}%

⚠️ CRITICAL SCORING REQUIREMENTS (MUST FOLLOW):
- Missing data is {missing_pct:.2f}% - this AUTOMATICALLY limits your quality_score!
- YOU MUST USE THIS FORMULA: quality_score = 100 - ({missing_pct:.2f} * 1.0) - (violations * 15) - (anomalies * 3)
- If {missing_pct:.2f}% > 0%: quality_score MUST be < 100
- If {missing_pct:.2f}% > 1%: quality_score MUST be < 90
- If {missing_pct:.2f}% > 5%: quality_score MUST be < 80
- If {missing_pct:.2f}% > 10%: quality_score MUST be < 70
- If {missing_pct:.2f}% > 20%: quality_score MUST be < 60
- For ANY constraint violation: deduct 15 points EACH
- For ANY PRIMARY KEY null/duplicate: deduct 20 points

DETAILED COLUMN STATISTICS:
"""
                    
                    # Process ALL columns (no limit) and track them
                    all_columns_in_table = list(variables_data.keys())
                    columns_with_issues = []
                    
                    # Iterate through variables (columns) - Process ALL columns
                    for col_name, col_data in variables_data.items():
                        try:
                            # Extract column type and statistics - HANDLE BOTH FORMATS
                            col_type = col_data.get('type', 'Unknown')
                            
                            # NEW FORMAT: Use 'missing' and 'missing_pct' directly
                            # OLD FORMAT: Use 'n_missing' and 'p_missing'
                            if 'missing' in col_data:
                                # NEW comprehensive format
                                n_missing = col_data.get('missing', 0)
                                missing_pct_col = col_data.get('missing_pct', 0.0)
                                n_distinct = col_data.get('unique_values', 0)
                            else:
                                # OLD ydata-profiling format
                                n_missing = col_data.get('n_missing', 0)
                                p_missing = col_data.get('p_missing', 0)
                                missing_pct_col = p_missing * 100 if p_missing else 0
                                n_distinct = col_data.get('n_distinct', 0)
                            
                            # Find matching schema column for constraint info
                            schema_col_info = next((col for col in schema_columns if col.get('name') == col_name), {})
                            is_pk = schema_col_info.get('is_primary_key', False)
                            not_null = schema_col_info.get('notnull', False)
                            
                            user_prompt += f"\n- **{col_name}** ({col_type})"
                            if is_pk:
                                user_prompt += " [PRIMARY KEY]"
                            if not_null:
                                user_prompt += " [NOT NULL]"
                            user_prompt += f"\n  - Missing: {n_missing} ({missing_pct_col:.1f}%)"
                            user_prompt += f"\n  - Unique values: {n_distinct}"
                            
                            # Add constraint violation alerts
                            if not_null and n_missing > 0:
                                user_prompt += f" ⚠️ VIOLATION: NOT NULL constraint violated!"
                                columns_with_issues.append(col_name)
                            if is_pk and n_missing > 0:
                                user_prompt += f" ⚠️ CRITICAL: PRIMARY KEY has null values!"
                                columns_with_issues.append(col_name)
                            if is_pk and n_distinct < total_rows and total_rows > 0:
                                user_prompt += f" ⚠️ CRITICAL: PRIMARY KEY not unique! ({n_distinct} unique vs {total_rows} rows)"
                                columns_with_issues.append(col_name)
                            
                            # Track columns with high missing data
                            if missing_pct_col > 10:
                                columns_with_issues.append(col_name)
                            
                            # Extract numerical statistics if available
                            if col_type in ['Numeric', 'Unsupported']:
                                mean_val = col_data.get('mean')
                                std_val = col_data.get('std')
                                min_val = col_data.get('min')
                                max_val = col_data.get('max')
                                
                                if mean_val is not None:
                                    user_prompt += f"\n  - Mean: {mean_val:.2f}"
                                if std_val is not None:
                                    user_prompt += f", Std: {std_val:.2f}"
                                if min_val is not None and max_val is not None:
                                    user_prompt += f"\n  - Range: [{min_val:.2f}, {max_val:.2f}]"
                        except Exception as col_error:
                            print(f"Warning: Error processing column {col_name}: {col_error}")
                            continue
                    
                    # Remove duplicates from issues list
                    columns_with_issues = list(set(columns_with_issues))
                    
                    user_prompt += f"\n\n⚠️ MANDATORY REQUIREMENTS - STRICT ENFORCEMENT:"
                    user_prompt += f"\n1. Calculate quality_score using EXACT FORMULA:"
                    user_prompt += f"\n   quality_score = 100 - ({missing_pct:.2f}) - (violations * 15) - (anomalies * 3)"
                    user_prompt += f"\n   Based on {missing_pct:.2f}% missing, your MAX possible score is {100 - missing_pct:.1f}"
                    user_prompt += f"\n   Count ALL violations and anomalies, then apply formula"
                    user_prompt += f"\n"
                    user_prompt += f"\n2. List ALL anomalies found:"
                    user_prompt += f"\n   - Missing value patterns in columns"
                    user_prompt += f"\n   - Constraint violations (NOT NULL, PRIMARY KEY)"
                    user_prompt += f"\n   - Outliers or distribution issues"
                    user_prompt += f"\n"
                    user_prompt += f"\n3. Generate recommendations for table improvement (at least 3-5)"
                    user_prompt += f"\n"
                    user_prompt += f"\n4. **CRITICAL**: Generate 'column_observations' for ALL {len(all_columns_in_table)} columns"
                    user_prompt += f"\n   Priority columns with issues ({len(columns_with_issues)} total): {', '.join(columns_with_issues[:20])}"
                    user_prompt += f"\n   For EACH column you MUST:"
                    user_prompt += f"\n   - Report exact missing count and percentage if > 0"
                    user_prompt += f"\n   - Report unique value count"
                    user_prompt += f"\n   - Note constraint violations if any"
                    user_prompt += f"\n   - Provide specific recommendation for problematic columns"
                    user_prompt += f"\n   - NEVER say 'no missing values' if missing count > 0 - report the actual number!"
                    user_prompt += f"\n"
                    user_prompt += f"\n5. Be REALISTIC - missing data of {missing_pct:.2f}% means quality is NOT perfect!"
                    user_prompt += f"\n\nIMPORTANT: Analyze ONLY this table's data quality and schema compliance."
                    user_prompt += f"\nDo NOT assume relationships with other tables."
                    user_prompt += f"\nProvide detailed JSON analysis with 'column_observations' for all {len(all_columns_in_table)} columns."
                    
                    print(f"[DB-AI-ANALYZE] Calling Azure OpenAI for table: {table_name}")
                    
                    # Call Azure OpenAI with error handling
                    try:
                        response = self.client.chat.completions.create(
                            model=self.deployment,
                            messages=[
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt}
                            ],
                            temperature=0,  # Deterministic for consistent scoring
                            max_tokens=2500
                        )
                        
                        llm_output = response.choices[0].message.content
                        print(f"[DB-AI-ANALYZE] ✓ Received response from Azure OpenAI for table: {table_name}")
                        
                    except Exception as api_error:
                        error_msg = f"Azure OpenAI API call failed for table {table_name}: {str(api_error)}"
                        print(f"[DB-AI-ANALYZE] ERROR: {error_msg}")
                        import traceback as tb
                        print(f"[DB-AI-ANALYZE] Traceback:\n{tb.format_exc()}")
                        
                        # Store error and continue to next table
                        analysis_results["tables"][table_name] = {
                            "table_name": table_name,
                            "row_count": total_rows,
                            "column_count": total_columns,
                            "error": error_msg,
                            "error_type": type(api_error).__name__,
                            "api_call_failed": True
                        }
                        continue
                    
                    # Parse JSON response
                    try:
                        # Extract JSON from markdown code blocks
                        cleaned_output = llm_output
                        if "```json" in llm_output:
                            cleaned_output = llm_output.split("```json")[1].split("```")[0].strip()
                        elif "```" in llm_output:
                            cleaned_output = llm_output.split("```")[1].split("```")[0].strip()
                        
                        # Try to parse the JSON
                        table_analysis = json.loads(cleaned_output)
                        print(f"[DB-AI-ANALYZE] ✓ Successfully parsed JSON response for table: {table_name}")
                        
                    except json.JSONDecodeError as json_error:
                        error_msg = f"Failed to parse LLM JSON response for table {table_name}: {str(json_error)}"
                        print(f"[DB-AI-ANALYZE] ERROR: {error_msg}")
                        print(f"[DB-AI-ANALYZE] Raw LLM Output length: {len(llm_output)} chars")
                        print(f"[DB-AI-ANALYZE] LLM Output (first 1000 chars): {llm_output[:1000]}")
                        print(f"[DB-AI-ANALYZE] LLM Output (last 500 chars): {llm_output[-500:]}")
                        
                        # Try to fix common JSON issues
                        try:
                            import re
                            # Remove any trailing commas before closing braces/brackets
                            fixed_output = re.sub(r',(\s*[}\]])', r'\1', cleaned_output)
                            # Try to complete incomplete JSON by adding missing closing braces
                            open_braces = fixed_output.count('{') - fixed_output.count('}')
                            open_brackets = fixed_output.count('[') - fixed_output.count(']')
                            if open_braces > 0:
                                fixed_output += '\n' + '}' * open_braces
                            if open_brackets > 0:
                                fixed_output += '\n' + ']' * open_brackets
                            
                            table_analysis = json.loads(fixed_output)
                            print(f"[DB-AI-ANALYZE] ✓ Successfully parsed JSON after auto-fix for table: {table_name}")
                        except Exception as fix_error:
                            print(f"[DB-AI-ANALYZE] Auto-fix failed: {str(fix_error)}")
                            # Store error and continue to next table
                            analysis_results["tables"][table_name] = {
                                "table_name": table_name,
                                "row_count": total_rows,
                                "column_count": total_columns,
                                "error": error_msg,
                                "error_type": "JSONDecodeError",
                                "llm_output_preview": llm_output[:1000],
                                "json_parse_failed": True
                            }
                            continue
                    
                    # Add to results
                    analysis_results["tables"][table_name] = {
                        "table_name": table_name,
                        "row_count": total_rows,
                        "column_count": total_columns,
                        "analysis": table_analysis,
                        "schema_info": {
                            "primary_keys": [col['name'] for col in schema_columns if col.get('is_primary_key')],
                            "foreign_keys": foreign_keys,
                            "not_null_columns": [col['name'] for col in schema_columns if col.get('notnull')]
                        }
                    }
                    
                    analysis_results["analyzed_tables_count"] += 1
                    print(f"[DB-AI-ANALYZE] ✓ Completed analysis for table: {table_name}")
                    
                except Exception as table_error:
                    print(f"ERROR: Failed to analyze table {table_name}: {table_error}")
                    analysis_results["tables"][table_name] = {
                        "table_name": table_name,
                        "error": str(table_error),
                        "error_type": type(table_error).__name__
                    }
            
            # Generate overall summary
            if analysis_results["analyzed_tables_count"] > 0:
                # Calculate average quality score
                total_quality = 0
                total_rows = 0
                table_data_distribution = {}
                
                for table_name, table_data in analysis_results["tables"].items():
                    if "analysis" in table_data:
                        quality_score = table_data.get("analysis", {}).get("table_summary", {}).get("quality_score", 0)
                        total_quality += quality_score
                        
                        # Collect row counts for data distribution pie chart
                        row_count = table_data.get("row_count", 0)
                        total_rows += row_count
                        table_data_distribution[table_name] = row_count
                
                avg_quality_score = total_quality / analysis_results["analyzed_tables_count"] if analysis_results["analyzed_tables_count"] > 0 else 0
                
                # Determine quality grade
                if avg_quality_score >= 90:
                    db_grade = "A"
                elif avg_quality_score >= 80:
                    db_grade = "B"
                elif avg_quality_score >= 70:
                    db_grade = "C"
                elif avg_quality_score >= 60:
                    db_grade = "D"
                else:
                    db_grade = "F"
                
                analysis_results["overall_summary"] = {
                    "database_quality_score": round(avg_quality_score, 2),
                    "database_quality_grade": db_grade,
                    "total_tables_analyzed": analysis_results["analyzed_tables_count"],
                    "total_rows_across_tables": total_rows,
                    "data_distribution": table_data_distribution,  # For pie chart showing data across tables
                    "analysis_method": "per-table independent analysis",
                    "note": "Each table analyzed independently without cross-table assumptions"
                }
            
            # Save to profiling_results folder
            backend_dir = Path(__file__).resolve().parent.parent
            project_root = backend_dir.parent
            results_dir = project_root / "profiling_results"
            results_dir.mkdir(exist_ok=True, parents=True)
            
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"db_ai_analysis_{dataset_name}_{timestamp}.json"
            file_path = results_dir / filename
            
            # Save to JSON
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(analysis_results, f, indent=2, ensure_ascii=False)
            
            print(f"[DB-AI-ANALYZE] Analysis saved to: {file_path}")
            
            return {
                "success": True,
                "message": "Database AI analysis completed",
                "analysis": analysis_results,
                "json_path": str(file_path),
                "filename": filename
            }
        
        except Exception as e:
            import traceback as tb
            return {
                "success": False,
                "error": str(e),
                "error_type": type(e).__name__,
                "traceback": tb.format_exc()
            }

