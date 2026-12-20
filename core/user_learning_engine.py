"""
Sprint 4: User Learning Engine
Advanced pattern recognition and user profile generation
"""

from typing import Dict, List, Optional, Any
from collections import defaultdict, Counter
from datetime import datetime, timedelta
import logging

from core.user_behavior_tracker import UserAction, UserProfile, get_user_patterns

class UserLearningEngine:
    """Advanced user learning and pattern recognition engine"""
    
    def __init__(self):
        self.user_profile: Optional[UserProfile] = None
        self.learning_algorithms = {
            'coding_style': self._learn_coding_style,
            'completion_preferences': self._learn_completion_preferences,
            'refactoring_habits': self._learn_refactoring_habits,
            'file_preferences': self._learn_file_preferences
        }
        self.adaptation_thresholds = {
            'min_actions': 20,
            'confidence_threshold': 0.6,
            'pattern_frequency': 5
        }
        self.learning_rate = 0.15
        self.decay_factor = 0.95  # For old patterns
    
    def learn_from_actions(self, actions: List[UserAction]) -> UserProfile:
        """Action'lardan user profile oluştur"""
        if len(actions) < self.adaptation_thresholds['min_actions']:
            return self._create_default_profile()
        
        # Initialize or update profile
        if not self.user_profile:
            self.user_profile = self._create_default_profile()
        
        # Learn different aspects
        for aspect, algorithm in self.learning_algorithms.items():
            try:
                learned_data = algorithm(actions)
                self._update_profile_aspect(aspect, learned_data)
            except Exception as e:
                logging.error(f"Learning failed for {aspect}: {e}")
        
        # Update adaptation score
        self.user_profile.adaptation_score = self._calculate_adaptation_score(actions)
        self.user_profile.last_updated = datetime.now()
        
        return self.user_profile
    
    def _create_default_profile(self) -> UserProfile:
        """Default user profile oluştur"""
        return UserProfile(
            user_id="default_user",
            created_at=datetime.now(),
            last_updated=datetime.now(),
            coding_style={
                'indentation_style': 'spaces',
                'indentation_size': 4,
                'line_ending': 'unix',
                'preferred_languages': ['python'],
                'coding_patterns': {},
                'naming_conventions': 'snake_case'
            },
            completion_preferences={
                'preferred_types': ['variable', 'function', 'keyword'],
                'auto_apply_threshold': 0.8,
                'popup_preference': True,
                'context_weight': 0.7,
                'recent_weight': 0.3
            },
            refactoring_habits={
                'preferred_types': ['extract_method', 'rename_variable'],
                'risk_tolerance': 'medium',
                'auto_apply_safe': True,
                'frequency_threshold': 0.5
            },
            file_preferences={
                'preferred_extensions': ['.py', '.js', '.html'],
                'file_organization': 'type_based',
                'auto_save_frequency': 300,
                'backup_preference': True
            },
            session_patterns={
                'peak_productivity_hours': [],
                'common_workflows': [],
                'session_duration_preference': 120
            }
        )
    
    def _learn_coding_style(self, actions: List[UserAction]) -> Dict[str, Any]:
        """Coding style öğren"""
        typing_actions = [a for a in actions if a.action_type == 'typing']
        
        style_data = {
            'typing_speed': [],
            'language_usage': Counter(),
            'indentation_patterns': Counter(),
            'naming_patterns': Counter(),
            'code_patterns': {}
        }
        
        for action in typing_actions:
            # Language usage
            language = action.context.get('language', 'unknown')
            style_data['language_usage'][language] += 1
            
            # Typing speed
            speed = action.details.get('typing_speed', 0)
            if speed > 0:
                style_data['typing_speed'].append(speed)
            
            # Indentation patterns
            indentation = action.details.get('indentation', 'unknown')
            if indentation != 'unknown':
                style_data['indentation_patterns'][indentation] += 1
            
            # Naming patterns
            if 'variable_names' in action.details:
                for name in action.details['variable_names']:
                    if '_' in name:
                        style_data['naming_patterns']['snake_case'] += 1
                    elif any(c.isupper() for c in name[1:]):
                        style_data['naming_patterns']['camelCase'] += 1
                    else:
                        style_data['naming_patterns']['other'] += 1
        
        # Process and return learned data
        learned_style = {
            'preferred_languages': [lang for lang, _ in style_data['language_usage'].most_common(3)],
            'avg_typing_speed': sum(style_data['typing_speed']) / len(style_data['typing_speed']) if style_data['typing_speed'] else 0,
            'preferred_indentation': style_data['indentation_patterns'].most_common(1)[0][0] if style_data['indentation_patterns'] else 'spaces',
            'naming_convention': style_data['naming_patterns'].most_common(1)[0][0] if style_data['naming_patterns'] else 'snake_case',
            'language_distribution': dict(style_data['language_usage'])
        }
        
        return learned_style
    
    def _learn_completion_preferences(self, actions: List[UserAction]) -> Dict[str, Any]:
        """Completion preferences öğren"""
        completion_actions = [a for a in actions if a.action_type == 'completion']
        
        preference_data = {
            'completion_types': Counter(),
            'acceptance_rates': defaultdict(lambda: {'accepted': 0, 'total': 0}),
            'context_preferences': defaultdict(Counter),
            'timing_patterns': []
        }
        
        for action in completion_actions:
            # Completion type preferences
            comp_type = action.details.get('completion_type', 'unknown')
            preference_data['completion_types'][comp_type] += 1
            
            # Acceptance rates
            accepted = action.details.get('accepted', False)
            preference_data['acceptance_rates'][comp_type]['total'] += 1
            if accepted:
                preference_data['acceptance_rates'][comp_type]['accepted'] += 1
            
            # Context preferences
            context_key = self._extract_context_key(action.context)
            if accepted:
                preference_data['context_preferences'][context_key][comp_type] += 1
            
            # Timing patterns
            time_to_accept = action.details.get('time_to_accept', 0)
            if time_to_accept > 0:
                preference_data['timing_patterns'].append(time_to_accept)
        
        # Calculate acceptance rates
        acceptance_rates = {}
        for comp_type, data in preference_data['acceptance_rates'].items():
            if data['total'] > 0:
                acceptance_rates[comp_type] = data['accepted'] / data['total']
        
        # Process learned preferences
        learned_preferences = {
            'preferred_types': [comp_type for comp_type, _ in preference_data['completion_types'].most_common(5)],
            'acceptance_rates': acceptance_rates,
            'avg_time_to_accept': sum(preference_data['timing_patterns']) / len(preference_data['timing_patterns']) if preference_data['timing_patterns'] else 0,
            'auto_apply_threshold': self._calculate_auto_apply_threshold(acceptance_rates),
            'context_preferences': {ctx: dict(counter.most_common(3)) for ctx, counter in preference_data['context_preferences'].items()}
        }
        
        return learned_preferences
    
    def _learn_refactoring_habits(self, actions: List[UserAction]) -> Dict[str, Any]:
        """Refactoring alışkanlıkları öğren"""
        refactoring_actions = [a for a in actions if a.action_type == 'refactoring']
        
        habit_data = {
            'refactoring_types': Counter(),
            'application_rates': defaultdict(lambda: {'applied': 0, 'total': 0}),
            'risk_tolerance': Counter(),
            'timing_patterns': []
        }
        
        for action in refactoring_actions:
            # Refactoring type preferences
            ref_type = action.details.get('refactoring_type', 'unknown')
            habit_data['refactoring_types'][ref_type] += 1
            
            # Application rates
            applied = action.details.get('applied', False)
            habit_data['application_rates'][ref_type]['total'] += 1
            if applied:
                habit_data['application_rates'][ref_type]['applied'] += 1
            
            # Risk tolerance
            risk_level = action.details.get('risk_level', 'medium')
            if applied:
                habit_data['risk_tolerance'][risk_level] += 1
            
            # Timing patterns
            consideration_time = action.details.get('consideration_time', 0)
            if consideration_time > 0:
                habit_data['timing_patterns'].append(consideration_time)
        
        # Calculate application rates
        application_rates = {}
        for ref_type, data in habit_data['application_rates'].items():
            if data['total'] > 0:
                application_rates[ref_type] = data['applied'] / data['total']
        
        # Determine risk tolerance
        risk_counts = habit_data['risk_tolerance']
        total_risk_actions = sum(risk_counts.values())
        risk_tolerance = 'medium'
        if total_risk_actions > 0:
            high_risk_ratio = risk_counts.get('high', 0) / total_risk_actions
            low_risk_ratio = risk_counts.get('low', 0) / total_risk_actions
            if high_risk_ratio > 0.3:
                risk_tolerance = 'high'
            elif low_risk_ratio > 0.7:
                risk_tolerance = 'low'
        
        # Process learned habits
        learned_habits = {
            'preferred_types': [ref_type for ref_type, _ in habit_data['refactoring_types'].most_common(5)],
            'application_rates': application_rates,
            'risk_tolerance': risk_tolerance,
            'avg_consideration_time': sum(habit_data['timing_patterns']) / len(habit_data['timing_patterns']) if habit_data['timing_patterns'] else 0,
            'auto_apply_safe': application_rates.get('extract_method', 0) > 0.7
        }
        
        return learned_habits
    
    def _learn_file_preferences(self, actions: List[UserAction]) -> Dict[str, Any]:
        """File preferences öğren"""
        file_actions = [a for a in actions if a.action_type == 'file_operation']
        
        preference_data = {
            'file_extensions': Counter(),
            'operation_patterns': defaultdict(Counter),
            'timing_patterns': defaultdict(list),
            'organization_patterns': Counter()
        }
        
        for action in file_actions:
            # File extension preferences
            file_ext = action.file_path.split('.')[-1] if '.' in action.file_path else 'unknown'
            preference_data['file_extensions'][file_ext] += 1
            
            # Operation patterns
            operation = action.details.get('operation', 'unknown')
            preference_data['operation_patterns'][file_ext][operation] += 1
            
            # Timing patterns
            operation_time = action.details.get('operation_time', 0)
            if operation_time > 0:
                preference_data['timing_patterns'][operation].append(operation_time)
            
            # Organization patterns (simplified)
            if 'directory' in action.context:
                directory = action.context['directory']
                preference_data['organization_patterns'][directory] += 1
        
        # Process learned preferences
        learned_preferences = {
            'preferred_extensions': [ext for ext, _ in preference_data['file_extensions'].most_common(5)],
            'operation_patterns': {ext: dict(counter.most_common(3)) for ext, counter in preference_data['operation_patterns'].items()},
            'avg_operation_times': {op: sum(times) / len(times) for op, times in preference_data['timing_patterns'].items() if times},
            'file_organization': self._determine_organization_pattern(preference_data['organization_patterns']),
            'auto_save_frequency': self._calculate_auto_save_frequency(file_actions)
        }
        
        return learned_preferences
    
    def _update_profile_aspect(self, aspect: str, learned_data: Dict[str, Any]):
        """Profile aspect'ini güncelle"""
        if not self.user_profile:
            return
        
        if aspect == 'coding_style':
            self.user_profile.coding_style.update(learned_data)
        elif aspect == 'completion_preferences':
            self.user_profile.completion_preferences.update(learned_data)
        elif aspect == 'refactoring_habits':
            self.user_profile.refactoring_habits.update(learned_data)
        elif aspect == 'file_preferences':
            self.user_profile.file_preferences.update(learned_data)
    
    def _calculate_adaptation_score(self, actions: List[UserAction]) -> float:
        """Adaptation score hesapla"""
        if len(actions) < self.adaptation_thresholds['min_actions']:
            return 0.0
        
        # Base score from action count
        action_score = min(len(actions) / 100, 1.0) * 30
        
        # Pattern diversity score
        patterns = get_user_patterns()
        pattern_diversity = len(set(p.pattern_type for p in patterns)) / 4.0 * 25  # 4 pattern types max
        
        # Confidence score
        high_confidence_patterns = [p for p in patterns if p.confidence > 0.7]
        confidence_score = len(high_confidence_patterns) / max(len(patterns), 1) * 25
        
        # Recency score (recent activity)
        recent_actions = [a for a in actions if a.timestamp > datetime.now() - timedelta(days=7)]
        recency_score = len(recent_actions) / max(len(actions), 1) * 20
        
        total_score = action_score + pattern_diversity + confidence_score + recency_score
        return min(total_score, 100.0)
    
    def _extract_context_key(self, context: Dict[str, Any]) -> str:
        """Context'ten anahtar çıkar"""
        keys = []
        if 'language' in context:
            keys.append(context['language'])
        if 'file_type' in context:
            keys.append(context['file_type'])
        return '_'.join(keys) if keys else 'general'
    
    def _calculate_auto_apply_threshold(self, acceptance_rates: Dict[str, float]) -> float:
        """Auto-apply threshold hesapla"""
        if not acceptance_rates:
            return 0.8
        
        avg_acceptance = sum(acceptance_rates.values()) / len(acceptance_rates)
        return min(max(avg_acceptance + 0.1, 0.6), 0.95)
    
    def _determine_organization_pattern(self, organization_patterns: Counter) -> str:
        """File organization pattern'ini belirle"""
        if not organization_patterns:
            return 'flat'
        
        most_common = organization_patterns.most_common(1)[0][0]
        
        if 'src' in most_common or 'lib' in most_common:
            return 'type_based'
        elif any(level in most_common for level in ['components', 'pages', 'utils']):
            return 'feature_based'
        else:
            return 'flat'
    
    def _calculate_auto_save_frequency(self, file_actions: List[UserAction]) -> int:
        """Auto-save frequency hesapla"""
        save_actions = [a for a in file_actions if a.details.get('operation') == 'save']
        
        if len(save_actions) < 2:
            return 300  # 5 minutes default
        
        # Calculate average time between saves
        save_times = [a.timestamp for a in sorted(save_actions, key=lambda x: x.timestamp)]
        intervals = []
        
        for i in range(1, len(save_times)):
            interval = (save_times[i] - save_times[i-1]).total_seconds()
            intervals.append(interval)
        
        if intervals:
            avg_interval = sum(intervals) / len(intervals)
            return int(min(max(avg_interval / 2, 60), 600))  # Between 1-10 minutes
        
        return 300
    
    def get_user_profile(self) -> Optional[UserProfile]:
        """User profile'ı al"""
        return self.user_profile
    
    def update_profile(self, new_actions: List[UserAction]):
        """Profile'ı güncelle"""
        self.learn_from_actions(new_actions)
    
    def export_profile(self) -> Dict[str, Any]:
        """Profile'ı dışa aktar"""
        if not self.user_profile:
            return {}
        
        return {
            'user_id': self.user_profile.user_id,
            'created_at': self.user_profile.created_at.isoformat(),
            'last_updated': self.user_profile.last_updated.isoformat(),
            'adaptation_score': self.user_profile.adaptation_score,
            'coding_style': self.user_profile.coding_style,
            'completion_preferences': self.user_profile.completion_preferences,
            'refactoring_habits': self.user_profile.refactoring_habits,
            'file_preferences': self.user_profile.file_preferences,
            'session_patterns': self.user_profile.session_patterns
        }

# Global instance
user_learning_engine = UserLearningEngine()

def learn_user_profile(actions: List[UserAction]) -> UserProfile:
    """User profile öğren"""
    return user_learning_engine.learn_from_actions(actions)

def get_current_user_profile() -> Optional[UserProfile]:
    """Mevcut user profile'ı al"""
    return user_learning_engine.get_user_profile()

def update_user_profile(new_actions: List[UserAction]):
    """User profile'ı güncelle"""
    user_learning_engine.update_profile(new_actions)
