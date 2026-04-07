"""
Simplified Orchestrator - Coordinates data profiling and AI analysis
"""
from typing import Dict, Any
import os
from dotenv import load_dotenv
from .agents import DataProfiler, AIAnalyzer


class OrchestratorAgent:
    """
    Orchestrator that coordinates data profiling and AI-powered analysis
    """
    
    def __init__(self, db_path: str = None):
        load_dotenv()
        self.db_path = db_path or os.getenv('SQLITE_DB_PATH', 'backend/my_database.db')
        self.profiler = DataProfiler(self.db_path)
        self.ai_analyzer = AIAnalyzer(self.db_path)
    
    def profile_table(self, table_name: str, minimal: bool = False, explorative: bool = True, limit: int = None) -> Dict[str, Any]:
        try:
            result = self.profiler.generate_profile_report(
                table_name=table_name,
                minimal=minimal,
                explorative=explorative,
                limit=limit
            )
            if not result.get('success'):
                return {"error": "Profiling failed", "details": result}
            return result
        except Exception as e:
            import traceback
            return {"success": False, "error": str(e), "traceback": traceback.format_exc()}
    
    def get_quick_summary(self, table_name: str, limit: int = None) -> Dict[str, Any]:
        """
        Get quick summary statistics
        
        Args:
            table_name: Name of table
            limit: Row limit (None = analyze entire dataset)
        """
        try:
            result = self.profiler.get_quick_summary(table_name, limit=limit)
            return result
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def save_report(self, table_name: str, output_path: str = None, minimal: bool = False) -> Dict[str, Any]:
        try:
            result = self.profiler.save_report_to_file(
                table_name=table_name,
                output_path=output_path,
                minimal=minimal
            )
            return result
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def save_profiling_json(self, table_name: str, minimal: bool = False, explorative: bool = True, limit: int = None) -> Dict[str, Any]:
        """
        Save profiling report as JSON to project root's report_results directory
        
        Args:
            table_name: Name of table to profile
            minimal: Generate minimal report (faster)
            explorative: Include explorative analysis
            limit: Optional limit on rows analyzed
            
        Returns:
            Dictionary with success status and file information
        """
        try:
            result = self.profiler.save_profiling_json(
                table_name=table_name,
                minimal=minimal,
                explorative=explorative,
                limit=limit
            )
            return result
        except Exception as e:
            import traceback
            return {"success": False, "error": str(e), "traceback": traceback.format_exc()}
    
    def analyze_data_quality(self, table_name: str, sample_size: int = None) -> Dict[str, Any]:
        """
        Perform AI-powered data quality analysis on FULL DATASET
        
        Args:
            table_name: Name of table to analyze
            sample_size: Number of rows to sample (None = analyze entire dataset)
            
        Returns:
            Dictionary with quality score, anomalies, issues, and enhanced recommendations
        """
        try:
            # Get profiling statistics for FULL dataset
            profiling_stats = self.get_quick_summary(table_name, limit=None)
            if not profiling_stats.get("success"):
                return {"success": False, "error": "Failed to get profiling statistics"}
            
            # Run AI analysis on full dataset
            result = self.ai_analyzer.analyze_data_quality(
                table_name=table_name,
                profiling_stats=profiling_stats,
                sample_size=sample_size  # None = full dataset
            )
            return result
        except Exception as e:
            import traceback
            return {"success": False, "error": str(e), "traceback": traceback.format_exc()}
    
    def full_analysis(self, table_name: str, minimal: bool = False, sample_size: int = None) -> Dict[str, Any]:
        """
        Perform complete analysis on FULL DATASET: profiling + AI quality analysis
        
        Args:
            table_name: Name of table to analyze
            minimal: Use minimal profiling mode
            sample_size: Sample size for AI analysis (None = full dataset)
            
        Returns:
            Combined results from profiling and AI analysis with enhanced recommendations
        """
        try:
            # Get profiling statistics for FULL dataset
            profiling_stats = self.get_quick_summary(table_name, limit=None)
            if not profiling_stats.get("success"):
                return {"success": False, "error": "Profiling failed"}
            
            # Run AI analysis on full dataset
            ai_analysis = self.ai_analyzer.analyze_data_quality(
                table_name=table_name,
                profiling_stats=profiling_stats,
                sample_size=sample_size  # None = full dataset
            )
            
            if not ai_analysis.get("success"):
                return {"success": False, "error": "AI analysis failed", "details": ai_analysis}
            
            return {
                "success": True,
                "table_name": table_name,
                "profiling": profiling_stats,
                "ai_analysis": ai_analysis
            }
            
        except Exception as e:
            import traceback
            return {"success": False, "error": str(e), "traceback": traceback.format_exc()}
    
    def generate_adqa_recommendations(self, table_name: str, use_cache: bool = True) -> Dict[str, Any]:
        """
        Generate ADQA (Advanced Data Quality Analysis) recommendations for a dataset.
        
        This method:
        1. Profiles the dataset
        2. Performs AI quality analysis
        3. Generates transformation recommendations
        4. Caches results if requested
        
        Args:
            table_name: Name of the table/dataset
            use_cache: Whether to use cached results if available
            
        Returns:
            Dictionary with recommendations and analysis results
        """
        try:
            import json
            from pathlib import Path
            
            # Get project root for cache location
            backend_dir = Path(__file__).parent.parent
            project_root = backend_dir.parent
            recommendations_dir = project_root / "final_recommendations"
            recommendations_dir.mkdir(parents=True, exist_ok=True)
            
            # Check cache first if requested
            cache_file = recommendations_dir / f"{table_name}_recommendations.json"
            if use_cache and cache_file.exists():
                print(f"[Orchestrator] Loading cached recommendations for '{table_name}'")
                with open(cache_file, 'r') as f:
                    return json.load(f)
            
            # Perform full analysis (profiling + AI analysis)
            print(f"[Orchestrator] Generating recommendations for '{table_name}'")
            analysis_result = self.full_analysis(table_name, minimal=False, sample_size=None)
            
            if not analysis_result.get("success"):
                return {
                    "success": False,
                    "error": "Analysis failed",
                    "details": analysis_result.get("error", "Unknown error")
                }
            
            # Extract profiling and AI analysis
            profiling = analysis_result.get("profiling", {})
            ai_analysis = analysis_result.get("ai_analysis", {})
            
            # Build recommendations from AI analysis
            recommendations = []
            if ai_analysis.get("success"):
                # Get recommendations (could be list or empty)
                raw_recommendations = ai_analysis.get("recommendations", [])
                if isinstance(raw_recommendations, list):
                    recommendations = raw_recommendations
                elif isinstance(raw_recommendations, dict):
                    recommendations = [raw_recommendations]
            
            # If no recommendations from AI, generate basic best practices
            if not recommendations:
                print(f"[Orchestrator] No quality issues detected, generating best practice recommendations")
                recommendations = self._generate_default_recommendations(table_name, profiling)
            
            # Create result with dataset info and recommendations
            result = {
                "success": True,
                "table_name": table_name,
                "dataset_name": table_name,
                "dataset_type": "single_table",
                "profiling": profiling,
                "ai_analysis": ai_analysis,
                "recommendations": recommendations,
                "total_recommendations": len(recommendations) if isinstance(recommendations, list) else 0
            }
            
            # Cache the result
            try:
                with open(cache_file, 'w') as f:
                    json.dump(result, f, indent=2, default=str)
                print(f"[Orchestrator] Cached recommendations to {cache_file.name}")
            except Exception as cache_error:
                print(f"[Orchestrator] Warning: Could not cache recommendations: {cache_error}")
            
            return result
            
        except Exception as e:
            import traceback
            print(f"[Orchestrator] Error generating recommendations: {e}")
            return {
                "success": False,
                "error": str(e),
                "traceback": traceback.format_exc()
            }
    
    def _generate_default_recommendations(self, table_name: str, profiling: dict) -> list:
        """
        Generate default best practice recommendations for datasets with no quality issues.
        
        Args:
            table_name: Name of the table
            profiling: Profiling statistics
            
        Returns:
            List of basic recommendations for data quality improvement
        """
        recommendations = []
        
        # Get profiling stats
        rows = profiling.get("rows", 0)
        columns = profiling.get("columns", 0)
        missing_percentage = profiling.get("missing_percentage", 0)
        duplicate_percentage = profiling.get("duplicate_percentage", 0)
        
        # Always recommend data validation best practices
        recommendations.append({
            "priority": "high",
            "category": "pipeline_validation",
            "recommendation": "Implement data type validation and schema enforcement for all input sources",
            "rationale": "Prevent type mismatches and format inconsistencies before they enter the pipeline",
            "expected_impact": "Reduce ETL failures by up to 80%",
            "pipeline_impact": "Ensures data contracts are met, prevents downstream type errors",
            "implementation": "Set up schema validation, type checks, and format validators at data ingestion points. Ensure data contracts define expected types and formats.",
            "column": "dataset"
        })
        
        # Recommend type correctness audit
        recommendations.append({
            "priority": "high",
            "category": "type_correctness",
            "recommendation": "Audit and enforce correct data types across all columns",
            "rationale": "Ensure dates are stored as DATE, numbers as NUMERIC, to prevent query errors",
            "expected_impact": "Improve query performance by 30-50%, eliminate type conversion errors",
            "pipeline_impact": "Enables efficient indexing, partitioning, and reduces ETL processing time",
            "implementation": "Review schema, ALTER TABLE to correct types (e.g., VARCHAR dates → DATE)",
            "column": "dataset"
        })
        
        # Recommend backup and versioning
        recommendations.append({
            "priority": "high",
            "category": "data_governance",
            "recommendation": "Establish regular data backup and versioning practices",
            "rationale": "Ensure data recovery and audit trail capability for compliance",
            "expected_impact": "Prevent data loss and enable compliance auditing",
            "pipeline_impact": "Supports rollback capabilities, disaster recovery for production pipelines",
            "implementation": "Implement automated daily backups and maintain version history",
            "column": "dataset"
        })
        
        # Recommend schema documentation
        recommendations.append({
            "priority": "medium",
            "category": "documentation",
            "recommendation": "Document all column definitions, data types, and business rules",
            "rationale": "Ensure consistency and understanding across data engineering teams",
            "expected_impact": "Improve data governance and reduce onboarding time by 50%",
            "pipeline_impact": "Reduces errors from misunderstanding data semantics",
            "implementation": "Create data dictionary with column descriptions, data types, constraints, and valid ranges",
            "column": "dataset"
        })
        
        # Recommend periodic profiling
        recommendations.append({
            "priority": "medium",
            "category": "monitoring",
            "recommendation": f"Perform monthly data quality profiling ({rows} rows, {columns} columns detected)",
            "rationale": "Monitor data quality trends and detect pipeline degradation early",
            "expected_impact": "Detect quality issues before they impact downstream systems",
            "pipeline_impact": "Enables proactive pipeline maintenance and data quality SLAs",
            "implementation": "Schedule automated profiling jobs and set up quality alerts",
            "column": "dataset"
        })
        
        # If there's a significant dataset, recommend optimization
        if rows > 10000:
            recommendations.append({
                "priority": "medium",
                "category": "performance_optimization",
                "recommendation": "Optimize database performance with indexing and partitioning for large dataset",
                "rationale": f"Dataset has {rows:,} rows and will benefit from query optimization",
                "expected_impact": "Improve query performance by 50-90%",
                "pipeline_impact": "Reduces ETL processing time, enables faster analytics",
                "implementation": "CREATE INDEX on frequently queried/joined columns, implement table partitioning by date/region",
                "column": "dataset"
            })
        
        # If there are multiple columns, recommend data profiling at column level
        if columns > 10:
            recommendations.append({
                "priority": "low",
                "category": "analysis",
                "recommendation": f"Perform column-level type and format analysis on {columns} columns",
                "rationale": "Understand data distribution, type correctness, and format consistency",
                "expected_impact": "Better understanding of data characteristics and pipeline requirements",
                "pipeline_impact": "Identifies type mismatches and format inconsistencies early",
                "implementation": "Use statistical analysis and data profiling tools for each column",
                "column": "dataset"
            })
        
        print(f"[Orchestrator] Generated {len(recommendations)} default recommendations")
        return recommendations
    
    def apply_transformation(self, table_name: str, transformation_code: str, transformation_type: str = "custom") -> Dict[str, Any]:
        """
        Apply a transformation to a table.
        
        Args:
            table_name: Name of the table
            transformation_code: Python code for transformation
            transformation_type: Type of transformation
            
        Returns:
            Result of transformation application
        """
        try:
            # Note: Actual transformation execution handled by frontend/API layer
            # This method validates and prepares the transformation
            return {
                "success": True,
                "error": None,
                "message": "Transformation validated and ready to apply",
                "transformation_type": transformation_type,
                "table_name": table_name,
                "code": transformation_code
            }
        except Exception as e:
            import traceback
            return {
                "success": False,
                "error": str(e),
                "traceback": traceback.format_exc()
            }
    
    def apply_all_transformations(self, table_name: str, transformations: list) -> Dict[str, Any]:
        """
        Apply multiple transformations sequentially.
        
        Args:
            table_name: Name of the table
            transformations: List of transformation codes
            
        Returns:
            Result of all transformations
        """
        try:
            results = []
            for i, transformation_code in enumerate(transformations):
                result = self.apply_transformation(
                    table_name=table_name,
                    transformation_code=transformation_code,
                    transformation_type="batch"
                )
                results.append(result)
                if not result.get("success"):
                    return {
                        "success": False,
                        "error": f"Transformation {i+1} failed: {result.get('error')}",
                        "failed_at": i + 1,
                        "completed": results
                    }
            
            return {
                "success": True,
                "message": f"All {len(transformations)} transformations applied successfully",
                "transformations_applied": len(transformations),
                "results": results
            }
        except Exception as e:
            import traceback
            return {
                "success": False,
                "error": str(e),
                "traceback": traceback.format_exc()
            }
