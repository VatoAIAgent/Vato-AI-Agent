"""
Sprint 4: Personalization System
User-adaptive suggestion ranking and personalization
"""

from typing import Dict, List, Any
from dataclasses import dataclass

from core.user_learning_engine import get_current_user_profile, UserProfile

@dataclass
class PersonalizedSuggestion:
    """Personalized suggestion data structure"""
    original_suggestion: Any
    personalized_rank: float
    personalization_factors: Dict[str, float]
    confidence_adjustment: float
    user_context_match: float
    priority_boost: float

class PersonalizationEngine:
    """Advanced personalization and adaptation engine"""
    
    def __init__(self):
        self.personalization_weights = {
            'user_preference': 0.4,
            'context_match': 0.3,
            'recent_activity': 0.2,
            'pattern_confidence': 0.1
        }
        self.adaptation_factors = {
            'completion': {
                'type_preference': 0.3,
                'acceptance_history': 0.4,
                'context_relevance': 0.3
            },
            'refactoring': {
                'type_preference': 0.3,
                'risk_tolerance': 0.3,
                'success_history': 0.4
            },
            'error_prediction': {
                'severity_preference': 0.4,
                'accuracy_history': 0.3,
                'context_relevance': 0.3
            }
        }
        self.learning_rate = 0.1
        self.decay_factor = 0.9
    
    def personalize_completions(self, completions: List[Any], context: Dict[str, Any]) -> List[PersonalizedSuggestion]:
        """Code completion'ları kişiselleştir"""
        user_profile = get_current_user_profile()
        if not user_profile:
            return self._create_default_personalized_suggestions(completions)
        
        personalized_suggestions = []
        
        for completion in completions:
            personalization = self._personalize_completion(completion, user_profile, context)
            personalized_suggestions.append(personalization)
        
        # Sort by personalized rank
        personalized_suggestions.sort(key=lambda x: x.personalized_rank, reverse=True)
        
        return personalized_suggestions
    
    def personalize_refactorings(self, refactorings: List[Any], context: Dict[str, Any]) -> List[PersonalizedSuggestion]:
        """Refactoring önerilerini kişiselleştir"""
        user_profile = get_current_user_profile()
        if not user_profile:
            return self._create_default_personalized_suggestions(refactorings)
        
        personalized_suggestions = []
        
        for refactoring in refactorings:
            personalization = self._personalize_refactoring(refactoring, user_profile, context)
            personalized_suggestions.append(personalization)
        
        # Sort by personalized rank
        personalized_suggestions.sort(key=lambda x: x.personalized_rank, reverse=True)
        
        return personalized_suggestions
    
    def personalize_error_predictions(self, predictions: List[Any], context: Dict[str, Any]) -> List[PersonalizedSuggestion]:
        """Error prediction'ları kişiselleştir"""
        user_profile = get_current_user_profile()
        if not user_profile:
            return self._create_default_personalized_suggestions(predictions)
        
        personalized_suggestions = []
        
        for prediction in predictions:
            personalization = self._personalize_error_prediction(prediction, user_profile, context)
            personalized_suggestions.append(personalization)
        
        # Sort by personalized rank
        personalized_suggestions.sort(key=lambda x: x.personalized_rank, reverse=True)
        
        return personalized_suggestions
    
    def _personalize_completion(self, completion: Any, user_profile: UserProfile, context: Dict[str, Any]) -> PersonalizedSuggestion:
        """Completion'ı kişiselleştir"""
        factors = {}
        
        # Type preference factor
        completion_type = getattr(completion, 'type', 'unknown')
        preferred_types = user_profile.completion_preferences.get('preferred_types', [])
        type_preference = 1.0 if completion_type in preferred_types else 0.5
        factors['type_preference'] = type_preference
        
        # Acceptance history factor
        acceptance_rates = user_profile.completion_preferences.get('acceptance_rates', {})
        acceptance_rate = acceptance_rates.get(completion_type, 0.5)
        factors['acceptance_history'] = acceptance_rate
        
        # Context relevance factor
        context_relevance = self._calculate_context_relevance(completion, context, user_profile)
        factors['context_relevance'] = context_relevance
        
        # Recent activity factor
        recent_activity = self._calculate_recent_activity_factor(completion, user_profile)
        factors['recent_activity'] = recent_activity
        
        # Pattern confidence factor
        pattern_confidence = self._get_pattern_confidence(completion, user_profile)
        factors['pattern_confidence'] = pattern_confidence
        
        # Calculate personalized rank
        base_confidence = getattr(completion, 'confidence', 0.5)
        personalized_rank = self._calculate_personalized_rank(base_confidence, factors, 'completion')
        
        # Calculate confidence adjustment
        confidence_adjustment = self._calculate_confidence_adjustment(factors, 'completion')
        
        # Calculate user context match
        user_context_match = self._calculate_user_context_match(completion, context, user_profile)
        
        # Calculate priority boost
        priority_boost = self._calculate_priority_boost(completion, user_profile)
        
        return PersonalizedSuggestion(
            original_suggestion=completion,
            personalized_rank=personalized_rank,
            personalization_factors=factors,
            confidence_adjustment=confidence_adjustment,
            user_context_match=user_context_match,
            priority_boost=priority_boost
        )
    
    def _personalize_refactoring(self, refactoring: Any, user_profile: UserProfile, context: Dict[str, Any]) -> PersonalizedSuggestion:
        """Refactoring'ı kişiselleştir"""
        factors = {}
        
        # Type preference factor
        refactoring_type = getattr(refactoring, 'suggestion_type', 'unknown')
        preferred_types = user_profile.refactoring_habits.get('preferred_types', [])
        type_preference = 1.0 if refactoring_type in preferred_types else 0.5
        factors['type_preference'] = type_preference
        
        # Risk tolerance factor
        risk_level = getattr(refactoring, 'risk_level', 'medium')
        user_risk_tolerance = user_profile.refactoring_habits.get('risk_tolerance', 'medium')
        risk_match = self._calculate_risk_match(risk_level, user_risk_tolerance)
        factors['risk_tolerance'] = risk_match
        
        # Success history factor
        application_rates = user_profile.refactoring_habits.get('application_rates', {})
        success_rate = application_rates.get(refactoring_type, 0.5)
        factors['success_history'] = success_rate
        
        # Context relevance factor
        context_relevance = self._calculate_context_relevance(refactoring, context, user_profile)
        factors['context_relevance'] = context_relevance
        
        # Recent activity factor
        recent_activity = self._calculate_recent_activity_factor(refactoring, user_profile)
        factors['recent_activity'] = recent_activity
        
        # Calculate personalized rank
        base_confidence = getattr(refactoring, 'confidence', 0.5)
        personalized_rank = self._calculate_personalized_rank(base_confidence, factors, 'refactoring')
        
        # Calculate confidence adjustment
        confidence_adjustment = self._calculate_confidence_adjustment(factors, 'refactoring')
        
        # Calculate user context match
        user_context_match = self._calculate_user_context_match(refactoring, context, user_profile)
        
        # Calculate priority boost
        priority_boost = self._calculate_priority_boost(refactoring, user_profile)
        
        return PersonalizedSuggestion(
            original_suggestion=refactoring,
            personalized_rank=personalized_rank,
            personalization_factors=factors,
            confidence_adjustment=confidence_adjustment,
            user_context_match=user_context_match,
            priority_boost=priority_boost
        )
    
    def _personalize_error_prediction(self, prediction: Any, user_profile: UserProfile, context: Dict[str, Any]) -> PersonalizedSuggestion:
        """Error prediction'ı kişiselleştir"""
        factors = {}
        
        # Severity preference factor
        severity = getattr(prediction, 'severity', 'medium')
        severity_preference = self._calculate_severity_preference(severity, user_profile)
        factors['severity_preference'] = severity_preference
        
        # Accuracy history factor
        # This would track if user finds predictions helpful
        accuracy_preference = 0.7  # Default - would be learned from user feedback
        factors['accuracy_history'] = accuracy_preference
        
        # Context relevance factor
        context_relevance = self._calculate_context_relevance(prediction, context, user_profile)
        factors['context_relevance'] = context_relevance
        
        # Recent activity factor
        recent_activity = self._calculate_recent_activity_factor(prediction, user_profile)
        factors['recent_activity'] = recent_activity
        
        # Calculate personalized rank
        base_confidence = getattr(prediction, 'confidence', 0.5)
        personalized_rank = self._calculate_personalized_rank(base_confidence, factors, 'error_prediction')
        
        # Calculate confidence adjustment
        confidence_adjustment = self._calculate_confidence_adjustment(factors, 'error_prediction')
        
        # Calculate user context match
        user_context_match = self._calculate_user_context_match(prediction, context, user_profile)
        
        # Calculate priority boost
        priority_boost = self._calculate_priority_boost(prediction, user_profile)
        
        return PersonalizedSuggestion(
            original_suggestion=prediction,
            personalized_rank=personalized_rank,
            personalization_factors=factors,
            confidence_adjustment=confidence_adjustment,
            user_context_match=user_context_match,
            priority_boost=priority_boost
        )
    
    def _calculate_context_relevance(self, suggestion: Any, context: Dict[str, Any], user_profile: UserProfile) -> float:
        """Context relevance hesapla"""
        relevance = 0.0
        
        # Language match
        suggestion_language = getattr(suggestion, 'language', None)
        context_language = context.get('language', 'unknown')
        preferred_languages = user_profile.coding_style.get('preferred_languages', [])
        
        if suggestion_language == context_language:
            relevance += 0.4
        elif context_language in preferred_languages:
            relevance += 0.2
        
        # File type match
        if 'file_type' in context:
            preferred_extensions = user_profile.file_preferences.get('preferred_extensions', [])
            if context['file_type'] in preferred_extensions:
                relevance += 0.3
        
        # Scope match
        if 'scope' in context:
            # This would match user's preferred coding patterns
            relevance += 0.3
        
        return min(relevance, 1.0)
    
    def _calculate_recent_activity_factor(self, suggestion: Any, user_profile: UserProfile) -> float:
        """Recent activity factor hesapla"""
        # This would check if user has recently used similar suggestions
        # Simplified implementation
        return 0.7  # Default value
    
    def _get_pattern_confidence(self, suggestion: Any, user_profile: UserProfile) -> float:
        """Pattern confidence al"""
        # This would get confidence from learned patterns
        return 0.6  # Default value
    
    def _calculate_personalized_rank(self, base_confidence: float, factors: Dict[str, float], suggestion_type: str) -> float:
        """Personalized rank hesapla"""
        weights = self.adaptation_factors.get(suggestion_type, {})
        
        weighted_score = base_confidence * 0.5  # Base weight
        
        for factor_name, factor_value in factors.items():
            weight = weights.get(factor_name, 0.1)
            weighted_score += factor_value * weight
        
        return min(weighted_score, 1.0)
    
    def _calculate_confidence_adjustment(self, factors: Dict[str, float], suggestion_type: str) -> float:
        """Confidence adjustment hesapla"""
        # Calculate average factor strength
        avg_factor = sum(factors.values()) / len(factors) if factors else 0.5
        
        # Adjust confidence based on factor strength
        if avg_factor > 0.7:
            return 0.1  # Boost confidence
        elif avg_factor < 0.3:
            return -0.1  # Reduce confidence
        else:
            return 0.0  # No adjustment
    
    def _calculate_user_context_match(self, suggestion: Any, context: Dict[str, Any], user_profile: UserProfile) -> float:
        """User context match hesapla"""
        match_score = 0.0
        
        # Check if context matches user preferences
        if 'language' in context:
            preferred_languages = user_profile.coding_style.get('preferred_languages', [])
            if context['language'] in preferred_languages:
                match_score += 0.4
        
        if 'file_type' in context:
            preferred_extensions = user_profile.file_preferences.get('preferred_extensions', [])
            if context['file_type'] in preferred_extensions:
                match_score += 0.3
        
        # Add more context matching logic here
        
        return min(match_score, 1.0)
    
    def _calculate_priority_boost(self, suggestion: Any, user_profile: UserProfile) -> float:
        """Priority boost hesapla"""
        boost = 0.0
        
        # Boost based on user's preferred patterns
        suggestion_type = getattr(suggestion, 'type', getattr(suggestion, 'suggestion_type', 'unknown'))
        
        if suggestion_type in user_profile.completion_preferences.get('preferred_types', []):
            boost += 0.2
        
        if suggestion_type in user_profile.refactoring_habits.get('preferred_types', []):
            boost += 0.2
        
        return min(boost, 0.5)
    
    def _calculate_risk_match(self, risk_level: str, user_risk_tolerance: str) -> float:
        """Risk match hesapla"""
        risk_order = {'low': 1, 'medium': 2, 'high': 3}
        
        try:
            user_risk_num = risk_order.get(user_risk_tolerance, 2)
            suggestion_risk_num = risk_order.get(risk_level, 2)
            
            # Perfect match gets 1.0, adjacent gets 0.7, opposite gets 0.3
            diff = abs(user_risk_num - suggestion_risk_num)
            if diff == 0:
                return 1.0
            elif diff == 1:
                return 0.7
            else:
                return 0.3
        except Exception:
            return 0.5
    
    def _calculate_severity_preference(self, severity: str, user_profile: UserProfile) -> float:
        """Severity preference hesapla"""
        # This would be learned from user behavior
        # For now, assume users prefer medium severity
        if severity == 'medium':
            return 0.8
        elif severity == 'high':
            return 0.6
        else:
            return 0.4
    
    def _create_default_personalized_suggestions(self, suggestions: List[Any]) -> List[PersonalizedSuggestion]:
        """Default personalized suggestions oluştur"""
        personalized = []
        
        for suggestion in suggestions:
            personalized.append(PersonalizedSuggestion(
                original_suggestion=suggestion,
                personalized_rank=getattr(suggestion, 'confidence', 0.5),
                personalization_factors={},
                confidence_adjustment=0.0,
                user_context_match=0.5,
                priority_boost=0.0
            ))
        
        return personalized
    
    def learn_from_feedback(self, suggestion: Any, accepted: bool, context: Dict[str, Any]):
        """User feedback'den öğren"""
        # This would update the personalization model based on user feedback
        # Implementation would depend on the specific feedback mechanism
        pass
    
    def get_personalization_metrics(self) -> Dict[str, Any]:
        """Personalization metriklerini al"""
        user_profile = get_current_user_profile()
        
        if not user_profile:
            return {
                'personalization_active': False,
                'adaptation_score': 0.0,
                'profile_completeness': 0.0
            }
        
        # Calculate profile completeness
        completeness = 0.0
        if user_profile.coding_style:
            completeness += 0.25
        if user_profile.completion_preferences:
            completeness += 0.25
        if user_profile.refactoring_habits:
            completeness += 0.25
        if user_profile.file_preferences:
            completeness += 0.25
        
        return {
            'personalization_active': True,
            'adaptation_score': user_profile.adaptation_score,
            'profile_completeness': completeness,
            'preferred_languages': user_profile.coding_style.get('preferred_languages', []),
            'completion_preferences': len(user_profile.completion_preferences.get('preferred_types', [])),
            'refactoring_preferences': len(user_profile.refactoring_habits.get('preferred_types', []))
        }

# Global instance
personalization_engine = PersonalizationEngine()

def personalize_suggestions(suggestions: List[Any], suggestion_type: str, context: Dict[str, Any]) -> List[PersonalizedSuggestion]:
    """Suggestion'ları kişiselleştir"""
    if suggestion_type == 'completion':
        return personalization_engine.personalize_completions(suggestions, context)
    elif suggestion_type == 'refactoring':
        return personalization_engine.personalize_refactorings(suggestions, context)
    elif suggestion_type == 'error_prediction':
        return personalization_engine.personalize_error_predictions(suggestions, context)
    else:
        return personalization_engine._create_default_personalized_suggestions(suggestions)

def get_personalization_metrics() -> Dict[str, Any]:
    """Personalization metriklerini al"""
    return personalization_engine.get_personalization_metrics()
