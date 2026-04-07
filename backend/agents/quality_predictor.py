"""
Quality Predictor Agent - Multi-Agent RAG System
Predicts quality improvements, impact analysis, and risk assessment based on validation results.
Uses validated code execution results to provide accurate predictions.
"""

import logging
import sys
from typing import Dict, Any, List
from datetime import datetime
from pathlib import Path
import json

# Setup logging
log_dir = Path(__file__).resolve().parent.parent.parent / "logs"
log_dir.mkdir(exist_ok=True)
log_file = log_dir / f"quality_predictor_{datetime.now().strftime('%Y%m%d')}.log"

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


class QualityPredictorAgent:
    """
    Agent responsible for predicting quality improvements based on validated transformations.
    
    Predictions include:
    1. Expected quality score improvement
    2. Risk assessment
    3. Impact on data integrity
    4. Performance considerations
    """
    
    def __init__(self):
        logger.info("📊 Quality Predictor Agent initialized")
    
    def predict_quality_impact(
        self,
        column_name: str,
        recommendation: Dict[str, Any],
        validation_result: Dict[str, Any],
        column_metadata: Dict[str, Any],
        current_quality_score: float = None
    ) -> Dict[str, Any]:
        """
        Predict quality impact of a transformation.
        
        Args:
            column_name: Name of column
            recommendation: Recommendation dict with reason, code, etc.
            validation_result: Results from code validator
            column_metadata: Column metadata (dtype, missing%, etc.)
            current_quality_score: Current overall quality score
        
        Returns:
            Dictionary with quality predictions and risk assessment
        """
        logger.info(f"📊 Predicting quality impact for column: {column_name}")
        
        prediction = {
            "column": column_name,
            "quality_improvement": {},
            "risk_assessment": {},
            "confidence": "medium",
            "recommendation_quality": "good"
        }
        
        # 1. Analyze validation results
        if not validation_result.get('valid', False):
            prediction['confidence'] = 'low'
            prediction['recommendation_quality'] = 'poor'
            prediction['risk_assessment'] = {
                'risk_level': 'high',
                'reasons': validation_result.get('errors', []),
                'safe_to_apply': False
            }
            logger.warning(f"⚠️ Low confidence prediction for {column_name} due to validation failure")
            return prediction
        
        # 2. Calculate quality improvement from validation impact
        impact = validation_result.get('estimated_impact', {})
        quality_improvement = self._calculate_quality_improvement(
            column_metadata, 
            impact, 
            recommendation
        )
        prediction['quality_improvement'] = quality_improvement
        
        # 3. Risk assessment
        risk_assessment = self._assess_risk(
            column_metadata,
            impact,
            validation_result
        )
        prediction['risk_assessment'] = risk_assessment
        
        # 4. Confidence calculation
        confidence = self._calculate_confidence(
            validation_result,
            quality_improvement,
            risk_assessment
        )
        prediction['confidence'] = confidence
        
        # 5. Overall recommendation quality
        rec_quality = self._evaluate_recommendation_quality(
            quality_improvement,
            risk_assessment,
            confidence
        )
        prediction['recommendation_quality'] = rec_quality
        
        logger.info(
            f"✅ Prediction complete for {column_name}: "
            f"Quality={rec_quality}, Confidence={confidence}, Risk={risk_assessment['risk_level']}"
        )
        
        return prediction
    
    def _calculate_quality_improvement(
        self,
        column_metadata: Dict[str, Any],
        validation_impact: Dict[str, Any],
        recommendation: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Calculate expected quality improvements."""
        improvements = {
            'overall_score_delta': 0.0,
            'specific_improvements': [],
            'metrics': {}
        }
        
        # Missing values improvement
        missing_before = validation_impact.get('missing_values_before', 0)
        missing_after = validation_impact.get('missing_values_after', 0)
        if missing_before > missing_after:
            missing_reduction = missing_before - missing_after
            missing_pct_reduction = (missing_reduction / max(missing_before, 1)) * 100
            improvements['specific_improvements'].append(
                f"Reduces missing values by {missing_reduction} ({missing_pct_reduction:.1f}%)"
            )
            improvements['metrics']['missing_values_reduced'] = missing_reduction
            improvements['overall_score_delta'] += min(5.0, missing_pct_reduction / 10)
        
        # Data type correction
        if validation_impact.get('dtype_changed', False):
            orig_dtype = validation_impact.get('original_dtype', '')
            new_dtype = validation_impact.get('new_dtype', '')
            
            # Check if it's a beneficial type change
            beneficial_changes = [
                ('object', 'int64'),
                ('object', 'float64'),
                ('object', 'datetime64'),
                ('float64', 'int64'),  # If appropriate
            ]
            
            for (from_type, to_type) in beneficial_changes:
                if from_type in orig_dtype and to_type in new_dtype:
                    improvements['specific_improvements'].append(
                        f"Corrects data type from {orig_dtype} to {new_dtype}"
                    )
                    improvements['metrics']['dtype_corrected'] = True
                    improvements['overall_score_delta'] += 3.0
                    break
        
        # Value standardization
        change_pct = validation_impact.get('change_percentage', 0)
        if 0 < change_pct < 100:  # Some but not all values changed
            improvements['specific_improvements'].append(
                f"Standardizes {change_pct:.1f}% of values"
            )
            improvements['metrics']['values_standardized_pct'] = change_pct
            improvements['overall_score_delta'] += min(2.0, change_pct / 50)
        
        # Check recommendation text for quality indicators
        rec_text = recommendation.get('recommendations', '').lower()
        reason = recommendation.get('reason', '').lower()
        
        quality_keywords = {
            'missing': 1.5,
            'outlier': 2.0,
            'normalize': 1.5,
            'standardize': 1.5,
            'clean': 2.0,
            'correct': 2.0,
            'fix': 1.5,
        }
        
        for keyword, points in quality_keywords.items():
            if keyword in rec_text or keyword in reason:
                improvements['overall_score_delta'] += points
        
        # Cap maximum improvement
        improvements['overall_score_delta'] = min(improvements['overall_score_delta'], 15.0)
        
        return improvements
    
    def _assess_risk(
        self,
        column_metadata: Dict[str, Any],
        validation_impact: Dict[str, Any],
        validation_result: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Assess risks of applying the transformation."""
        risk = {
            'risk_level': 'low',
            'risk_factors': [],
            'safe_to_apply': True,
            'mitigation_suggestions': []
        }
        
        risk_score = 0
        
        # Check for data loss
        rows_dropped = validation_impact.get('rows_dropped', 0)
        if rows_dropped > 0:
            risk['risk_factors'].append(f"May drop {rows_dropped} rows")
            risk['mitigation_suggestions'].append("Review dropped rows before applying")
            risk_score += 3
        
        # Check for column removal
        if validation_impact.get('column_dropped', False):
            risk['risk_factors'].append("Drops entire column")
            risk['mitigation_suggestions'].append("Verify column is not needed downstream")
            risk_score += 5
        
        # Check warnings
        warnings = validation_result.get('warnings', [])
        if len(warnings) > 0:
            risk['risk_factors'].extend(warnings)
            risk_score += len(warnings) * 2
        
        # Check for type conversion with missing values
        if validation_impact.get('dtype_changed', False):
            missing_after = validation_impact.get('missing_values_after', 0)
            new_dtype = validation_impact.get('new_dtype', '')
            
            if missing_after > 0 and 'int' in new_dtype:
                risk['risk_factors'].append(
                    "Type conversion to int with remaining missing values"
                )
                risk['mitigation_suggestions'].append(
                    "Use nullable Int64 dtype or ensure no NaN values remain"
                )
                risk_score += 4
        
        # Check if safe to execute flag is false
        if not validation_result.get('safe_to_execute', True):
            risk['risk_factors'].append("Code validation flagged safety concerns")
            risk['safe_to_apply'] = False
            risk_score += 10
        
        # Determine risk level
        if risk_score >= 10:
            risk['risk_level'] = 'high'
            risk['safe_to_apply'] = False
        elif risk_score >= 5:
            risk['risk_level'] = 'medium'
        else:
            risk['risk_level'] = 'low'
        
        return risk
    
    def _calculate_confidence(
        self,
        validation_result: Dict[str, Any],
        quality_improvement: Dict[str, Any],
        risk_assessment: Dict[str, Any]
    ) -> str:
        """Calculate confidence level in prediction."""
        confidence_score = 50  # Start at medium
        
        # Boost confidence if validation passed
        if validation_result.get('valid', False):
            confidence_score += 20
        
        # Boost if safe to execute
        if validation_result.get('safe_to_execute', False):
            confidence_score += 15
        
        # Boost if quality improvement is significant
        score_delta = quality_improvement.get('overall_score_delta', 0)
        if score_delta > 5:
            confidence_score += 10
        elif score_delta > 0:
            confidence_score += 5
        
        # Reduce confidence based on risk
        risk_level = risk_assessment.get('risk_level', 'low')
        if risk_level == 'high':
            confidence_score -= 30
        elif risk_level == 'medium':
            confidence_score -= 15
        
        # Reduce if there are warnings
        if len(validation_result.get('warnings', [])) > 0:
            confidence_score -= 10
        
        # Determine confidence level
        if confidence_score >= 75:
            return 'high'
        elif confidence_score >= 50:
            return 'medium'
        else:
            return 'low'
    
    def _evaluate_recommendation_quality(
        self,
        quality_improvement: Dict[str, Any],
        risk_assessment: Dict[str, Any],
        confidence: str
    ) -> str:
        """Evaluate overall recommendation quality."""
        score_delta = quality_improvement.get('overall_score_delta', 0)
        risk_level = risk_assessment.get('risk_level', 'low')
        
        # Excellent: High improvement, low risk, high confidence
        if score_delta > 8 and risk_level == 'low' and confidence == 'high':
            return 'excellent'
        
        # Good: Moderate improvement, low-medium risk
        if score_delta > 3 and risk_level in ['low', 'medium']:
            return 'good'
        
        # Fair: Some improvement but with caveats
        if score_delta > 0 and risk_level != 'high':
            return 'fair'
        
        # Poor: No improvement or high risk
        if score_delta <= 0 or risk_level == 'high':
            return 'poor'
        
        return 'fair'
    
    def predict_batch_quality(
        self,
        recommendations: Dict[str, Dict],
        validation_results: Dict[str, Dict],
        metadata_columns: Dict[str, Dict],
        current_quality_score: float = None
    ) -> Dict[str, Any]:
        """
        Predict quality improvements for batch of transformations.
        
        Args:
            recommendations: Dict of {column: recommendation_data}
            validation_results: Dict of {column: validation_result}
            metadata_columns: Dict of {column: metadata}
            current_quality_score: Current overall quality score
        
        Returns:
            Dictionary with batch predictions and overall impact
        """
        logger.info(f"📊 Batch prediction for {len(recommendations)} columns")
        
        predictions = {}
        total_quality_delta = 0.0
        risk_summary = {'low': 0, 'medium': 0, 'high': 0}
        confidence_summary = {'low': 0, 'medium': 0, 'high': 0}
        
        for column_name in recommendations.keys():
            rec = recommendations[column_name]
            validation = validation_results.get(column_name, {})
            metadata = metadata_columns.get(column_name, {})
            
            prediction = self.predict_quality_impact(
                column_name,
                rec,
                validation,
                metadata,
                current_quality_score
            )
            
            predictions[column_name] = prediction
            
            # Aggregate statistics
            total_quality_delta += prediction['quality_improvement'].get('overall_score_delta', 0)
            risk_level = prediction['risk_assessment'].get('risk_level', 'low')
            risk_summary[risk_level] += 1
            confidence_summary[prediction['confidence']] += 1
        
        # Calculate projected quality score
        projected_score = None
        if current_quality_score is not None:
            projected_score = min(100.0, current_quality_score + total_quality_delta)
        
        summary = {
            'column_predictions': predictions,
            'overall_summary': {
                'total_columns': len(predictions),
                'total_quality_delta': round(total_quality_delta, 2),
                'current_quality_score': current_quality_score,
                'projected_quality_score': projected_score,
                'risk_distribution': risk_summary,
                'confidence_distribution': confidence_summary,
                'high_risk_columns': [
                    col for col, pred in predictions.items() 
                    if pred['risk_assessment']['risk_level'] == 'high'
                ],
                'recommended_columns': [
                    col for col, pred in predictions.items()
                    if pred['risk_assessment']['safe_to_apply']  # Count ALL that passed validation
                ]
            }
        }
        
        logger.info(
            f"✅ Batch prediction complete: "
            f"Quality delta={total_quality_delta:.2f}, "
            f"High risk={risk_summary['high']}, "
            f"Safe to Apply={len(summary['overall_summary']['recommended_columns'])}/{len(predictions)}"
        )
        
        return summary


# Singleton instance
_predictor_instance = None

def get_predictor() -> QualityPredictorAgent:
    """Get singleton predictor instance."""
    global _predictor_instance
    if _predictor_instance is None:
        _predictor_instance = QualityPredictorAgent()
    return _predictor_instance
