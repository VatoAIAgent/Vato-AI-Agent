"""
Sprint 4: User Adaptation System
User behavior tracking, learning, and personalization
"""

import time
import hashlib
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict
from collections import Counter
from datetime import datetime, timedelta

@dataclass
class UserAction:
    """User action data structure"""
    action_id: str
    action_type: str  # typing, completion, refactoring, file_operation
    timestamp: datetime
    file_path: str
    context: Dict[str, Any]
    details: Dict[str, Any]
    session_id: str
    
@dataclass
class UserPattern:
    """User behavior pattern"""
    pattern_id: str
    pattern_type: str  # coding_style, completion_preference, refactoring_habit
    frequency: int
    confidence: float
    last_seen: datetime
    context_triggers: List[str]
    action_data: Dict[str, Any]

@dataclass
class UserProfile:
    """User profile data"""
    user_id: str
    created_at: datetime
    last_updated: datetime
    coding_style: Dict[str, Any]
    completion_preferences: Dict[str, Any]
    refactoring_habits: Dict[str, Any]
    file_preferences: Dict[str, Any]
    session_patterns: Dict[str, Any]
    adaptation_score: float = 0.0

class UserBehaviorTracker:
    """Advanced user behavior tracking system"""
    
    def __init__(self):
        self.actions: List[UserAction] = []
        self.patterns: Dict[str, UserPattern] = {}
        self.current_session_id = self._generate_session_id()
        self.max_actions = 10000
        self.max_patterns = 1000
        self.learning_rate = 0.1
        
    def _generate_session_id(self) -> str:
        """Session ID oluştur"""
        return hashlib.md5(f"{datetime.now()}_{time.time()}".encode()).hexdigest()[:16]
    
    def track_action(self, action_type: str, file_path: str, context: Dict[str, Any], details: Dict[str, Any]) -> str:
        """User action'ını takip et"""
        action_id = hashlib.md5(f"{action_type}_{time.time()}_{file_path}".encode()).hexdigest()[:16]
        
        action = UserAction(
            action_id=action_id,
            action_type=action_type,
            timestamp=datetime.now(),
            file_path=file_path,
            context=context.copy(),
            details=details.copy(),
            session_id=self.current_session_id
        )
        
        self.actions.append(action)
        
        # Limit actions
        if len(self.actions) > self.max_actions:
            self.actions = self.actions[-self.max_actions:]
        
        # Update patterns
        self._update_patterns(action)
        
        return action_id
    
    def _update_patterns(self, action: UserAction):
        """Action'dan pattern'leri güncelle"""
        if action.action_type == "completion":
            self._update_completion_patterns(action)
        elif action.action_type == "refactoring":
            self._update_refactoring_patterns(action)
        elif action.action_type == "typing":
            self._update_typing_patterns(action)
        elif action.action_type == "file_operation":
            self._update_file_patterns(action)
    
    def _update_completion_patterns(self, action: UserAction):
        """Completion pattern'lerini güncelle"""
        completion_type = action.details.get('completion_type', 'unknown')
        accepted = action.details.get('accepted', False)
        
        pattern_key = f"completion_{completion_type}"
        
        if pattern_key not in self.patterns:
            self.patterns[pattern_key] = UserPattern(
                pattern_id=pattern_key,
                pattern_type="completion_preference",
                frequency=0,
                confidence=0.0,
                last_seen=datetime.now(),
                context_triggers=[],
                action_data={'accepted_count': 0, 'rejected_count': 0}
            )
        
        pattern = self.patterns[pattern_key]
        pattern.frequency += 1
        pattern.last_seen = datetime.now()
        
        if accepted:
            pattern.action_data['accepted_count'] += 1
        else:
            pattern.action_data['rejected_count'] += 1
        
        # Update confidence
        total = pattern.action_data['accepted_count'] + pattern.action_data['rejected_count']
        if total > 0:
            pattern.confidence = pattern.action_data['accepted_count'] / total
        
        # Add context triggers
        context_key = self._extract_context_key(action.context)
        if context_key and context_key not in pattern.context_triggers:
            pattern.context_triggers.append(context_key)
    
    def _update_refactoring_patterns(self, action: UserAction):
        """Refactoring pattern'lerini güncelle"""
        refactoring_type = action.details.get('refactoring_type', 'unknown')
        applied = action.details.get('applied', False)
        
        pattern_key = f"refactoring_{refactoring_type}"
        
        if pattern_key not in self.patterns:
            self.patterns[pattern_key] = UserPattern(
                pattern_id=pattern_key,
                pattern_type="refactoring_habit",
                frequency=0,
                confidence=0.0,
                last_seen=datetime.now(),
                context_triggers=[],
                action_data={'applied_count': 0, 'rejected_count': 0}
            )
        
        pattern = self.patterns[pattern_key]
        pattern.frequency += 1
        pattern.last_seen = datetime.now()
        
        if applied:
            pattern.action_data['applied_count'] += 1
        else:
            pattern.action_data['rejected_count'] += 1
        
        # Update confidence
        total = pattern.action_data['applied_count'] + pattern.action_data['rejected_count']
        if total > 0:
            pattern.confidence = pattern.action_data['applied_count'] / total
    
    def _update_typing_patterns(self, action: UserAction):
        """Typing pattern'lerini güncelle"""
        typing_speed = action.details.get('typing_speed', 0)
        language = action.context.get('language', 'unknown')
        
        pattern_key = f"typing_{language}"
        
        if pattern_key not in self.patterns:
            self.patterns[pattern_key] = UserPattern(
                pattern_id=pattern_key,
                pattern_type="coding_style",
                frequency=0,
                confidence=0.0,
                last_seen=datetime.now(),
                context_triggers=[],
                action_data={'avg_speed': 0, 'speed_samples': []}
            )
        
        pattern = self.patterns[pattern_key]
        pattern.frequency += 1
        pattern.last_seen = datetime.now()
        
        # Update typing speed
        pattern.action_data['speed_samples'].append(typing_speed)
        if len(pattern.action_data['speed_samples']) > 50:
            pattern.action_data['speed_samples'] = pattern.action_data['speed_samples'][-50:]
        
        if pattern.action_data['speed_samples']:
            pattern.action_data['avg_speed'] = sum(pattern.action_data['speed_samples']) / len(pattern.action_data['speed_samples'])
            pattern.confidence = min(len(pattern.action_data['speed_samples']) / 10, 1.0)
    
    def _update_file_patterns(self, action: UserAction):
        """File operation pattern'lerini güncelle"""
        operation = action.details.get('operation', 'unknown')
        file_ext = action.file_path.split('.')[-1] if '.' in action.file_path else 'unknown'
        
        pattern_key = f"file_{operation}_{file_ext}"
        
        if pattern_key not in self.patterns:
            self.patterns[pattern_key] = UserPattern(
                pattern_id=pattern_key,
                pattern_type="file_preference",
                frequency=0,
                confidence=0.0,
                last_seen=datetime.now(),
                context_triggers=[],
                action_data={'operation_count': 0}
            )
        
        pattern = self.patterns[pattern_key]
        pattern.frequency += 1
        pattern.last_seen = datetime.now()
        pattern.action_data['operation_count'] += 1
        pattern.confidence = min(pattern.frequency / 5, 1.0)
    
    def _extract_context_key(self, context: Dict[str, Any]) -> str:
        """Context'ten anahtar çıkar"""
        keys = []
        
        if 'language' in context:
            keys.append(context['language'])
        if 'file_type' in context:
            keys.append(context['file_type'])
        if 'scope' in context:
            keys.append(context['scope'])
        
        return '_'.join(keys) if keys else 'general'
    
    def get_recent_actions(self, limit: int = 100) -> List[UserAction]:
        """Son action'ları al"""
        return sorted(self.actions, key=lambda x: x.timestamp, reverse=True)[:limit]
    
    def get_patterns_by_type(self, pattern_type: str) -> List[UserPattern]:
        """Tipe göre pattern'leri al"""
        return [p for p in self.patterns.values() if p.pattern_type == pattern_type]
    
    def get_adaptation_metrics(self) -> Dict[str, Any]:
        """Adaptation metriklerini al"""
        total_actions = len(self.actions)
        total_patterns = len(self.patterns)
        
        # Pattern type distribution
        pattern_types = Counter(p.pattern_type for p in self.patterns.values())
        
        # Recent activity
        recent_actions = [a for a in self.actions if a.timestamp > datetime.now() - timedelta(hours=24)]
        
        # High confidence patterns
        high_confidence_patterns = [p for p in self.patterns.values() if p.confidence > 0.7]
        
        return {
            'total_actions': total_actions,
            'total_patterns': total_patterns,
            'pattern_types': dict(pattern_types),
            'recent_actions_24h': len(recent_actions),
            'high_confidence_patterns': len(high_confidence_patterns),
            'adaptation_score': min((total_patterns / 10) * (len(high_confidence_patterns) / max(total_patterns, 1)) * 100, 100),
            'session_duration': (datetime.now() - datetime.now()).total_seconds() if self.current_session_id else 0
        }
    
    def export_data(self) -> Dict[str, Any]:
        """Tracking verilerini dışa aktar"""
        return {
            'actions': [asdict(action) for action in self.actions[-1000:]],  # Last 1000 actions
            'patterns': {k: asdict(pattern) for k, pattern in self.patterns.items()},
            'session_id': self.current_session_id,
            'metrics': self.get_adaptation_metrics()
        }
    
    def import_data(self, data: Dict[str, Any]):
        """Tracking verilerini içe aktar"""
        if 'actions' in data:
            for action_data in data['actions']:
                action = UserAction(**action_data)
                self.actions.append(action)
        
        if 'patterns' in data:
            for pattern_id, pattern_data in data['patterns'].items():
                pattern = UserPattern(**pattern_data)
                self.patterns[pattern_id] = pattern
        
        # Limit data
        if len(self.actions) > self.max_actions:
            self.actions = self.actions[-self.max_actions:]
        
        if len(self.patterns) > self.max_patterns:
            # Keep most frequent patterns
            sorted_patterns = sorted(self.patterns.items(), key=lambda x: x[1].frequency, reverse=True)
            self.patterns = dict(sorted_patterns[:self.max_patterns])

# Global instance
user_behavior_tracker = UserBehaviorTracker()

def track_user_action(action_type: str, file_path: str, context: Dict[str, Any], details: Dict[str, Any]) -> str:
    """User action'ını takip et"""
    return user_behavior_tracker.track_action(action_type, file_path, context, details)

def get_user_patterns(pattern_type: Optional[str] = None) -> List[UserPattern]:
    """User pattern'lerini al"""
    if pattern_type:
        return user_behavior_tracker.get_patterns_by_type(pattern_type)
    return list(user_behavior_tracker.patterns.values())

def get_adaptation_metrics() -> Dict[str, Any]:
    """Adaptation metriklerini al"""
    return user_behavior_tracker.get_adaptation_metrics()
