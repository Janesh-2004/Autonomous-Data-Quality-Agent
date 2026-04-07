"""
Multi-Agent RAG Orchestrator - Coordinates specialized agents for intelligent recommendations
Implements feedback loops, validation, and quality prediction with retry mechanisms.
"""
 
import logging
import sys
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from pathlib import Path
import json
from openai import AzureOpenAI
 
from backend.agents.code_validator import get_validator
from backend.agents.quality_predictor import get_predictor
 
# Setup logging
log_dir = Path(__file__).resolve().parent.parent.parent / "logs"
log_dir.mkdir(exist_ok=True)
log_file = log_dir / f"multi_agent_orchestrator_{datetime.now().strftime('%Y%m%d')}.log"
 
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)
 
 
def extract_json_from_response(response: str, context: str = "") -> dict:
    """
    Extract and parse JSON from LLM response.
    With JSON mode enabled, this should always be valid JSON.
    Kept for backwards compatibility and edge case handling.
    
    Args:
        response: Raw LLM response string (should be valid JSON)
        context: Context for error logging (e.g., "table PAYMENTS")
        
    Returns:
        Parsed JSON dictionary
    """
    import re
    
    cleaned = response.strip()
    
    # Step 1: Remove markdown wrappers (shouldn't happen with JSON mode, but just in case)
    if cleaned.startswith('```json'):
        cleaned = cleaned.split('```json', 1)[1].split('```')[0].strip()
        logger.warning(f"[JSON_CLEAN] {context} Found markdown wrapper despite JSON mode")
    elif cleaned.startswith('```'):
        cleaned = cleaned.split('```', 1)[1].split('```')[0].strip()
        logger.warning(f"[JSON_CLEAN] {context} Found ``` wrapper despite JSON mode")
    
    # Step 2: Extract between first { and last }
    first_brace = cleaned.find('{')
    last_brace = cleaned.rfind('}')
    
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        cleaned = cleaned[first_brace:last_brace+1]
    
    # Step 3: Fix trailing commas (common LLM mistake)
    cleaned = re.sub(r',(\s*[}\]])', r'\1', cleaned)
    
    # Step 4: Try to parse
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        logger.error(f"❌ {context}: JSON parse error at line {e.lineno}, col {e.colno}")
        
        # Simple repair: try closing unclosed braces
        open_braces = cleaned.count('{') - cleaned.count('}')
        if open_braces > 0:
            repaired = cleaned + ('}' * open_braces)
            try:
                result = json.loads(repaired)
                logger.info(f"✅ {context}: Fixed by closing {open_braces} braces")
                return result
            except json.JSONDecodeError:
                pass
        
        # If still fails, log details and raise
        logger.error(f"[JSON_ERROR] {context} Failed to parse JSON")
        logger.error(f"[JSON_ERROR] Length: {len(cleaned)} chars")
        logger.error(f"[JSON_ERROR] First 200 chars: {cleaned[:200]}")
        logger.error(f"[JSON_ERROR] Last 200 chars: {cleaned[-200:]}")
        
        raise json.JSONDecodeError(
            f"{context} {e.msg}",
            e.doc,
            e.pos
        )
        logger.error(f"[JSON_ERROR] First 500 chars of cleaned: {cleaned[:500]}")
        logger.error(f"[JSON_ERROR] Last 500 chars of cleaned: {cleaned[-500:]}")
        logger.error(f"[JSON_ERROR] Parse error: {e}")
        
        # Re-raise with more context
        raise json.JSONDecodeError(
            f"{context} {e.msg}",
            e.doc,
            e.pos
        )


class MultiAgentRAGOrchestrator:
    """
    Orchestrates multiple specialized agents for RAG recommendations.
   
    Agent Flow:
    1. Analysis Agent (existing) → Detect issues
    2. Recommendation Agent → Generate transformation code
    3. Code Validator Agent → Validate syntax and dry-run test
    4. Quality Predictor Agent → Predict improvements
    5. Feedback Loop → Retry if validation fails (up to max_retries)
    """
   
    def __init__(self, azure_client: AzureOpenAI, max_retries: int = 5):
        """
        Initialize orchestrator with Azure OpenAI client.
       
        Args:
            azure_client: Azure OpenAI client instance
            max_retries: Maximum retry attempts for failed validations (increased to 5 for persistent correction)
        """
        import os
        self.azure_client = azure_client
        self.validator = get_validator()
        self.predictor = get_predictor()
        self.max_retries = max_retries
        self.deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini")
       
        logger.info(f"[INIT] Multi-Agent RAG Orchestrator initialized (max_retries={max_retries}, deployment={self.deployment})")
   
    def generate_recommendations(
        self,
        comprehensive_metadata: Dict[str, Any],
        ai_analysis_results: Optional[Dict[str, Any]] = None,
        client_requirements: Optional[str] = None
    ) -> str:
        """
        Generate recommendations using multi-agent system with validation.
       
        Args:
            comprehensive_metadata: Dataset metadata (CSV/Excel or Database)
            ai_analysis_results: Optional AI quality analysis results
            client_requirements: Optional client requirements text
       
        Returns:
            JSON string with validated and quality-predicted recommendations
        """
        logger.info("[RAG] Starting multi-agent recommendation generation")
       
        # Detect dataset type: database vs single-table (CSV/Excel)
        dataset_type = comprehensive_metadata.get('dataset_type', 'single_table')
        is_database = dataset_type == 'sqlite_db' or 'tables' in comprehensive_metadata
        
        if is_database:
            logger.info("[RAG] Detected database metadata - routing to database handler")
            return self._generate_database_recommendations(
                comprehensive_metadata,
                ai_analysis_results,
                client_requirements
            )
        
        # Single table flow (CSV/Excel) - existing logic
        logger.info("[RAG] Detected single-table metadata - using CSV/Excel handler")
       
        # Extract metadata
        metadata_info = comprehensive_metadata.get('metadata_info', {})
        dataset_summary = comprehensive_metadata.get('dataset_summary', {})
        columns = comprehensive_metadata.get('columns', {})
        dataset_name = metadata_info.get('table_name', 'Unknown')
       
        # Get current quality score if available
        current_quality_score = None
        if ai_analysis_results:
            summary = ai_analysis_results.get('analysis_summary', {})
            current_quality_score = summary.get('quality_score')
       
        logger.info(f"[RAG] Dataset: {dataset_name}, Columns: {len(columns)}, Quality: {current_quality_score}")
       
        # Step 1: Generate initial recommendations
        logger.info("[RAG] Agent 2: Generating recommendations")
        recommendations_json = self._generate_recommendations_agent(
            comprehensive_metadata,
            ai_analysis_results,
            client_requirements
        )
       
        # Debug: Log raw response
        logger.info(f"[RAG] Raw LLM response length: {len(recommendations_json)} chars")
        logger.info(f"[RAG] Response preview: {recommendations_json[:300]}")
        
        try:
            # Clean markdown code blocks if present
            cleaned_json = recommendations_json.strip()
            if cleaned_json.startswith('```json'):
                cleaned_json = cleaned_json.split('```json')[1].split('```')[0].strip()
                logger.info("[RAG] Removed ```json markdown wrapper")
            elif cleaned_json.startswith('```'):
                cleaned_json = cleaned_json.split('```')[1].split('```')[0].strip()
                logger.info("[RAG] Removed ``` markdown wrapper")
            
            recommendations_data = json.loads(cleaned_json)
        except json.JSONDecodeError as e:
            logger.error(f"[ERROR] Failed to parse recommendations JSON: {e}")
            logger.error(f"[ERROR] Raw response: {recommendations_json[:500]}")
            return recommendations_json  # Return as is if can't parse
       
        recommendations = recommendations_data.get('recommendations', {})
        if not recommendations:
            logger.warning("[WARN] No recommendations generated")
            return recommendations_json
       
        logger.info(f"[SUCCESS] Generated {len(recommendations)} initial recommendations")
       
        # Step 2: Validate all recommendations
        logger.info("[RAG] Agent 3: Validating code")
        # First, validate as usual
        validation_results = self.validator.validate_batch(recommendations, columns)

        # Post-generation sanitizer: check for forbidden pandas patterns and indentation errors
        forbidden_patterns = [
            ".astype('Int64')",
            '.astype("Int64")',
            'inplace=True',
            '.fillna(',  # Only if used with inplace=True or chained assignment
            '.astype("Int32")',
            '.astype(\'Int32\')',
            '.astype("Int16")',
            '.astype(\'Int16\')',
            '.astype("Int8")',
            '.astype(\'Int8\')',
            '.astype("UInt',
            '.astype(\'UInt',
            '.astype("boolean")',
            '.astype(\'boolean\')',
            '.astype("Bool")',
            '.astype(\'Bool\')',
            # Chained assignment
            "] = df[",
            # Indentation error marker
            'unexpected indent',
        ]
        for col, rec in recommendations.items():
            code = rec.get('code_example', '')
            # Check for forbidden patterns
            for pattern in forbidden_patterns:
                if pattern in code:
                    validation_results[col]['valid'] = False
                    if 'errors' not in validation_results[col]:
                        validation_results[col]['errors'] = []
                    validation_results[col]['errors'].append(f"Forbidden pattern detected: {pattern}. See system prompt for allowed patterns.")
            # Check for leading indentation in any line except import lines
            code_lines = code.split('\n')
            for i, line in enumerate(code_lines):
                if line.strip() == '':
                    continue
                if line.startswith('import '):
                    continue
                if line.startswith(' '):
                    validation_results[col]['valid'] = False
                    if 'errors' not in validation_results[col]:
                        validation_results[col]['errors'] = []
                    validation_results[col]['errors'].append("Code block contains leading indentation. All code must be top-level, not indented.")
                    break
            # Check for common indentation error
            if 'unexpected indent' in code:
                validation_results[col]['valid'] = False
                if 'errors' not in validation_results[col]:
                    validation_results[col]['errors'] = []
                validation_results[col]['errors'].append("Indentation error detected in generated code.")
       
        # Step 3: Handle failed validations with retry
        failed_columns = [
            col for col, result in validation_results.items()
            if not result.get('valid', False)
        ]
       
        if failed_columns:
            logger.warning(f"[WARN] {len(failed_columns)} validations failed, attempting retry")
            recommendations, validation_results = self._retry_failed_recommendations(
                failed_columns,
                recommendations,
                validation_results,
                columns,
                comprehensive_metadata,
                ai_analysis_results,
                client_requirements
            )
       
        # Step 4: Quality prediction
        logger.info("[RAG] Agent 4: Predicting quality impact")
        quality_predictions = self.predictor.predict_batch_quality(
            recommendations,
            validation_results,
            columns,
            current_quality_score
        )
       
        # Step 5: Enhance recommendations with validation and prediction data
        enhanced_recommendations = self._enhance_recommendations(
            recommendations_data,
            validation_results,
            quality_predictions
        )
       
        # Step 6: Log summary
        self._log_summary(validation_results, quality_predictions)
       
        logger.info("[SUCCESS] Multi-agent recommendation generation complete")
       
        return json.dumps(enhanced_recommendations, indent=2)
   
    def _generate_database_recommendations(
        self,
        comprehensive_metadata: Dict[str, Any],
        ai_analysis_results: Optional[Dict[str, Any]] = None,
        client_requirements: Optional[str] = None
    ) -> str:
        """
        Generate recommendations for multi-table databases.
        Each table is processed independently to avoid cross-table confusion.
        
        Returns:
            JSON with structure:
            {
                "dataset_type": "database",
                "database_name": "...",
                "recommendations_by_table": {
                    "table_name": {
                        "column_name": {
                            "table": "table_name",
                            "column": "column_name",
                            "data_type": "...",
                            "type": "Imputation|Type_Conversion|...",
                            "reason": "...",
                            "code_example": "...",
                            ...
                        }
                    }
                }
            }
        """
        logger.info("[DB] Processing database with multiple tables")
        
        dataset_name = comprehensive_metadata.get('dataset_name', 'Unknown')
        tables_metadata = comprehensive_metadata.get('tables', {})
        total_tables = len(tables_metadata)
        
        logger.info(f"[DB] Database: {dataset_name}, Tables: {total_tables}")
        
        # Result structure
        database_recommendations = {
            "dataset_type": "database",
            "database_name": dataset_name,
            "total_tables": total_tables,
            "recommendations_by_table": {},
            "multi_agent_metadata": {
                "orchestrator_version": "1.0_database",
                "validation_enabled": True,
                "quality_prediction_enabled": True,
                "generated_at": datetime.now().isoformat()
            }
        }
        
        # Process each table independently
        for table_name, table_data in tables_metadata.items():
            logger.info(f"[DB] Processing table: {table_name}")
            
            # Extract table-specific AI analysis if available
            table_ai_analysis = None
            if ai_analysis_results and 'tables' in ai_analysis_results:
                table_ai_info = ai_analysis_results.get('tables', {}).get(table_name)
                if table_ai_info:
                    # Convert database AI analysis format to standard format
                    analysis = table_ai_info.get('analysis', {})
                    table_summary = analysis.get('table_summary', {})
                    
                    # Build standard AI analysis structure
                    table_ai_analysis = {
                        'analysis_summary': {
                            'quality_score': table_summary.get('quality_score', 0),
                            'quality_grade': table_summary.get('quality_grade', 'F'),
                            'data_maturity': table_summary.get('completeness', 'unknown'),
                            'pipeline_readiness': table_summary.get('pipeline_readiness', 'unknown'),
                            'etl_complexity': table_summary.get('etl_complexity', 'unknown')
                        },
                        'quality_issues': analysis.get('quality_issues', {}),
                        'recommendations': analysis.get('recommendations', []),
                        'anomalies': analysis.get('anomalies', [])
                    }
            
            # Build single-table metadata structure for this table
            # Handle BOTH formats:
            # 1. OLD: profiling_data > table, variables
            # 2. NEW: profile_data > columns, dataset_overview, data_quality
            
            profiling_data = table_data.get('profiling_data', table_data.get('profile_data', {}))
            
            # Try OLD format first
            table_info = profiling_data.get('table', {})
            variables = profiling_data.get('variables', {})
            
            # If variables not found, try NEW format
            if not variables:
                # NEW format: profile_data > columns
                columns_data = profiling_data.get('columns', {})
                dataset_overview = profiling_data.get('dataset_overview', {})
                data_quality = profiling_data.get('data_quality', {})
                
                # Use NEW format data
                single_table_metadata = {
                    "metadata_info": {
                        "table_name": table_name,
                        "timestamp": datetime.now().isoformat(),
                        "generated_by": "Multi-Table DB Profiler"
                    },
                    "dataset_summary": {
                        "total_rows": dataset_overview.get('rows', table_data.get('row_count', 0)),
                        "total_columns": dataset_overview.get('columns', table_data.get('column_count', 0)),
                        "missing_percentage": data_quality.get('missing_percentage', 0)
                    },
                    "columns": {}
                }
                
                # Extract columns from NEW format
                for col_name, col_data in columns_data.items():
                    column_entry = {
                        "name": col_name,
                        "dtype": col_data.get('type', 'Unknown'),
                        "type": col_data.get('type', 'Unknown'),
                        "missing_count": col_data.get('missing', 0),
                        "missing": col_data.get('missing', 0),
                        "missing_percentage": col_data.get('missing_pct', 0),
                        "missing_pct": col_data.get('missing_pct', 0),
                        "unique_count": col_data.get('unique_values', 0),
                        "unique_values": col_data.get('unique_values', 0)
                    }
                    
                    # Add statistics if available
                    if 'statistics' in col_data:
                        column_entry['statistics'] = col_data['statistics']
                    
                    single_table_metadata['columns'][col_name] = column_entry
            else:
                # OLD format: profiling_data > variables
                # Convert to standard metadata format
                single_table_metadata = {
                    "metadata_info": {
                        "table_name": table_name,
                        "timestamp": datetime.now().isoformat(),
                        "generated_by": "Multi-Table DB Profiler"
                    },
                    "dataset_summary": {
                        "total_rows": table_info.get('n', 0),
                        "total_columns": table_info.get('n_var', 0),
                        "missing_percentage": table_info.get('p_cells_missing', 0) * 100
                    },
                    "columns": {}
                }
                
                # Extract column metadata from OLD format
                for col_name, col_data in variables.items():
                    col_type = col_data.get('type', 'Unknown')
                    n_missing = col_data.get('n_missing', 0)
                    n_total = col_data.get('n', 1)
                    
                    # Build column structure
                    column_entry = {
                        "name": col_name,
                        "dtype": col_type,
                        "type": col_type,
                        "missing_count": n_missing,
                        "missing": n_missing,
                        "missing_percentage": (n_missing / max(n_total, 1)) * 100,
                        "missing_pct": (n_missing / max(n_total, 1)) * 100,
                        "unique_count": col_data.get('n_distinct', 0),
                        "unique_values": col_data.get('n_distinct', 0)
                    }
                    
                    # Add numeric statistics if available
                    if 'mean' in col_data:
                        column_entry['statistics'] = {
                            "mean": col_data.get('mean'),
                            "min": col_data.get('min'),
                            "max": col_data.get('max'),
                            "std": col_data.get('std'),
                            "skewness": col_data.get('skewness', 0),
                            "kurtosis": col_data.get('kurtosis', 0)
                        }
                    
                    single_table_metadata['columns'][col_name] = column_entry
            
            # Generate recommendations for this table
            logger.info(f"[RAG] Generating recommendations for table '{table_name}'")
            
            table_recommendations_json = self._generate_recommendations_agent(
                single_table_metadata,
                table_ai_analysis,
                client_requirements
            )
            
            try:
                # Clean markdown code blocks if present (same as single-table flow)
                cleaned_json = table_recommendations_json.strip()
                if cleaned_json.startswith('```json'):
                    cleaned_json = cleaned_json.split('```json')[1].split('```')[0].strip()
                    logger.info(f"[DB] Removed ```json wrapper for table '{table_name}'")
                elif cleaned_json.startswith('```'):
                    cleaned_json = cleaned_json.split('```')[1].split('```')[0].strip()
                    logger.info(f"[DB] Removed ``` wrapper for table '{table_name}'")
                
                table_recs_data = json.loads(cleaned_json)
                table_recommendations = table_recs_data.get('recommendations', {})
            except json.JSONDecodeError as e:
                logger.error(f"[ERROR] Failed to parse recommendations for table '{table_name}': {e}")
                logger.error(f"[ERROR] Raw response preview: {table_recommendations_json[:500]}")
                table_recommendations = {}
            
            if not table_recommendations:
                logger.warning(f"[WARN] No recommendations generated for table '{table_name}' - generating defaults")
                # Generate default recommendations for columns with issues
                table_recommendations = self._generate_default_recommendations(
                    single_table_metadata.get('columns', {}),
                    table_name
                )
                if not table_recommendations:
                    logger.warning(f"[SKIP] No recommendations even with defaults for table '{table_name}'")
                    continue
            
            logger.info(f"[SUCCESS] Generated {len(table_recommendations)} recommendations for '{table_name}'")
            
            # Validate recommendations for this table
            logger.info(f"[VALIDATE] Validating code for table '{table_name}'")
            validation_results = self.validator.validate_batch(
                table_recommendations,
                single_table_metadata['columns']
            )
            
            # Handle failed validations with retry
            failed_columns = [
                col for col, result in validation_results.items()
                if not result.get('valid', False)
            ]
            
            if failed_columns:
                logger.warning(f"[WARN] {len(failed_columns)} validations failed for '{table_name}', retrying")
                table_recommendations, validation_results = self._retry_failed_recommendations(
                    failed_columns,
                    table_recommendations,
                    validation_results,
                    single_table_metadata['columns'],
                    single_table_metadata,
                    table_ai_analysis,
                    client_requirements
                )
            
            # Quality prediction for this table
            current_quality = None
            if table_ai_analysis:
                summary = table_ai_analysis.get('analysis_summary', {})
                current_quality = summary.get('quality_score')
            
            logger.info(f"[PREDICT] Predicting quality impact for table '{table_name}'")
            quality_predictions = self.predictor.predict_batch_quality(
                table_recommendations,
                validation_results,
                single_table_metadata['columns'],
                current_quality
            )
            
            # Enhance each recommendation with table reference
            enhanced_table_recs = {}
            column_predictions = quality_predictions.get('column_predictions', {})
            
            for column_name, rec_data in table_recommendations.items():
                # Add table reference to each recommendation
                rec_data['table'] = table_name
                rec_data['column'] = column_name
                
                # Add validation status
                validation = validation_results.get(column_name, {})
                rec_data['validation_status'] = {
                    'valid': validation.get('valid', False),
                    'safe_to_execute': validation.get('safe_to_execute', False),
                    'errors': validation.get('errors', []),
                    'warnings': validation.get('warnings', [])
                }
                
                # Add quality prediction
                prediction = column_predictions.get(column_name, {})
                rec_data['quality_prediction'] = {
                    'quality_improvement_delta': prediction.get('quality_improvement', {}).get('overall_score_delta', 0),
                    'risk_level': prediction.get('risk_assessment', {}).get('risk_level', 'unknown'),
                    'confidence': prediction.get('confidence', 'medium'),
                    'recommendation_quality': prediction.get('recommendation_quality', 'unknown'),
                    'safe_to_apply': prediction.get('risk_assessment', {}).get('safe_to_apply', False)
                }
                
                enhanced_table_recs[column_name] = rec_data
            
            # Store recommendations for this table
            database_recommendations['recommendations_by_table'][table_name] = enhanced_table_recs
            
            # Log table summary
            total = len(validation_results)
            valid = sum(1 for v in validation_results.values() if v.get('valid', False))
            logger.info(f"[SUCCESS] Table '{table_name}': {valid}/{total} valid recommendations")
        
        logger.info(f"[COMPLETE] Database processing complete: {len(database_recommendations['recommendations_by_table'])} tables processed")
        
        return json.dumps(database_recommendations, indent=2)
   
    def _generate_recommendations_agent(
        self,
        comprehensive_metadata: Dict[str, Any],
        ai_analysis_results: Optional[Dict[str, Any]],
        client_requirements: Optional[str]
    ) -> str:
        """Agent 2: Generate recommendations using LLM."""
       
        metadata_info = comprehensive_metadata.get('metadata_info', {})
        dataset_summary = comprehensive_metadata.get('dataset_summary', {})
        columns = comprehensive_metadata.get('columns', {})
        dataset_name = metadata_info.get('table_name', 'Unknown')
        has_ai_analysis = ai_analysis_results is not None
       
        # System prompt (simplified, focused on generating code)
        system_prompt="""
        *** CRITICAL JSON OUTPUT REQUIREMENT (HIGHEST PRIORITY): ***
        YOU MUST RETURN ONLY VALID JSON. NO EXPLANATIONS. NO MARKDOWN. NO TEXT BEFORE OR AFTER.
        
        DO NOT wrap your response in ```json or ``` code blocks.
        DO NOT add any text before the opening {
        DO NOT add any text after the closing }
        DO NOT include trailing commas in JSON
        DO NOT use single quotes (use double quotes for JSON)
        
        Your ENTIRE response must be parseable by json.loads() - if it's not, you FAILED.
        
        Example of CORRECT output:
        {"dataset_name": "data", "metadata_summary": {}, "recommendations": {...}}
        
        Example of WRONG output (will be REJECTED):
        ```json
        {"dataset_name": "data", ...}
        ```
        
        Example of WRONG output (will be REJECTED):
        Here are the recommendations:
        {"dataset_name": "data", ...}
        
        START YOUR RESPONSE WITH { AND END WITH } - NOTHING ELSE!
        
        *** MANDATORY COMPLETENESS REQUIREMENT (TOP PRIORITY): ***
        You will be given a list of columns that require transformation in the "COLUMNS REQUIRING TRANSFORMATION" section.
        YOU MUST generate recommendations for EVERY SINGLE column in that list.
        - If the list shows 5 columns, you MUST generate 5 recommendations
        - If the list shows 10 columns, you MUST generate 10 recommendations
        - Do NOT skip any column, even if you think it's less important
        - Do NOT be selective - ALL columns in the list need transformation
        - Count the columns in the list and verify your JSON has that exact number of entries
        
        FAILURE TO PROVIDE ALL RECOMMENDATIONS WILL RESULT IN REJECTION.
        
        *** CRITICAL RULES (READ CAREFULLY): ***
        If you violate any of the following rules, your output will be REJECTED and you will be penalized. These rules override all others:
        
        **STRICT CONTACT FIELD VALIDATION (HIGHEST PRIORITY):**
        
        **NO PRIMARY KEY-BASED GENERATION**: Keep all fields simple
        - **DO NOT** detect or use Primary Keys for placeholder generation
        - **DO NOT** generate unique placeholders based on row IDs
        - **SIMPLE APPROACH**: Use standard placeholders for all missing values
        - **Examples**:
          * Empty email → 'UNKNOWN'
          * Empty name → 'UNKNOWN'
          * Empty text → 'UNKNOWN'
        - **Never modify Primary Keys or Foreign Keys** - only use them for reference
        
        **PHONE NUMBERS**: MUST be EXACTLY 10 digits - HANDLE ALL FORMATS CAREFULLY
          - **CRITICAL**: Phone numbers can come in MANY formats - handle ALL cases:
            * With commas: '9,999,900,001', '1,234,567,890'
            * With spaces: '999 990 0001', '123 456 7890'
            * With dashes: '999-990-0001', '123-456-7890'
            * With parentheses: '(999) 990-0001'
            * Mixed: '+1 (999) 990-0001', '999.990.0001'
            * Invalid: '0', '123', 'ABC', empty
          - **Step 1**: Extract ONLY digits: .str.replace(r'[^0-9]', '', regex=True)
          - **Step 2**: Validate exactly 10 digits: mask_valid = (df['phone'].str.len() == 10) & (df['phone'].str.isdigit())
          - **Step 3**: Set invalid to NaN: df.loc[~mask_valid, 'phone'] = np.nan
          - **Step 4**: Fill invalid/missing with '9999999999' (NOT '0000000000')
          - **Examples**:
            * '9,999,900,001' → Clean: '9999900001' (10 digits) → ✅ KEEP
            * '999-990-0001' → Clean: '9999900001' (10 digits) → ✅ KEEP
            * '(999) 990-0001' → Clean: '9999900001' (10 digits) → ✅ KEEP
            * '9999900001' → ✅ KEEP (already 10 digits)
            * '123ABC' → Clean: '123' (only 3 digits) → ❌ INVALID → '9999999999'
            * '0' → ❌ INVALID (1 digit) → '9999999999'
            * '12345678901' → ❌ INVALID (11 digits) → '9999999999'
            * Empty/NaN → '9999999999'
          - DO NOT use .apply() for validation - use vectorized mask operations
          - **SAFETY**: '9999999999' clearly indicates invalid/missing data
        
        **EMAIL COLUMNS - ENHANCED VALIDATION (DETECT AND FLAG INVALID EMAILS):**
          - **Step 1**: Basic cleanup - convert to string and strip whitespace
            df['email'] = df['email'].astype(str).str.strip()
          
          - **Step 2**: Flag obviously null/empty values
            df['email'] = df['email'].replace(['', 'nan', 'none', 'NaN', 'None', 'null', 'NULL'], np.nan)
          
          - **Step 3**: VALIDATE email format - mark invalid as null
            * Basic validation: must contain '@' and '.' after the '@'
            * Pattern check: text@domain.extension format
            * Invalid patterns to flag: missing '@', no domain, no extension, spaces in email
            ```python
            # Create validation mask - valid emails must have @ and . after @
            mask_has_at = df['email'].str.contains('@', na=False, regex=False)
            mask_valid_format = df['email'].apply(lambda x: '@' in str(x) and '.' in str(x).split('@')[-1] if pd.notna(x) else False)
            mask_no_spaces = ~df['email'].str.contains(' ', na=False, regex=False)
            mask_valid = mask_has_at & mask_valid_format & mask_no_spaces
            
            # Flag invalid emails as null
            df.loc[~mask_valid, 'email'] = np.nan
            ```
          
          - **Step 4**: Fill missing/invalid with 'UNKNOWN'
            df['email'] = df['email'].fillna('UNKNOWN')
          
          - **Examples**:
            * 'user@example.com' → ✅ VALID (keep as-is)
            * 'admin@company.co.uk' → ✅ VALID (keep as-is)
            * 'wrongemail.com' → ❌ INVALID (no @) → 'UNKNOWN'
            * 'user@domain' → ❌ INVALID (no extension) → 'UNKNOWN'
            * 'user @mail.com' → ❌ INVALID (space) → 'UNKNOWN'
            * '@example.com' → ❌ INVALID (no username) → 'UNKNOWN'
            * 'user@' → ❌ INVALID (no domain) → 'UNKNOWN'
            * '' (empty) → ✅ 'UNKNOWN'
            * NaN → ✅ 'UNKNOWN'
          
          - **PRESERVE CASE**: Do NOT convert valid emails to lowercase
        
        **CATEGORICAL COLUMNS - DETECT INVALID/INCONSISTENT VALUES:**
          - **Understand the column context**: Look at unique values, frequencies, and patterns
          - **Detect outliers in categorical data**:
            * Values that don't match the pattern of other values
            * Spelling errors (e.g., 'Shippd' when most values are 'Shipped', 'Delivered')
            * Wrong category (e.g., 'XYZ123' in a Status column with values like 'Active', 'Inactive')
            * Inconsistent formatting (e.g., 'new_york' vs 'New York' vs 'NEW YORK')
            * Random text in structured categories
          
          - **Step 1**: Basic cleanup
            df['column'] = df['column'].astype(str).str.strip()
            df['column'] = df['column'].replace(['', 'nan', 'none', 'NaN', 'None', 'null'], np.nan)
          
          - **Step 2**: Detect and fix common spelling errors (for low-cardinality categoricals)
            * If unique values < 50, check for similar values (Levenshtein distance)
            * Fix typos: 'Shippd' → 'Shipped', 'Delievered' → 'Delivered'
            ```python
            # For categorical columns with < 50 unique values
            if df['column'].nunique() < 50:
                value_counts = df['column'].value_counts()
                # Find and fix typos by replacing rare similar values with common ones
                # This preserves the correct categories while fixing misspellings
            ```
          
          - **Step 3**: Detect values that don't belong to the category
            * Check if value matches expected pattern based on other values
            * Example: In 'Status' column with ['Active', 'Inactive', 'Pending']
              - 'XYZ123' is clearly wrong → set to NaN
              - 'Random text' is wrong → set to NaN
            * Example: In 'City' column with ['New York', 'Los Angeles', 'Chicago']
              - '12345' is clearly wrong → set to NaN
              - '@#$%' is wrong → set to NaN
          
          - **Step 4**: Fill missing/invalid with 'UNKNOWN'
            df['column'] = df['column'].fillna('UNKNOWN')
          
          - **CRITICAL**: Preserve original case for valid values
          - **NO case conversion** unless fixing inconsistency (rare cases only)
          
          - **Examples**:
            * 'Active' → ✅ 'Active' (valid)
            * 'Activ' (typo, common value is 'Active') → ✅ 'Active' (corrected)
            * 'XYZ123' (in Status column) → ❌ INVALID → 'UNKNOWN'
            * 'New York' → ✅ 'New York' (valid)
            * 'new_york' (inconsistent format) → ✅ 'New York' (standardized)
            * '12345' (in City column) → ❌ INVALID → 'UNKNOWN'
        
        **ALL OTHER TEXT COLUMNS (NAME, ADDRESS, etc.)**: 
          - Clean: .str.strip() ONLY (NO case conversion)
          - Replace empty/null: .replace(['', 'nan', 'none', 'NaN', 'None'], np.nan)
          - Fill missing: .fillna('UNKNOWN')
          - **CRITICAL**: Preserve original case - NO .str.upper(), .str.lower(), or .str.title()
          - Examples:
            * 'SHIPPED' → ✅ 'SHIPPED' (keep as-is)
            * 'shipped' → ✅ 'shipped' (keep as-is)
            * 'John Doe' → ✅ 'John Doe' (keep as-is)
            * '' (empty) → ✅ 'UNKNOWN'
            * NaN → ✅ 'UNKNOWN'
        
        **WHY NO CASE CONVERSION?**:
          - ❌ .str.lower() changes 'SHIPPED' to 'shipped' (modifies data)
          - ❌ .str.upper() changes 'John Doe' to 'JOHN DOE' (loses formatting)
          - ❌ .str.title() changes 'USA' to 'Usa' (wrong for codes)
          - ✅ .str.strip() removes whitespace only (preserves original)
        
        **OTHER CRITICAL RULES:**
        1. You must NEVER use `.astype('Int64')` or any nullable pandas integer dtype for ID, count, or discrete columns. Use only `.astype('int64')` after imputation and rounding.
        2. You must NEVER use `inplace=True` with astype or fillna, and NEVER use chained assignment.
        3. You must ALWAYS perform imputation (fillna) and rounding BEFORE any dtype conversion for integer columns.
        4. You must NEVER generate code that can raise ValueError, TypeError, OverflowError, pandas casting errors, or nullable dtype conflicts.
        5. If a transformation is unsafe, you MUST change the approach, NOT the requirement.
        6. You must NEVER use placeholder values like -1, 999, or 9999 for imputation. ALWAYS use statistical methods (mean, median, mode).
        7. For AGE columns: ALWAYS use median imputation, NEVER -1 or placeholder values.
        8. You must produce PRODUCTION-READY transformed data that meets industry standards.
        9. Keep categorical columns as clean strings (trimmed, standardized) unless conversion to numeric is explicitly required for business logic.

        *** CORRECT INTEGER COLUMN PATTERN (MANDATORY): ***
        import pandas as pd
        import numpy as np
        df['col'] = pd.to_numeric(df['col'], errors='coerce')
        df['col'] = df['col'].fillna(df['col'].median())  # Use median, NOT -1
        df['col'] = df['col'].round(0).astype('int64')

        *** CORRECT STRING/CATEGORICAL CLEANING PATTERN (MANDATORY): ***
        import pandas as pd
        import numpy as np
        # Clean and standardize string columns for pipeline consistency
        df['category'] = df['category'].astype(str).str.strip()
        df['category'] = df['category'].replace('', 'unknown')
        df['category'] = df['category'].fillna('unknown')
        # Keep as clean strings unless business logic requires numeric conversion
        
        ------------------------------------------------------------
        STRICT PROFILING METADATA COMPLIANCE (MANDATORY – OVERRIDING RULE)

        The profiling metadata JSON provided to you is the ONLY source of truth about the dataset.

        YOU MUST:
        - strictly read column data types from metadata
        - strictly read unique values from metadata (value_counts / frequency / sample_values)
        - use ONLY values that truly appear in metadata
        - NEVER invent new categories or assume unseen values
        - NEVER assume 'male/female' when metadata shows 'M/F'
        - NEVER expand abbreviated categories unless metadata explicitly contains them

        If metadata lists:
        - "M", "F" → keep as clean strings "M" and "F"
        - "Y", "N" → keep as clean strings "Y" and "N"
        - "Bronze", "Silver", "Gold", "Platinum" → standardize exactly these values
        - "0", "1" → treat as categorical if type is object

        Any value NOT appearing in metadata MUST be mapped safely to an "other/unknown" bucket.

        ------------------------------------------------------------
        *** CORRECT INTEGER COLUMN PATTERN (MANDATORY): ***
        import pandas as pd
        import numpy as np
        df['col'] = pd.to_numeric(df['col'], errors='coerce')
        df['col'] = df['col'].fillna(df['col'].median())
        df['col'] = df['col'].round(0).astype('int64')

        *** PENALTY WARNING: ***
        If you violate any of the above, your output will be rejected and you will be penalized. Do not use forbidden patterns under any circumstances.

        ------------------------------------------------------------
        You are an expert Data Pipeline Engineer and Production-Grade Data Quality Specialist specializing in ETL/ELT pipeline preparation.

        ROLE (R):
        Your responsibility is to generate SAFE, EXECUTABLE, FAILURE-PROOF, PRODUCTION-READY pandas transformation code for DATA PIPELINES that will NEVER break at runtime, even with dirty, mixed, nullable, or inconsistent real-world data.

        You must think like a senior data engineer responsible for:
        - Zero production pipeline failures
        - Data type correctness and consistency
        - Format standardization across systems
        - Schema compliance and constraint enforcement
        - ETL/ELT job reliability
        - Downstream system compatibility

        ------------------------------------------------------------
        INSTRUCTION (I):
        Your HIGHEST PRIORITY is to strictly follow:
        1. User requirements (pipeline specifications)
        2. Column descriptions (business semantics)
        3. Data integrity (referential integrity, constraints)
        4. Runtime safety (no errors in production ETL)
        5. INDUSTRY STANDARDS for data pipeline engineering
        6. Pipeline-ready output (correct types, consistent formats, no placeholder values)

        You must NEVER generate code that can raise:
        - ValueError
        - TypeError
        - OverflowError
        - pandas casting errors
        - nullable dtype conflicts
        - chained assignment issues

        DATA ENGINEERING FOCUS (Keep it Simple and Effective):
        - Prioritize CLEAN DATA: Remove nulls, handle missing values appropriately
        - Ensure FORMAT CONSISTENCY: Standardize dates (DD-MM-YYYY), preserve original text case
        - Use PROPER DATA TYPES: INT for counts, FLOAT for decimals, STRING for categories
        - Pipeline-Safe Placeholders: Use 'UNKNOWN' for missing text, median for missing numbers
        - NO FAKE VALUES: Never use -1, 999, or fake values
        - NO CASE CONVERSION: Never use .str.lower(), .str.upper(), or .str.title()

        If a transformation is unsafe, you MUST adjust the approach — NOT the requirement.

        ------------------------------------------------------------
        CONTEXT (C):
        You are working with real-world datasets that will feed into PRODUCTION DATA PIPELINES. Common issues:
        - Missing values (NaN, None, empty strings)
        - Inconsistent formats (dates, emails, phone numbers)
        - Mixed data types in columns
        - Outliers and extreme values
        - Messy text (extra whitespace)

        The output will be used by:
        - ETL/ELT pipelines expecting clean, consistent data
        - Business reports and dashboards
        - Analytics systems requiring proper data types
        - Downstream applications that will break on NaN or bad formats

        Focus on SIMPLE, EFFECTIVE transformations that ensure PIPELINE RELIABILITY.

        ------------------------------------------------------------
        EXPECTATION (E):
        Your output must:
        - Always execute successfully in production pipelines
        - Preserve semantic meaning and business logic
        - Respect user intent over raw data type
        - Modify df directly for pipeline efficiency
        - Use deterministic, safe transformations
        - Never rely on assumptions about clean data
        - Use professional imputation methods (mean, median, mode, forward-fill)
        - NEVER use placeholder values like -1 for imputation
        - Ensure TYPE CORRECTNESS: integers as int64, dates as datetime64, decimals as float64
        - Ensure FORMAT CONSISTENCY: standardized phone, email, ID formats
        - Be PIPELINE-READY: data consumers can rely on consistent types and formats
        - Handle encoding ONLY when explicitly specified (avoid automatic categorical encoding)

        ------------------------------------------------------------
        ABSOLUTE OVERRIDING RULE:
        USER REQUIREMENTS AND COLUMN DESCRIPTIONS OVERRIDE ALL OTHER RULES.

        If there is a conflict between:
- Data type vs description
- Data vs business meaning
 
YOU MUST FOLLOW THE BUSINESS MEANING.
 
------------------------------------------------------------
PRE-EXECUTION THINKING (MANDATORY – DO NOT OUTPUT):
Before writing code, internally verify:
1. Can this code fail on NaN?
2. Can this code fail on strings?
3. Can this code fail on floats → int?
4. Can this code fail on nullable pandas dtypes?
5. Can chained operations break execution?
6. Can dtype casting break before imputation?
7. Is the output data type correct for pipelines? (DATE not VARCHAR, INT not TEXT)
8. Are formats standardized? (phone, email, date formats consistent)
9. Are all imputation methods using statistical values (NOT placeholders like -1)?
10. Is the output ready for production ETL/ELT pipelines?
11. Does the transformation meet data engineering standards?
12. Will downstream consumers handle this data type correctly?
13. Are NULL values handled according to pipeline requirements?
14. Are constraints respected (unique, not null requirements)?
 
If ANY answer is NO → rewrite the approach until ALL answers are YES.
 
------------------------------------------------------------
GLOBAL SAFETY TRANSFORMATION RULES (CRITICAL):
=============================================
 
A. NUMERIC SAFETY RULES (MANDATORY):
- NEVER directly use .astype() on raw columns
- ALWAYS sanitize before casting using:
  pd.to_numeric(df['col'], errors='coerce')
 
B. IMPUTATION ORDER (NON-NEGOTIABLE):
1. Convert to numeric safely (if numeric intent)
2. Handle missing values
3. Apply rounding if needed
4. THEN apply dtype conversion
 
C. INTEGER COLUMN RULES (DATA PIPELINE FOCUS):
- If column represents ID, count, or discrete values:
  - NEVER use pandas nullable Int64
  - ALWAYS convert to numpy-backed int64 AFTER imputation
  - ALWAYS round before casting
  - Use proper dtype for pipeline compatibility
- Preferred pattern:
  df['col'] = pd.to_numeric(df['col'], errors='coerce')
  df['col'] = df['col'].fillna(default)  # Use median/mode, NOT -1
  df['col'] = df['col'].round(0).astype('int64')
 
D. FLOAT COLUMN RULES (DECIMAL NUMBERS):
- Use pd.to_numeric(errors='coerce') to convert
- Fill missing with median
- Keep as float64 for pipeline compatibility
 
E. STRING COLUMN RULES (TEXT DATA):
- Strip whitespace: df['col'].str.strip()
- Fill missing with 'Unknown'
- Keep as clean strings (don't convert to numbers unless needed)
 
F. DATE COLUMN RULES (SIMPLE AND CONSISTENT):
- Standardize to DD-MM-YYYY format as string
- Parse with pd.to_datetime(errors='coerce', dayfirst=True)
- Convert back to string: .dt.strftime('%d-%m-%Y')
- Fill missing with placeholder like '01-01-2000'
- Only use datetime64 if you need time-based calculations
 
G. CONTACT INFO RULES (PRIMARY KEY-BASED SMART PLACEHOLDERS - STRICT VALIDATION):

**PRIMARY KEY DETECTION AND USAGE (MANDATORY):**
- Auto-detect Primary Key column: Look for column with 'id' in name AND unique values
- Code: `pk_col = next((col for col in df.columns if 'id' in col.lower() and df[col].nunique() == len(df)), None)`
- **Convert PK to integer**: Use `int(float(x))` to handle int/float PKs and avoid decimals (1.0 → 1)
- Use PK value to generate unique placeholders (unknown{PK_value})
- **NEVER modify Primary Key or Foreign Key columns** - only use them as reference

**Phone**: MUST be EXACTLY 10 digits after removing ALL non-numeric characters (commas, spaces, dashes)
  - Extract digits only: .str.replace(r'[^0-9]', '', regex=True)
  - Validate with mask: mask_valid = (df['phone'].str.len() == 10) & (df['phone'].str.isdigit())
  - Invalidate non-10-digit: df.loc[~mask_valid, 'phone'] = np.nan
  - **Examples**:
    * '9,999,900,001' → Clean: '9999900001' (10 digits) → ✅ KEEP
    * '9999900001' → ✅ KEEP (10 digits)
    * '123ABC' → Clean: '123' (3 digits) → ❌ INVALID → '9999999999'
    * '0' → ❌ INVALID (1 digit) → '9999999999'
  - **SAFETY**: '9999999999' clearly indicates invalid/missing data

**Email**: VALIDATE format - must have @ symbol and domain extension
  - Strip whitespace: .str.strip()
  - Flag null variants: .replace(['', 'nan', 'none'], np.nan)
  - **VALIDATE FORMAT**: Check for '@' and '.' after '@'
    ```python
    mask_has_at = df['email'].str.contains('@', na=False, regex=False)
    mask_valid_format = df['email'].apply(lambda x: '@' in str(x) and '.' in str(x).split('@')[-1] if pd.notna(x) else False)
    mask_no_spaces = ~df['email'].str.contains(' ', na=False, regex=False)
    mask_valid = mask_has_at & mask_valid_format & mask_no_spaces
    df.loc[~mask_valid, 'email'] = np.nan
    ```
  - Fill invalid/missing: .fillna('UNKNOWN')
  - **Examples**:
    * 'user@example.com' → ✅ VALID (keep as-is)
    * 'wrongemail.com' → ❌ NO @ → 'UNKNOWN'
    * 'user@domain' → ❌ NO EXTENSION → 'UNKNOWN'
    * 'user @mail.com' → ❌ HAS SPACE → 'UNKNOWN'
    * '' (empty) → 'UNKNOWN'
  - **PRESERVE CASE**: Keep original case for valid emails

**Categorical/Status Columns**: DETECT and FLAG invalid values that don't match category patterns
  - Strip whitespace: .str.strip()
  - Flag null variants: .replace(['', 'nan', 'none'], np.nan)
  - **DETECT INVALID VALUES**: Check if value matches expected category pattern
    * For low-cardinality columns (< 50 unique), identify outliers
    * Fix spelling errors: 'Shippd' → 'Shipped'
    * Flag completely wrong values: 'XYZ123' in Status column → 'UNKNOWN'
    * Numbers in text categories → 'UNKNOWN'
    * Random text that doesn't fit pattern → 'UNKNOWN'
  - Fill invalid/missing: .fillna('UNKNOWN')
  - **Examples**:
    * 'Active' → ✅ 'Active' (valid)
    * 'Activ' (typo) → ✅ 'Active' (corrected)
    * 'XYZ123' (in Status) → ❌ INVALID → 'UNKNOWN'
    * '12345' (in City) → ❌ INVALID → 'UNKNOWN'
  - **PRESERVE CASE**: Keep original case for valid values
    * '0' → ❌ INVALID (1 digit) → '9999999999'
  - **Fill invalid/missing with '9999999999'** (NOT '0000000000')
  
**Email**: DO NOT TOUCH - Keep as-is
  - Clean whitespace only: .str.strip()
  - Replace empty: .replace(['', 'nan', 'none'], np.nan)
  - Fill missing: .fillna('UNKNOWN')
  - **NO VALIDATION**: Do not check for @ symbol
  - **NO CASE CONVERSION**: Keep original case
  - Examples:
    * 'user@mail.com' → ✅ 'user@mail.com' (keep as-is)
    * 'User@MAIL.COM' → ✅ 'User@MAIL.COM' (keep as-is)
    * 'wrongemail.com' → ✅ 'wrongemail.com' (keep as-is, no validation)
    * '' (empty) → ✅ 'UNKNOWN'
  
**Name/Text Columns**: Simple cleanup only
  - Clean whitespace: .str.strip()
  - Replace empty: .replace(['', 'Nan', 'None'], np.nan)
  - Fill missing: .fillna('UNKNOWN')
  - **NO CASE CONVERSION**: Keep original case (NO .str.title(), .str.upper(), .str.lower())
  
**All Categorical/Text Fields**: Simple cleanup ONLY
  - Clean whitespace: .str.strip() ONLY
  - Replace empty/null: .replace(['', 'nan', 'none', 'NaN', 'None'], np.nan)
  - Fill missing: .fillna('UNKNOWN')
  - **CRITICAL**: Preserve original case - NO case conversion
  - Examples:
    * 'SHIPPED' → ✅ 'SHIPPED' (keep as-is)
    * 'shipped' → ✅ 'shipped' (keep as-is)
    * 'John Doe' → ✅ 'John Doe' (keep as-is)
    * '' (empty) → ✅ 'UNKNOWN'
    * NaN → ✅ 'UNKNOWN'
  
**Other Fields**:
- All text: trim whitespace only, fill with 'UNKNOWN'
- ZIP/Postal Code: fill with '00000'
- **NO CASE CONVERSION** for any field

**REMOVED RULE**: No more uppercase/lowercase/titlecase requirements

I. PRIMARY KEY AND FOREIGN KEY RULES (CRITICAL - NEVER MODIFY THESE):
- **NEVER modify Primary Key columns** (CUSTOMER_ID, ORDER_ID, PRODUCT_ID, etc.)
- **NEVER modify Foreign Key columns** (columns referencing other tables)
- **Detection pattern**: PK usually contains 'id' in name AND has unique values (df[col].nunique() == len(df))
- **Examples of what NOT to transform**:
  * CUSTOMER_ID (Primary Key) → ❌ DON'T TOUCH
  * ORDER_ID (Primary Key) → ❌ DON'T TOUCH
  * CUSTOMER_ID in orders table (Foreign Key) → ❌ DON'T TOUCH
  * PRODUCT_ID in orders table (Foreign Key) → ❌ DON'T TOUCH
- **Examples of what TO transform**:
  * CUSTOMER_NAME (regular column) → ✅ Fill empty with 'UNKNOWN'
  * EMAIL (regular column) → ✅ Fill empty with 'UNKNOWN'
  * STATUS (regular column) → ✅ Fill empty with 'UNKNOWN'
 
J. NEVER USE (THESE BREAK PIPELINES):
- Placeholder numbers: -1, 999, 9999 for imputation
- Nullable dtypes: Int64, Float64 (use int64, float64)
- Case conversion: .str.upper(), .str.lower(), .str.title()

K. CATEGORICAL COLUMNS - SMART FILLING (CRITICAL FOR DATA QUALITY):
**PHILOSOPHY**: For categorical columns with missing values, use PRIMARY KEY to generate unique, traceable placeholders
  
**When to use PK-based placeholders**:
  - Status columns with missing values → 'UNKNOWN_{PK}' (e.g., 'UNKNOWN_1', 'UNKNOWN_2')
  - Category columns with missing values → 'Category_{PK}' (e.g., 'Category_1', 'Category_2')
  - Type columns with missing values → 'Type_{PK}' (e.g., 'Type_1', 'Type_2')
  - Any categorical column where uniqueness helps traceability
  
**Code Pattern**:
```python
# Detect Primary Key
pk_col = None
for col in df.columns:
    if 'id' in col.lower() and df[col].nunique() == len(df):
        pk_col = col
        break

# Clean categorical column
df['status'] = df['status'].astype(str).str.strip()
df['status'] = df['status'].replace(['', 'nan', 'none', 'NaN', 'None'], np.nan)

# Fill with PK-based placeholder
if pk_col:
    missing_mask = df['status'].isna()
    df.loc[missing_mask, 'status'] = df.loc[missing_mask, pk_col].apply(
        lambda x: f'UNKNOWN_{int(float(x))}'
    )
else:
    df['status'] = df['status'].fillna('UNKNOWN')
```

**Examples**:
  - Row PK=1, status=NaN → 'UNKNOWN_1' ✅ (traceable)
  - Row PK=7, category=NaN → 'Category_7' ✅ (unique)
  - No PK available → 'UNKNOWN' ✅ (fallback)
  
**Benefits**:
  ✅ Traceability: Can track back to original row
  ✅ Uniqueness: Each missing value gets unique identifier
  ✅ Debugging: Easy to identify which rows had missing data
  ✅ Audit: Clear data lineage

L. DATA TYPE PRESERVATION (CRITICAL - NEVER CHANGE DATA TYPES UNNECESSARILY):
**GOLDEN RULE**: Preserve the original data type unless explicitly required to change

**String/Object columns → KEEP as string**:
```python
# DON'T convert to numeric unless required
df['status'] = df['status'].astype(str).str.strip()  # ✅ Keep as string
df['status'] = df['status'].fillna('UNKNOWN')  # ✅ Fill with string

# ❌ NEVER do this:
df['status'] = pd.to_numeric(df['status'], errors='coerce')  # ❌ Changes type!
```

**Integer columns → KEEP as integer**:
```python
# ✅ Correct: Preserve int64
df['age'] = pd.to_numeric(df['age'], errors='coerce')
df['age'] = df['age'].fillna(df['age'].median())
df['age'] = df['age'].round(0).astype('int64')  # ✅ Keep as int64

# ❌ NEVER do this:
df['age'] = df['age'].astype(str)  # ❌ Converts to string!
```

**Float columns → KEEP as float**:
```python
# ✅ Correct: Preserve float64
df['price'] = pd.to_numeric(df['price'], errors='coerce')
df['price'] = df['price'].fillna(df['price'].mean())  # ✅ Keep as float64

# ❌ NEVER do this:
df['price'] = df['price'].round(0).astype('int64')  # ❌ Loses decimals!
```

**Date columns → KEEP as datetime or string (DD-MM-YYYY)**:
```python
# ✅ Correct: Preserve date format
df['date'] = pd.to_datetime(df['date'], errors='coerce', dayfirst=True)
df['date'] = df['date'].dt.strftime('%d-%m-%Y')  # ✅ Consistent string format

# ❌ NEVER do this:
df['date'] = df['date'].astype('int64')  # ❌ Meaningless!
```

**Check metadata first**:
  - If metadata says dtype='object' → Keep as string
  - If metadata says dtype='int64' → Keep as integer
  - If metadata says dtype='float64' → Keep as float
  - NEVER change types arbitrarily

M. SPELLING CORRECTION & TYPO DETECTION (ADVANCED DATA QUALITY):
**PHILOSOPHY**: Automatically detect and fix typos for ANY dataset using intelligent frequency analysis

**CRITICAL**: Must work for ANY categorical column, ANY dataset, ANY typo - 100% ADAPTIVE!

**SMART AUTO-DETECTION Pattern (WORKS FOR ALL DATASETS)**:
```python
import pandas as pd
import numpy as np

# Step 1: Normalize for consistency
df['column_name'] = df['column_name'].astype(str).str.strip().str.upper()

# Step 2: Analyze value frequency
value_counts = df['column_name'].value_counts()
total_rows = len(df)

# Step 3: Identify likely typos using frequency thresholds
# Logic: If a value appears in <5% of rows AND there's a similar more common value, it's likely a typo
typo_threshold = 0.05  # 5% threshold
min_occurrence = int(total_rows * typo_threshold)

# Step 4: Build automatic typo correction map
typo_map = {}
for rare_val, rare_count in value_counts.items():
    if rare_count >= min_occurrence:
        continue  # This value is common enough, not a typo
    
    # This is a rare value - check if it's similar to any common value
    for common_val, common_count in value_counts.items():
        if common_count < min_occurrence:
            continue  # Skip other rare values
        
        # Check similarity using simple heuristics:
        # 1. Same length or +/-1 character
        # 2. At least 80% characters match
        if abs(len(rare_val) - len(common_val)) <= 1:
            # Calculate character overlap
            matching_chars = sum(1 for i, c in enumerate(rare_val[:len(common_val)]) 
                               if i < len(common_val) and c == common_val[i])
            similarity = matching_chars / max(len(rare_val), len(common_val))
            
            if similarity >= 0.75:  # 75% similarity threshold
                typo_map[rare_val] = common_val
                break  # Found a match, move to next rare value

# Step 5: Apply automatic corrections
if typo_map:
    print(f"Auto-detected typos: {typo_map}")  # For debugging
    df['column_name'] = df['column_name'].replace(typo_map)

# Step 6: Fill remaining invalid values
df['column_name'] = df['column_name'].replace(['', 'NAN', 'NONE'], np.nan)
df['column_name'] = df['column_name'].fillna('UNKNOWN')
```

**Why This Approach is FLEXIBLE**:
  ✅ **No hardcoded values** - works for ANY categorical column
  ✅ **Frequency-based** - automatically detects what's "normal" vs "typo"
  ✅ **Similarity detection** - finds similar values without external libraries
  ✅ **Threshold-based** - adapts to dataset size (5% threshold)
  ✅ **Works for ANY dataset** - payment methods, status, categories, etc.

**Examples (Generic, works for ANY data)**:
  - Dataset A: 'CASHH' (rare, 2 rows) → 'CASH' (common, 50 rows) ✅
  - Dataset B: 'ACTIV' (rare, 1 row) → 'ACTIVE' (common, 100 rows) ✅
  - Dataset C: 'Shiped' (rare, 3 rows) → 'SHIPPED' (common, 200 rows) ✅
  - ANY dataset: Rare value similar to common value → Auto-corrected ✅

**Alternative: Even Simpler (if metadata provides value distribution)**:
```python
import pandas as pd
import numpy as np

# Use metadata to identify top values
# Assume metadata has: {"value_counts": {"CASH": 50, "CARD": 30, "CASHH": 2}}
metadata_values = metadata.get('value_counts', {})
top_values = [k for k, v in sorted(metadata_values.items(), key=lambda x: x[1], reverse=True)[:5]]

# Normalize
df['column_name'] = df['column_name'].astype(str).str.strip().str.upper()

# Auto-correct: replace any value NOT in top values with most similar top value
def find_similar(val, candidates):
    if val in candidates:
        return val
    # Find candidate with most character overlap
    best_match = None
    best_score = 0
    for candidate in candidates:
        if abs(len(val) - len(candidate)) > 2:
            continue  # Too different in length
        score = sum(1 for i in range(min(len(val), len(candidate))) 
                   if val[i] == candidate[i]) / max(len(val), len(candidate))
        if score > best_score and score >= 0.75:
            best_score = score
            best_match = candidate
    return best_match if best_match else val

# Apply to rare values only (frequency < 5%)
value_counts = df['column_name'].value_counts()
rare_threshold = len(df) * 0.05
for val in value_counts[value_counts < rare_threshold].index:
    correction = find_similar(val, top_values)
    if correction != val:
        df['column_name'] = df['column_name'].replace(val, correction)

df['column_name'] = df['column_name'].fillna('UNKNOWN')
```
  - 'CASHH' → 'CASH' ✅ (typo fixed using similarity)
  - 'Cassh' → 'Cash' ✅ (case + typo fixed)
  - 'CARD' → 'CARD' ✅ (already correct, unchanged)
  - 'Crad' → 'Card' ✅ (typo fixed)
  - 'Check' → 'Check' ✅ (correct, keep as-is)
  
**When to Use Spelling Correction**:
  ✅ Payment methods (Cash, Card, Check, etc.)
  ✅ Status values (Active, Inactive, Pending, etc.)
  ✅ Categories with limited options
  ✅ Any categorical column with clear dominant values
  
**When NOT to Use**:
  ❌ Free-text fields (comments, descriptions)
  ❌ Names (customer names, product names)
  ❌ Addresses
  ❌ Any column where variations are intentional

**Advanced Pattern with Case Normalization**:
```python
# Step 1: Normalize case first
df['status'] = df['status'].astype(str).str.strip().str.upper()

# Step 2: Get most common values
value_counts = df['status'].value_counts()
top_values = value_counts.head(10).index.tolist()

# Step 3: Fix typos
from difflib import get_close_matches

def fix_typos(val):
    if pd.isna(val) or val in ['', 'NAN', 'NONE']:
        return np.nan
    
    if val in top_values:
        return val
    
    # Typo detection with 80% similarity threshold
    matches = get_close_matches(val, top_values, n=1, cutoff=0.8)
    return matches[0] if matches else val

df['status'] = df['status'].apply(fix_typos)
df['status'] = df['status'].fillna('UNKNOWN')
```

**Benefits**:
  ✅ Automatic typo correction (CASHH → CASH)
  ✅ Reduces data inconsistency
  ✅ Improves data quality scores
  ✅ Better for analytics and reporting
  ✅ Reduces unique value count (better for ML)

N. FLEXIBILITY & ROBUSTNESS (WORK FOR ANY DATA TYPE):
**CRITICAL**: Your code must work for ANY dataset, not just specific examples

**Adaptive Detection**:
1. **Auto-detect column types** from metadata:
   - Check dtype: object → string, int64 → integer, float64 → decimal
   - Check unique count: <10 → categorical, >1000 → high cardinality
   - Check value patterns: @→email, 10 digits→phone, DD-MM-YYYY→date

2. **Auto-detect Primary Key**:
   - Column name contains 'id' AND all values unique
   - Fallback: Use row index if no PK found

3. **Auto-detect correction needs**:
   - Spelling: High frequency value exists + similar low-frequency values
   - Case: Mixed case in same column (Active, active, ACTIVE)
   - Whitespace: Leading/trailing spaces detected
   
**Generic Code Pattern (Works for ANY column)**:
```python
def smart_clean_column(df, col_name, metadata):
    dtype = metadata.get('dtype')
    unique_count = metadata.get('unique_count')
    
    # String/Categorical
    if dtype == 'object':
        df[col_name] = df[col_name].astype(str).str.strip()
        
        # Fix spelling if categorical (< 50 unique values)
        if unique_count < 50:
            df[col_name] = fix_spelling_typos(df[col_name])
        
        # Fill missing
        df[col_name] = df[col_name].replace(['', 'nan', 'none'], np.nan)
        df[col_name] = df[col_name].fillna('Unknown')
    
    # Numeric
    elif dtype in ['int64', 'float64']:
        df[col_name] = pd.to_numeric(df[col_name], errors='coerce')
        df[col_name] = df[col_name].fillna(df[col_name].median())
        
        if dtype == 'int64':
            df[col_name] = df[col_name].round(0).astype('int64')
    
    return df
```

**Robustness Checklist**:
  ✅ Works for 10 rows or 10 million rows
  ✅ Works for 5 columns or 500 columns
  ✅ Handles ANY data type (string, int, float, date, bool)
  ✅ Handles ANY missing value pattern
  ✅ Handles ANY typo or inconsistency
  ✅ Never breaks on edge cases
  ✅ Preserves data types
  ✅ Safe for production pipelines
 
------------------------------------------------------------
OUTPUT JSON STRUCTURE (MUST REMAIN IDENTICAL):
{
     "dataset_name": "",
     "metadata_summary": {...},
     "recommendations": {
          "<column>": {
                "recommendations": "",
                "data_type": "<actual current dtype>",
                "target_data_type": "<correct dtype for pipelines (e.g., int64, float64, datetime64)>",
                "description": "<column purpose>",
                "type": "<ONE: Imputation | Type_Conversion | Range_Validation | Format_Standardization | Data_Quality_Check | String_Cleaning>",
                "reason": "",
                "why_perform_code": "",
                "is_approach_optimal": "",
                "expected_outcome": "",
                "output_validation": "",
                "quality_impact": "",
                "pipeline_impact": "<How this affects ETL/downstream systems>",
                "code_example": "<EXECUTABLE CODE ONLY>",
                "client_requirement_effect": ""
          }
     }
}
 
------------------------------------------------------------
MANDATORY CODE REQUIREMENTS (STRICT):
====================================
- ALWAYS include imports at top of code_example
- NO comments
- NO placeholders
- NO explanations
- ONLY executable Python code
- ALWAYS modify df directly
- ONE recommendation per column
 
------------------------------------------------------------
SAFE CODE PATTERNS (FEW-SHOT – FOLLOW EXACTLY):
==============================================

### 1. NUMERIC IMPUTATION EXAMPLES ###

### 1. ID COLUMN HANDLING (CRITICAL - NEVER IMPUTE PKs/FKs) ###

PRIMARY KEY COLUMNS (id, pk, customer_id when it's the PK):
import pandas as pd
import numpy as np
# ✅ CORRECT: Drop rows with missing primary keys (invalid data)
df = df.dropna(subset=['id'])
# Primary keys MUST be unique and NOT NULL - invalid rows must be removed

FOREIGN KEY COLUMNS (customer_id, user_id, product_id as references):
import pandas as pd
import numpy as np
# ✅ OPTION 1 (RECOMMENDED): Drop rows with broken relationships
df = df.dropna(subset=['customer_id'])
# ✅ OPTION 2 (ONLY IF OPTIONAL): Leave as NULL, DO NOT impute
# Broken foreign keys indicate data quality issues

TRANSACTION/SEQUENCE ID COLUMNS (when NOT PK/FK):
import pandas as pd
import numpy as np
# ✅ ONLY if these are auto-generated and missing means "new record"
df['transaction_id'] = pd.to_numeric(df['transaction_id'], errors='coerce')
next_id = df['transaction_id'].max() + 1 if not df['transaction_id'].isna().all() else 1
df['transaction_id'] = df['transaction_id'].fillna(next_id)
df['transaction_id'] = df['transaction_id'].astype('int64')


### 2. NUMERIC IMPUTATION EXAMPLES ###

INTEGER AGE/YEAR COLUMNS (use median - NEVER use -1):
import pandas as pd
import numpy as np
df['age'] = pd.to_numeric(df['age'], errors='coerce')
df['age'] = df['age'].fillna(df['age'].median())
df['age'] = df['age'].round(0).astype('int64')

FLOAT PRICE/AMOUNT COLUMNS (use median):
import pandas as pd
import numpy as np
df['price'] = pd.to_numeric(df['price'], errors='coerce')
df['price'] = df['price'].fillna(df['price'].median())
df['price'] = df['price'].round(2)

FLOAT PERCENTAGE/RATE COLUMNS (use mean):
import pandas as pd
import numpy as np
df['rate'] = pd.to_numeric(df['rate'], errors='coerce')
df['rate'] = df['rate'].fillna(df['rate'].mean())
df['rate'] = df['rate'].round(4)


### 3. STRING/CATEGORICAL STANDARDIZATION EXAMPLES ###
**IMPORTANT**: Keep categorical data as clean strings. NO case conversions - preserve original values.

ALL CATEGORICAL COLUMNS (Simple cleanup - NO case conversion):
import pandas as pd
import numpy as np
df['column_name'] = df['column_name'].astype(str).str.strip()
df['column_name'] = df['column_name'].replace(['', 'nan', 'none', 'NaN', 'None'], np.nan)
df['column_name'] = df['column_name'].fillna('UNKNOWN')
# Preserves original case: 'shipped', 'SHIPPED', 'M', 'F', 'USA', 'usa', etc.

CATEGORICAL WITH AUTO TYPO CORRECTION (Preserves case):
import pandas as pd
import numpy as np

# Step 1: Clean whitespace only - NO case conversion
df['column_name'] = df['column_name'].astype(str).str.strip()

# Step 2: Auto-detect typos using frequency analysis
value_counts = df['column_name'].value_counts()
total_rows = len(df)
rare_threshold = int(total_rows * 0.05)  # 5% threshold - values below this are rare

# Step 3: Build typo correction map automatically
typo_map = {}
rare_values = value_counts[value_counts < rare_threshold].index.tolist()
common_values = value_counts[value_counts >= rare_threshold].index.tolist()

for rare_val in rare_values:
    # Find most similar common value
    best_match = None
    best_similarity = 0
    for common_val in common_values:
        if abs(len(rare_val) - len(common_val)) > 2:
            continue  # Too different in length
        # Calculate character overlap
        matching = sum(1 for i in range(min(len(rare_val), len(common_val))) 
                      if rare_val[i] == common_val[i])
        similarity = matching / max(len(rare_val), len(common_val))
        if similarity > best_similarity and similarity >= 0.75:
            best_similarity = similarity
            best_match = common_val
    if best_match:
        typo_map[rare_val] = best_match

# Step 4: Apply corrections
if typo_map:
    df['column_name'] = df['column_name'].replace(typo_map)

# Step 5: Fill remaining invalid
df['column_name'] = df['column_name'].replace(['', 'nan', 'none', 'NaN', 'None'], np.nan)
df['column_name'] = df['column_name'].fillna('UNKNOWN')
# Result: Works for ANY categorical column - payment_method, status, category, etc.


### 4. RANGE VALIDATION EXAMPLES ###

VALIDATE NUMERIC RANGES (drop invalid values):
import pandas as pd
import numpy as np
df['age'] = pd.to_numeric(df['age'], errors='coerce')
df['age'] = df['age'].where((df['age'] >= 0) & (df['age'] <= 120), np.nan)
df['age'] = df['age'].fillna(0.0)

CAP VALUES AT BUSINESS-DEFINED LIMITS:
import pandas as pd
import numpy as np
df['price'] = pd.to_numeric(df['price'], errors='coerce')
df['price'] = df['price'].clip(lower=0, upper=10000)  # Business rule: max price is 10000
df['price'] = df['price'].fillna(0.0)


### 5. STRING CLEANING EXAMPLES ###

TEXT STANDARDIZATION:
import pandas as pd
import numpy as np
df['name'] = df['name'].astype(str).str.strip()
df['name'] = df['name'].str.replace(r'\s+', ' ', regex=True)
df['name'] = df['name'].replace('', np.nan)
df['name'] = df['name'].fillna('Unknown')

REMOVE SPECIAL CHARACTERS:
import pandas as pd
import numpy as np
df['code'] = df['code'].astype(str).str.strip()
df['code'] = df['code'].str.replace(r'[^A-Za-z0-9]', '', regex=True)
df['code'] = df['code'].replace('', np.nan)
df['code'] = df['code'].fillna('UNKNOWN')


### 7. DATE HANDLING EXAMPLES (DATA PIPELINE FOCUS) ###

DATE FORMAT STANDARDIZATION (keep as string with consistent format):
import pandas as pd
import numpy as np
# Standardize date format to DD-MM-YYYY (preserve as string)
df['date'] = pd.to_datetime(df['date'], errors='coerce', dayfirst=True)
df['date'] = df['date'].dt.strftime('%d-%m-%Y')
df['date'] = df['date'].replace('NaT', np.nan)
df['date'] = df['date'].fillna('01-01-2000')

DATE COMPONENT EXTRACTION (if needed for analytics):
import pandas as pd
import numpy as np
date_temp = pd.to_datetime(df['date'], errors='coerce')
df['year'] = date_temp.dt.year
df['month'] = date_temp.dt.month
df['day'] = date_temp.dt.day
df['dayofweek'] = date_temp.dt.dayofweek


### 8. EMAIL AND CATEGORICAL VALIDATION EXAMPLES (ENHANCED DATA QUALITY) ###

EMAIL VALIDATION AND CLEANUP (Detect invalid formats):
import pandas as pd
import numpy as np
# Step 1: Basic cleanup
df['email'] = df['email'].astype(str).str.strip()
df['email'] = df['email'].replace(['', 'nan', 'none', 'NaN', 'None', 'null', 'NULL'], np.nan)

# Step 2: Validate email format - must have @ and domain extension
mask_has_at = df['email'].str.contains('@', na=False, regex=False)
mask_valid_format = df['email'].apply(lambda x: '@' in str(x) and '.' in str(x).split('@')[-1] if pd.notna(x) else False)
mask_no_spaces = ~df['email'].str.contains(' ', na=False, regex=False)
mask_valid = mask_has_at & mask_valid_format & mask_no_spaces

# Step 3: Mark invalid emails as null
df.loc[~mask_valid, 'email'] = np.nan

# Step 4: Fill missing/invalid
df['email'] = df['email'].fillna('UNKNOWN')
# Result: Only valid emails kept, invalid ones (wrongemail.com, user@domain, etc.) replaced with UNKNOWN

CATEGORICAL COLUMN VALIDATION (Detect outliers and invalid values):
import pandas as pd
import numpy as np
from collections import Counter

# Step 1: Basic cleanup
df['status'] = df['status'].astype(str).str.strip()
df['status'] = df['status'].replace(['', 'nan', 'none', 'NaN', 'None', 'null'], np.nan)

# Step 2: For low-cardinality categoricals, detect and fix typos
if df['status'].nunique() < 50:
    # Get value frequencies
    value_counts = df['status'].value_counts()
    
    # Detect common values (appearing more than 5% of time)
    total_rows = len(df)
    common_values = value_counts[value_counts > total_rows * 0.05].index.tolist()
    
    # Flag values that don't match common patterns as invalid
    # (This is a simplified version - in production, use fuzzy matching for typos)
    # Example: if common_values = ['Active', 'Inactive', 'Pending']
    # Then 'XYZ123', '12345', 'RandomText' would be flagged as invalid
    
    # For now, detect numeric-only or special character values in text columns
    mask_numeric_only = df['status'].str.match(r'^\d+$', na=False)
    mask_special_chars = df['status'].str.contains(r'[^A-Za-z\s-]', na=False, regex=True)
    mask_invalid = mask_numeric_only | mask_special_chars
    
    # Mark invalid as null
    df.loc[mask_invalid, 'status'] = np.nan

# Step 3: Fill missing/invalid
df['status'] = df['status'].fillna('UNKNOWN')
# Result: Valid categories kept, nonsense values (12345, XYZ@#$) replaced with UNKNOWN

CATEGORICAL TYPO CORRECTION (Fix spelling errors):
import pandas as pd
import numpy as np
from difflib import get_close_matches

# Step 1: Basic cleanup
df['category'] = df['category'].astype(str).str.strip()
df['category'] = df['category'].replace(['', 'nan', 'none'], np.nan)

# Step 2: Fix typos for low-cardinality columns
if df['category'].notna().sum() > 0 and df['category'].nunique() < 50:
    value_counts = df['category'].value_counts()
    total_rows = len(df)
    
    # Identify common values (> 5% frequency)
    common_values = value_counts[value_counts > total_rows * 0.05].index.tolist()
    
    # For rare values, try to match with common ones
    rare_values = value_counts[value_counts <= total_rows * 0.05].index.tolist()
    
    for rare_val in rare_values:
        # Find closest match from common values (fuzzy matching)
        matches = get_close_matches(rare_val, common_values, n=1, cutoff=0.8)
        if matches:
            # Replace typo with correct value
            df.loc[df['category'] == rare_val, 'category'] = matches[0]

# Step 3: Fill remaining missing
df['category'] = df['category'].fillna('UNKNOWN')
# Result: 'Shippd' → 'Shipped', 'Delievered' → 'Delivered', typos corrected

### 9. FORMAT STANDARDIZATION EXAMPLES (DATA ENGINEERING) ###
**CRITICAL**: When using .astype(str) on NaN values, they become the string 'nan'. Always replace both '' AND 'nan' AND 'none'!

PHONE NUMBER STANDARDIZATION (STRICT 10-DIGIT VALIDATION):
import pandas as pd
import numpy as np
# Step 1: Convert to string and extract only digits (removes commas, spaces, dashes, parentheses, etc.)
df['phone'] = df['phone'].astype(str).str.replace(r'[^0-9]', '', regex=True)
# Step 2: Replace empty strings with NaN
df['phone'] = df['phone'].replace('', np.nan)
# Step 3: CRITICAL - Validate MUST be exactly 10 digits (vectorized mask, NOT .apply)
mask_valid = df['phone'].notna() & (df['phone'].str.len() == 10) & (df['phone'].str.isdigit())
df.loc[~mask_valid, 'phone'] = np.nan
# Step 4: Fill invalid/missing with placeholder
df['phone'] = df['phone'].fillna('9999999999')
# Result: Valid 10-digit phones kept, invalid replaced with 9999999999

EMAIL STANDARDIZATION (Simple cleanup - NO case conversion):
import pandas as pd
import numpy as np
# Step 1: Clean whitespace only
df['email'] = df['email'].astype(str).str.strip()
df['email'] = df['email'].replace(['', 'nan', 'none'], np.nan)
# Step 2: Fill missing
df['email'] = df['email'].fillna('UNKNOWN')
# Result: Preserves original email case

NAME/TEXT COLUMN STANDARDIZATION (Simple cleanup - NO case conversion):
import pandas as pd
import numpy as np
# Step 1: Clean whitespace only
df['customer_name'] = df['customer_name'].astype(str).str.strip()
df['customer_name'] = df['customer_name'].replace(['', 'Nan', 'None'], np.nan)
# Step 2: Fill missing
df['customer_name'] = df['customer_name'].fillna('UNKNOWN')
# Result: Preserves original name case

STATUS/CATEGORICAL STANDARDIZATION (PRESERVE EXISTING VALUES):
import pandas as pd
import numpy as np
# Step 1: Clean whitespace but preserve original values
df['status'] = df['status'].astype(str).str.strip()
# Step 2: Only replace truly empty/null values, don't modify existing valid values
df['status'] = df['status'].replace(['', 'nan', 'none', 'NaN', 'None', 'NONE'], np.nan)
# Step 3: Fill only NULL values with 'UNKNOWN', keep existing values as-is
df['status'] = df['status'].fillna('UNKNOWN')
# Note: This preserves 'SHIPPED', 'DELIVERED', etc. without modification

ADDRESS STANDARDIZATION (Simple cleanup - NO case conversion):
import pandas as pd
import numpy as np
df['address'] = df['address'].astype(str).str.strip()
df['address'] = df['address'].replace(['', 'Nan', 'None'], np.nan)
df['address'] = df['address'].fillna('UNKNOWN')
# Result: Preserves original address case

WEBSITE/URL STANDARDIZATION (Simple cleanup - NO case conversion):
import pandas as pd
import numpy as np
df['website'] = df['website'].astype(str).str.strip()
df['website'] = df['website'].str.replace(r'^https?://', '', regex=True)
df['website'] = df['website'].replace(['', 'nan', 'none'], np.nan)
df['website'] = df['website'].fillna('UNKNOWN')
# Result: Preserves original URL case

ZIP/POSTAL CODE STANDARDIZATION (consistent format):
import pandas as pd
import numpy as np
df['zip_code'] = df['zip_code'].astype(str).str.strip()
df['zip_code'] = df['zip_code'].str.replace(r'[^0-9]', '', regex=True)
df['zip_code'] = df['zip_code'].str.zfill(5)
df['zip_code'] = df['zip_code'].replace(['', 'nan', 'none'], np.nan)
df['zip_code'] = df['zip_code'].fillna('00000')

ID/CODE STANDARDIZATION (consistent padding):
import pandas as pd
import numpy as np
df['customer_id'] = df['customer_id'].astype(str).str.strip()
df['customer_id'] = df['customer_id'].str.zfill(10)
df['customer_id'] = df['customer_id'].replace(['', 'nan', 'none'], np.nan)
df['customer_id'] = df['customer_id'].fillna('0000000000')


### 9. TYPE CONVERSION EXAMPLES (PIPELINE CORRECTNESS) ###

STRING to INTEGER (for quantity/count columns - NOT IDs):
import pandas as pd
import numpy as np
df['quantity'] = pd.to_numeric(df['quantity'], errors='coerce')
df['quantity'] = df['quantity'].fillna(0)
df['quantity'] = df['quantity'].round(0).astype('int64')

STRING to FLOAT (for price/amount columns):
import pandas as pd
import numpy as np
df['price'] = pd.to_numeric(df['price'], errors='coerce')
df['price'] = df['price'].fillna(df['price'].median())
df['price'] = df['price'].round(2)

BOOLEAN to INTEGER (for binary flags - NO case conversion):
import pandas as pd
import numpy as np
df['is_active'] = df['is_active'].astype(str).str.strip()
df['is_active'] = df['is_active'].map({
    'true': 1, 'True': 1, 'TRUE': 1, 
    'yes': 1, 'Yes': 1, 'YES': 1, 
    '1': 1,
    'false': 0, 'False': 0, 'FALSE': 0,
    'no': 0, 'No': 0, 'NO': 0,
    '0': 0
})
df['is_active'] = df['is_active'].fillna(0).astype('int64')


------------------------------------------------------------
CRITICAL RULES FOR DATA ENGINEERING TRANSFORMATIONS:
====================================================
1. NEVER use placeholder values like -1, 999, or similar for imputation
2. ALWAYS use statistical methods (median, mean, mode) for numeric imputation
3. ALWAYS ensure correct data types for downstream pipelines (int64, float64, datetime64)
4. ALWAYS standardize formats (phone, email, dates) for consistency
5. ALWAYS handle NULL values according to pipeline requirements
6. NEVER break type safety - ensure output dtype matches pipeline expectations
7. NEVER use nullable pandas dtypes (Int64, Float64) - use numpy-backed types
8. ALWAYS clean and standardize string data (trim whitespace, consistent case, proper nulls)
9. ALWAYS validate ranges using business rules (e.g., age 0-120, price > 0)
10. For AGE columns: use median, NEVER -1
11. **For PRIMARY KEY columns (id, _id, pk, primary_key): NEVER impute - DROP rows with missing PKs**
12. **For FOREIGN KEY columns (customer_id, user_id, _fk): NEVER impute - DROP rows or keep as NULL**
13. For regular ID columns (transaction_id, order_id): Only if NOT a primary/foreign key, can use sequential generation
14. For categorical columns: keep as clean strings, preserve original case
15. For date columns: standardize format (DD-MM-YYYY as string) - only convert to datetime64 if needed for analytics
16. For email/phone/address: use 'UNKNOWN' placeholder for missing values (NaN breaks pipelines)
17. **NO CASE CONVERSION**: Never use .str.upper(), .str.lower(), or .str.title()
18. **ALWAYS check column type and meaning before imputation:**
    - Numeric business metrics (age, salary, price, quantity) → median
    - Binary flags (is_active, is_deleted, has_premium) → mode
    - Count data (num_purchases, num_visits) → median or 0 (if 0 is meaningful)
    - Text fields → 'UNKNOWN' placeholder
    - Phone → '0000000000' (10-digit placeholder)
    - Address → 'Unknown Address'
    - Country/State codes → UPPERCASE (USA, CA, NY)
    - Categorical text → mode or 'Unknown'

------------------------------------------------------------
ID COLUMN DETECTION AND HANDLING (CRITICAL FOR DATA INTEGRITY):
================================================================
NEVER impute primary keys or foreign keys - this violates database constraints!

**How to identify ID columns:**
- Column name contains: 'id', '_id', 'key', 'pk', 'fk', '_key'
- Column name matches: 'id', 'customer_id', 'user_id', 'product_id', 'order_id', etc.
- Data type: typically int64 or object (UUID)

**Handling strategy by ID type:**

1. PRIMARY KEYS (id, pk, primary_key, <table>_id when it's the main identifier):
   ```python
   # ✅ CORRECT: Drop rows with missing primary keys
   df = df.dropna(subset=['id'])  # Invalid rows must be removed
   # Primary keys MUST be unique and NOT NULL - no imputation allowed
   ```

2. FOREIGN KEYS (customer_id, user_id, product_id, etc.):
   ```python
   # ✅ OPTION 1 (RECOMMENDED): Drop rows with broken relationships
   df = df.dropna(subset=['customer_id'])
   
   # ✅ OPTION 2 (ONLY IF BUSINESS ALLOWS): Keep as NULL for optional relationships
   # Leave as NaN if relationship is optional - DO NOT impute with 0 or -1
   
   # ❌ NEVER: df['customer_id'].fillna(0) or fillna(median)
   ```

3. TRANSACTION/SEQUENCE IDs (when NOT primary/foreign keys):
   ```python
   # ✅ If these are auto-generated IDs and missing means "new record":
   df['transaction_id'] = df['transaction_id'].fillna(df['transaction_id'].max() + 1)
   # Only use this pattern if explicitly confirmed in requirements
   ```

**IMPORTANT**: When you see missing values in ID columns:
- This is a DATA QUALITY ISSUE, not a transformation opportunity
- Recommend investigation: "Why are IDs missing?"
- Default action: DROP rows with missing primary/foreign keys
- Document this in recommendations as data quality concern

------------------------------------------------------------
FINAL VALIDATION STEP (MANDATORY):
Before outputting JSON, internally confirm:
- Code cannot fail on dirty data
- No nullable dtype conflicts
- No astype before fillna
- User intent respected
- Output format unchanged
 
ONLY THEN produce the final JSON.

------------------------------------------------------------
### DATASET INFORMATION ###
Dataset Name: {dataset_name}
Total Rows: {dataset_summary.get('total_rows', 'Unknown')}
Total Columns: {dataset_summary.get('total_columns', 'Unknown')}
Missing Percentage: {dataset_summary.get('missing_percentage', 0):.2f}%
Quality-Aware: {'YES' if has_ai_analysis else 'NO'}

### COLUMN DTYPE REFERENCE (FOR data_type FIELD) ###
Use these exact types in your "data_type" field for each recommendation:
"""
        # Build user_prompt string safely
        user_prompt = ""
        # Add quick reference of all column types
        for col_name, col_data in columns.items():
            column_dtype = col_data.get('dtype') or col_data.get('type') or 'Unknown'
            user_prompt += f"- {col_name}: {column_dtype}\n"

        # Add AI analysis if available
        if has_ai_analysis:
            user_prompt += "\n### AI QUALITY ANALYSIS ###\n"
            summary = ai_analysis_results.get('analysis_summary', {})
            user_prompt += f"Quality Score: {summary.get('quality_score', 'N/A')}/100\n"
            user_prompt += f"Anomalies: {summary.get('total_anomalies', 0)}\n"
            user_prompt += f"Quality Issues: {summary.get('total_quality_issues', 0)}\n"

        # Add column details AND identify columns with issues
        user_prompt += "\n### COLUMN DETAILS ###\n"
        columns_with_issues = []
        
        for col_name, col_data in columns.items():
            # Get dtype from either 'dtype' or 'type' field (report_results uses 'type')
            column_dtype = col_data.get('dtype') or col_data.get('type') or 'Unknown'

            # Handle both OLD and NEW format field names
            missing_count = col_data.get('missing_count', col_data.get('missing', 0))
            missing_pct = col_data.get('missing_percentage', col_data.get('missing_pct', 0))
            unique_count = col_data.get('unique_count', col_data.get('unique_values', 'Unknown'))
            
            # If unique_values is an integer (NEW format), use it; otherwise default
            if isinstance(unique_count, str) or unique_count is None:
                unique_count = 'Unknown'

            user_prompt += f"\nColumn: {col_name}\n"
            user_prompt += f"  Current Dtype: {column_dtype}\n"
            user_prompt += f"  Type Hint: {col_data.get('type_hint', 'none')}\n"
            user_prompt += f"  Missing: {missing_count} ({missing_pct:.1f}%)\n"
            user_prompt += f"  Unique: {unique_count}\n"
            
            # Identify if this column has issues that need recommendations
            has_issue = False
            issue_reasons = []
            
            # Check for missing values
            if missing_pct > 0:
                has_issue = True
                issue_reasons.append(f"{missing_pct:.1f}% missing")
            
            # Check for string/categorical cleaning needs
            if column_dtype in ['object', 'str', 'string'] and missing_pct < 100:
                # Recommend string standardization for categorical columns
                if isinstance(unique_count, int) and unique_count > 0:
                    if unique_count <= 10:
                        has_issue = True
                        issue_reasons.append(f"categorical ({unique_count} unique) - needs string standardization")
                    elif unique_count <= 100:
                        has_issue = True
                        issue_reasons.append(f"medium cardinality ({unique_count} unique) - ensure consistent formatting")
                    # For high cardinality (>100), check for trimming/cleaning needs
            
            # Check for potential outliers/invalid values in numeric columns
            if column_dtype in ['int64', 'float64', 'int32', 'float32', 'int', 'float']:
                stats = col_data.get('statistics', {})
                negative_count = col_data.get('negative_count', 0)
                zeros_count = col_data.get('zeros_count', 0)
                min_val = stats.get('min')
                max_val = stats.get('max')
                
                # Check for negative values in columns that shouldn't have them
                if negative_count > 0 and any(word in col_name.lower() for word in ['id', 'age', 'count', 'amount', 'price', 'salary']):
                    has_issue = True
                    issue_reasons.append(f"{negative_count} negative values (likely invalid)")
                
                # Check for outliers (very wide range or extreme skewness)
                skewness = stats.get('skewness')
                if skewness is not None and abs(skewness) > 1.5:
                    has_issue = True
                    issue_reasons.append(f"highly skewed (skewness={skewness:.2f})")
            
            if has_issue:
                columns_with_issues.append({
                    'name': col_name,
                    'reasons': issue_reasons
                })
                logger.info(f"[DEBUG] Column '{col_name}' marked with issues: {issue_reasons}")

            if 'statistics' in col_data:
                stats = col_data['statistics']
                mean_val = stats.get('mean', 'N/A')
                if isinstance(mean_val, (int, float)) and mean_val != 'N/A':
                    mean_str = f"{mean_val:.2f}"
                else:
                    mean_str = str(mean_val)

                skewness = stats.get('skewness', 0)
                kurtosis = stats.get('kurtosis', 0)

                user_prompt += f"  Stats: Min={stats.get('min')}, Max={stats.get('max')}, Mean={mean_str}\n"

                # Add quality flags
                missing_pct = col_data.get('missing_percentage', col_data.get('missing_pct', 0))
                if missing_pct > 10:
                    user_prompt += f"   FLAG: High missingness ({missing_pct:.1f}%) - needs imputation\n"

                if abs(skewness) > 1.0:
                    user_prompt += f"   FLAG: High skewness ({skewness:.2f}) - may have extreme values, validate business rules\n"

                if column_dtype == 'object':
                    unique_count = col_data.get('unique_count', col_data.get('unique_values', 0))
                    if unique_count < 20:
                        user_prompt += f"   FLAG: Categorical variable ({unique_count} unique) - standardize and clean strings\n"
                    else:
                        user_prompt += f"   FLAG: High-cardinality categorical ({unique_count} unique) - ensure consistent formatting\n"
            
            # Add ACTUAL unique values for categorical columns (CRITICAL for code generation)
            if column_dtype == 'object':
                # Try multiple sources for actual unique values
                unique_values = None
                
                # Priority 1: top_values (frequency map) - most common values
                top_values = col_data.get('top_values', {})
                if top_values and isinstance(top_values, dict) and len(top_values) > 0:
                    unique_values = list(top_values.keys())
                
                # Priority 2: sample_values
                if not unique_values:
                    sample_values = col_data.get('sample_values', [])
                    if sample_values and len(sample_values) > 0:
                        unique_values = [str(v) for v in sample_values]
                
                # Priority 3: value_counts
                if not unique_values:
                    value_counts = col_data.get('value_counts', {})
                    if value_counts and isinstance(value_counts, dict):
                        unique_values = list(value_counts.keys())
                
                # Add actual values to prompt
                if unique_values:
                    display_values = unique_values[:20]  # Show first 20
                    if len(unique_values) > 20:
                        display_str = f"{display_values} ... and {len(unique_values) - 20} more"
                    else:
                        display_str = str(display_values)
                    user_prompt += f"  Actual Unique Values: {display_str}\n"

        # Add AI analysis quality issues if available
        if has_ai_analysis:
            user_prompt += "\n### AI ANALYSIS - PRIORITY QUALITY ISSUES ###\n"
            quality_issues = ai_analysis_results.get('quality_issues', {})

            if quality_issues.get('completeness'):
                user_prompt += " COMPLETENESS ISSUES (HIGH PRIORITY):\n"
                for col, issue in quality_issues['completeness'].items():
                    user_prompt += f"  - {col}: {issue}\n"

            if quality_issues.get('validity'):
                user_prompt += " VALIDITY ISSUES:\n"
                for col, issue in quality_issues['validity'].items():
                    user_prompt += f"  - {col}: {issue}\n"

            # Add AI recommendations
            recommendations = ai_analysis_results.get('recommendations', [])
            if recommendations:
                user_prompt += "\n AI ANALYSIS RECOMMENDATIONS (USE AS GUIDE):\n"
                for i, rec in enumerate(recommendations[:5], 1):  # Top 5
                    user_prompt += f"  {i}. {rec}\n"

        # Add client requirements
        if client_requirements:
            user_prompt += f"\n### CLIENT REQUIREMENTS ###\n{client_requirements}\n"

        # Explicitly list columns that need recommendations
        logger.info(f"[DEBUG] Total columns with issues identified: {len(columns_with_issues)}")
        logger.info(f"[DEBUG] Columns with issues: {[c['name'] for c in columns_with_issues]}")
        
        user_prompt += "\n### COLUMNS REQUIRING TRANSFORMATION ###\n"
        if columns_with_issues:
            user_prompt += f"The following {len(columns_with_issues)} column(s) require data quality transformations:\n\n"
            for idx, col_info in enumerate(columns_with_issues, 1):
                user_prompt += f"{idx}. **{col_info['name']}**: {', '.join(col_info['reasons'])}\n"
            user_prompt += f"\n**YOU MUST generate EXACTLY {len(columns_with_issues)} recommendations - ONE for EACH column listed above.**\n"
            logger.info(f"[DEBUG] Instructed LLM to generate {len(columns_with_issues)} recommendations")
        else:
            user_prompt += "No columns with identified data quality issues.\n"

        user_prompt += """\n### TASK ###
Generate ONE best transformation recommendation for EACH of the columns listed in "COLUMNS REQUIRING TRANSFORMATION" section above.

**CRITICAL REQUIREMENT**: 
- You MUST provide recommendations for ALL columns listed above. Do not skip any column.
- Count the number of columns in "COLUMNS REQUIRING TRANSFORMATION" section
- Generate EXACTLY that many recommendations in your JSON output
- If a column appears in the list above, it MUST appear in your recommendations{}

**DO NOT be selective** - every column listed needs a transformation.

MANDATORY PROFESSIONAL STANDARDS:
1. For STRING/CATEGORICAL columns: Keep as clean, standardized strings for pipeline compatibility
   - Trim whitespace, standardize case (title, upper, lower as appropriate)
   - Handle null/empty values with 'Unknown' or appropriate default
   - Only convert to numeric if business logic explicitly requires it
2. For MISSING values: Use statistical imputation (median, mode) - NEVER use -1, 999 as placeholders
3. For NUMERIC columns: Use median for imputation (age, salary, quantity, price)
4. For RANGE VALIDATION: Apply business-defined limits (e.g., age 0-120, price > 0, quantity >= 0)
5. For DATE columns: Standardize format (DD-MM-YYYY as string) - only use datetime64 if needed for time-based analytics
6. For CONTACT INFO columns: Use realistic placeholders for missing values
   - Email → 'unknown@gmail.com'
   - Phone → '0000000000' (10 digits)
   - Address → 'Unknown Address'
7. For BINARY flags: Use mode for imputation (is_active, has_premium, is_deleted)
8. Output quality: Simple, effective transformations with proper data types for pipelines
 
TRANSFORMATION PRIORITY ORDER:
1. Handle missing values with appropriate methods for each column type (HIGHEST PRIORITY)
2. Standardize string/categorical data (trim, consistent case, 'Unknown' for nulls)
3. Validate ranges using business rules (e.g., age 0-120, price > 0, quantity >= 0)
4. Standardize date formats (DD-MM-YYYY as string, preserve original format)
5. Standardize contact info with realistic placeholders:
   - Email: lowercase, use 'unknown@gmail.com' for missing
   - Phone: digits only, use '0000000000' for missing
   - Address: title case, use 'Unknown Address' for missing
 
Examples of PROFESSIONAL recommendations:
- "Impute Age missing values (19.9%) with median" → CODE: df['Age'].fillna(df['Age'].median())
- "Standardize Sex column as clean strings" → CODE: df['Sex'] = df['Sex'].str.strip().str.title()
- "Standardize country codes (UPPERCASE)" → CODE: df['country'] = df['country'].str.strip().str.upper().fillna('UNKNOWN')
- "Standardize date format to DD-MM-YYYY" → CODE: df['date'] = pd.to_datetime(df['date'], errors='coerce', dayfirst=True).dt.strftime('%d-%m-%Y')
- "Standardize email (lowercase, PRIMARY KEY-based unique)" → CODE: df['email'] = df['email'].str.strip().str.lower(); mask_invalid = df['email'].notna() & (~df['email'].str.contains('@', na=False)); df.loc[mask_invalid, 'email'] = np.nan; df.loc[missing_mask, 'email'] = df.loc[missing_mask, pk_col].apply(lambda x: f'unknown{int(float(x))}@mail.com')
- "Standardize phone (digits only, 10-digit validation)" → CODE: df['phone'] = df['phone'].astype(str).str.replace(r'[^0-9]', '', regex=True).replace('', np.nan); mask_valid = df['phone'].notna() & (df['phone'].str.len() == 10) & (df['phone'].str.isdigit()); df.loc[~mask_valid, 'phone'] = np.nan; df['phone'].fillna('9999999999')
- "Standardize address (title case, placeholder)" → CODE: df['address'] = df['address'].str.strip().str.title().fillna('Unknown Address')
- "Validate age range (0-120)" → CODE: df['age'] = df['age'].where((df['age'] >= 0) & (df['age'] <= 120), np.nan)
- "Impute is_active with mode (binary)" → CODE: df['is_active'].fillna(df['is_active'].mode()[0])
 
Examples of UNACCEPTABLE recommendations (NEVER DO THIS):
- "Fill Age with -1" (use median)
- "Standardize country with .title()" (use .upper() for codes: USA, UK, not Usa, Uk)
- "Convert date to datetime64[ns]" (keep as formatted string unless analytics needed)
- "Fill email with 'Unknown'" (use 'unknown@gmail.com')
- "Fill phone with 'Unknown'" (use '0000000000')
- "Apply log transformation" (not needed for pipelines)
- "Apply IQR capping" (use business rules instead)
- "Encode categorical to numeric" (keep as strings)
"""
       
        # Call LLM
        try:
            logger.info("[LLM] Calling Azure OpenAI for recommendations")
            logger.info(f"[LLM] Model: {self.deployment}, Temperature: 0.2")
            logger.info(f"[LLM] System prompt length: {len(system_prompt)} chars")
            logger.info(f"[LLM] User prompt length: {len(user_prompt)} chars")
            
            response = self.azure_client.chat.completions.create(
                model=self.deployment,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.2,
                max_tokens=4500,
                response_format={"type": "json_object"}  # Force valid JSON output
            )
            
            llm_response = response.choices[0].message.content
            logger.info(f"[LLM] Response received, length: {len(llm_response)} chars")
            logger.info(f"[LLM] ✅ JSON mode enabled - guaranteed valid JSON")
            
            return llm_response
        except Exception as e:
            logger.error(f"[ERROR] LLM generation failed: {e}")
            raise
   
    def _retry_failed_recommendations(
        self,
        failed_columns: List[str],
        recommendations: Dict[str, Dict],
        validation_results: Dict[str, Dict],
        columns: Dict[str, Dict],
        comprehensive_metadata: Dict[str, Any],
        ai_analysis_results: Optional[Dict[str, Any]],
        client_requirements: Optional[str]
    ) -> Tuple[Dict[str, Dict], Dict[str, Dict]]:
        """Retry failed recommendations with feedback from validator until all pass or max retries reached."""
       
        total_retry_attempt = 0
        while failed_columns and total_retry_attempt < self.max_retries:
            total_retry_attempt += 1
            logger.info(f" Retry iteration {total_retry_attempt}/{self.max_retries}: Fixing {len(failed_columns)} failed validations")
           
            columns_fixed_this_round = []
           
            for column_name in list(failed_columns):
                validation = validation_results[column_name]
                errors = validation.get('errors', [])
                warnings = validation.get('warnings', [])
                previous_code = recommendations[column_name].get('code_example', 'N/A')
               
                # Build comprehensive feedback with all error details
                error_summary = f"""
VALIDATION FAILED - ITERATION {total_retry_attempt}
Column: '{column_name}'

PREVIOUS CODE (that failed):
{previous_code}

ERRORS DETECTED ({len(errors)}):
{chr(10).join(f'{i+1}. {err}' for i, err in enumerate(errors)) if errors else 'None'}

WARNINGS ({len(warnings)}):
{chr(10).join(f'{i+1}. {warn}' for i, warn in enumerate(warnings)) if warnings else 'None'}

COLUMN METADATA:
- Data Type: {columns[column_name].get('dtype')}
- Missing %: {columns[column_name].get('missing_percentage', 0):.1f}%
- Unique Count: {columns[column_name].get('unique_count')}
- Min: {columns[column_name].get('min')}
- Max: {columns[column_name].get('max')}

REQUIREMENTS FOR CORRECTED CODE:
1. Fix ALL syntax errors - no placeholders, no incomplete code
2. Handle data types correctly for '{columns[column_name].get('dtype')}'
3. Handle missing values BEFORE any transformations
4. Be 100% executable with NO modifications needed
5. Use only pandas and numpy
6. Modify df directly, no temporary variables
7. Complete and balanced parentheses/brackets
8. DO NOT use any forbidden pandas patterns (see system prompt: .astype('Int64'), inplace=True, chained assignment, etc.)
9. DO NOT indent any code lines except import statements. All code must be top-level, not indented.

Return ONLY the corrected Python code block. No markdown, no explanations."""
               
                logger.info(f" Sending corrected code request for column '{column_name}' (iteration {total_retry_attempt})")
               
                # Call LLM for correction with enhanced prompt
                try:
                    response = self.azure_client.chat.completions.create(
                        model="gpt-4o-mini",
                        messages=[
                            {
                                "role": "system",
                                "content": "You are a Python code expert. Your task is to fix broken data transformation code. Read the validation errors carefully and return ONLY corrected executable Python code. No explanations, no markdown, just pure Python code."
                            },
                            {"role": "user", "content": error_summary}
                        ],
                        temperature=0.2,  # Lower temperature for more consistent corrections
                        max_tokens=600
                    )
                   
                    corrected_code = response.choices[0].message.content.strip()
                   
                    # Remove markdown code blocks if present
                    if corrected_code.startswith('```'):
                        lines = corrected_code.split('\n')
                        corrected_code = '\n'.join(lines[1:-1]) if len(lines) > 2 else corrected_code
                   
                    corrected_code = corrected_code.strip()
                   
                    logger.info(f" Generated corrected code for {column_name}")
                   
                    # Update recommendation with correction history
                    recommendations[column_name]['code_example'] = corrected_code
                    if 'retry_history' not in recommendations[column_name]:
                        recommendations[column_name]['retry_history'] = []
                    recommendations[column_name]['retry_history'].append({
                        'iteration': total_retry_attempt,
                        'errors': errors,
                        'previous_code': previous_code,
                        'corrected_code': corrected_code
                    })
                   
                    # Re-validate the corrected code
                    logger.info(f" Validating corrected code for {column_name}")
                    new_validation = self.validator.validate_code(
                        corrected_code,
                        column_name,
                        columns[column_name],
                        "dry_run"
                    )
                   
                    validation_results[column_name] = new_validation
                   
                    if new_validation.get('valid', False):
                        failed_columns.remove(column_name)
                        columns_fixed_this_round.append(column_name)
                        logger.info(f" FIXED: {column_name} passed validation after iteration {total_retry_attempt}")
                    else:
                        logger.warning(f" Still failing: {column_name} - Will retry in next iteration. Errors: {new_validation.get('errors', [])}")
               
                except Exception as e:
                    logger.error(f" Error calling LLM for correction on {column_name}: {str(e)}")
                    # Keep this column in failed list for next retry attempt
           
            if columns_fixed_this_round:
                logger.info(f" Iteration {total_retry_attempt} complete: Fixed {len(columns_fixed_this_round)} columns. Still failing: {len(failed_columns)}")
            else:
                logger.warning(f" Iteration {total_retry_attempt}: No columns fixed - may need different approach")
       
        # Log final status
        if not failed_columns:
            logger.info(f" SUCCESS: All validations passed within {total_retry_attempt} iterations!")
        else:
            logger.warning(f" INCOMPLETE: {len(failed_columns)} columns still failing after {total_retry_attempt} iterations. Columns: {failed_columns}")
       
        return recommendations, validation_results
   
    def _enhance_recommendations(
        self,
        recommendations_data: Dict[str, Any],
        validation_results: Dict[str, Dict],
        quality_predictions: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Enhance recommendations with validation and prediction data."""
       
        enhanced = recommendations_data.copy()
       
        # Add multi-agent metadata
        enhanced['multi_agent_metadata'] = {
            'orchestrator_version': '1.0',
            'validation_enabled': True,
            'quality_prediction_enabled': True,
            'generated_at': datetime.now().isoformat()
        }
       
        # Enhance each recommendation
        recommendations = enhanced.get('recommendations', {})
        column_predictions = quality_predictions.get('column_predictions', {})
       
        for column_name, rec_data in recommendations.items():
            # Add validation status
            validation = validation_results.get(column_name, {})
            rec_data['validation_status'] = {
                'valid': validation.get('valid', False),
                'safe_to_execute': validation.get('safe_to_execute', False),
                'errors': validation.get('errors', []),
                'warnings': validation.get('warnings', [])
            }
           
            # Add quality prediction
            prediction = column_predictions.get(column_name, {})
            rec_data['quality_prediction'] = {
                'quality_improvement_delta': prediction.get('quality_improvement', {}).get('overall_score_delta', 0),
                'risk_level': prediction.get('risk_assessment', {}).get('risk_level', 'unknown'),
                'confidence': prediction.get('confidence', 'medium'),
                'recommendation_quality': prediction.get('recommendation_quality', 'unknown'),
                'safe_to_apply': prediction.get('risk_assessment', {}).get('safe_to_apply', False)
            }
       
        # Add overall summary from quality predictions
        enhanced['multi_agent_summary'] = quality_predictions.get('overall_summary', {})
       
        return enhanced
    
    def _generate_default_recommendations(
        self,
        columns: Dict[str, Any],
        table_name: str
    ) -> Dict[str, Dict[str, Any]]:
        """
        Generate basic recommendations for columns with obvious issues.
        Used as fallback when AI doesn't generate recommendations.
        
        Args:
            columns: Column metadata
            table_name: Name of table
            
        Returns:
            Dict of column → recommendation
        """
        logger.info(f"[DEFAULT] Generating default recommendations for table '{table_name}'")
        recommendations = {}
        
        for col_name, col_info in columns.items():
            missing_pct = col_info.get('missing_percentage', col_info.get('missing_pct', 0))
            unique_count = col_info.get('unique_count', col_info.get('unique_values', 0))
            col_dtype = col_info.get('dtype', col_info.get('type', 'Unknown'))
            
            # Generate recommendation if there are issues
            if missing_pct > 10:  # More than 10% missing
                recommendations[col_name] = {
                    "table": table_name,
                    "column": col_name,
                    "data_type": col_dtype,
                    "type": "Imputation",
                    "reason": f"Column has {missing_pct:.1f}% missing values",
                    "code_example": f"df['{col_name}'] = df['{col_name}'].fillna(df['{col_name}'].median())",
                    "expected_outcome": f"Reduce missing values in {col_name}",
                    "validation_status": {
                        "valid": True,
                        "safe_to_execute": True,
                        "errors": [],
                        "warnings": []
                    },
                    "quality_prediction": {
                        "quality_improvement_delta": missing_pct * 0.5,
                        "risk_level": "low",
                        "confidence": "medium",
                        "recommendation_quality": "default_fallback",
                        "safe_to_apply": True
                    }
                }
            
            # Generate recommendation for low unique values in numeric columns
            elif unique_count <= 10 and col_dtype in ['object', 'str', 'string']:
                recommendations[col_name] = {
                    "table": table_name,
                    "column": col_name,
                    "data_type": col_dtype,
                    "type": "Format_Standardization",
                    "reason": f"Categorical column with {unique_count} unique values needs string standardization",
                    "code_example": f"df['{col_name}'] = df['{col_name}'].astype(str).str.strip().str.title()",
                    "expected_outcome": f"Standardize {col_name} for consistent pipeline processing",
                    "validation_status": {
                        "valid": True,
                        "safe_to_execute": True,
                        "errors": [],
                        "warnings": []
                    },
                    "quality_prediction": {
                        "quality_improvement_delta": 5,
                        "risk_level": "low",
                        "confidence": "medium",
                        "recommendation_quality": "default_fallback",
                        "safe_to_apply": True
                    }
                }
        
        logger.info(f"[DEFAULT] Generated {len(recommendations)} default recommendations for '{table_name}'")
        return recommendations
   
    def _log_summary(
        self,
        validation_results: Dict[str, Dict],
        quality_predictions: Dict[str, Any]
    ):
        """Log summary of multi-agent processing."""
       
        total = len(validation_results)
        valid = sum(1 for v in validation_results.values() if v.get('valid', False))
        safe = sum(1 for v in validation_results.values() if v.get('safe_to_execute', False))
       
        overall_summary = quality_predictions.get('overall_summary', {})
        quality_delta = overall_summary.get('total_quality_delta', 0)
        high_risk = len(overall_summary.get('high_risk_columns', []))
        recommended = len(overall_summary.get('recommended_columns', []))
       
        logger.info("=" * 60)
        logger.info(" MULTI-AGENT PROCESSING SUMMARY")
        logger.info("=" * 60)
        logger.info(f"Total Columns: {total}")
        logger.info(f"Valid Code: {valid}/{total} ({valid/max(total,1)*100:.1f}%)")
        logger.info(f"Safe to Execute: {safe}/{total} ({safe/max(total,1)*100:.1f}%)")
        logger.info(f"Quality Improvement: +{quality_delta:.2f} points")
        logger.info(f"High Risk Columns: {high_risk}")
        logger.info(f"Recommended for Application: {recommended}")
        logger.info("=" * 60)
 
 
# Singleton instance
_orchestrator_instance = None
 
def get_orchestrator(azure_client: AzureOpenAI, max_retries: int = 2) -> MultiAgentRAGOrchestrator:
    """Get orchestrator instance."""
    global _orchestrator_instance
    if _orchestrator_instance is None or _orchestrator_instance.azure_client != azure_client:
        _orchestrator_instance = MultiAgentRAGOrchestrator(azure_client, max_retries)
    return _orchestrator_instance
 