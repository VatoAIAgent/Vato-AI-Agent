"""
Sprint Dashboard - Iteratif Gelişim Takibi
"""

from typing import Dict, List
from dataclasses import dataclass, field
from datetime import datetime, timedelta

@dataclass
class SprintMetrics:
    """Sprint metrikleri"""
    sprint_number: int
    feature_name: str
    current_value: float
    target_value: float
    start_date: datetime
    end_date: datetime
    daily_progress: List[float] = field(default_factory=list)
    milestones: List[Dict] = field(default_factory=list)
    status: str = "active"  # active, completed, failed
    
    @property
    def progress_percentage(self) -> float:
        """İlerleme yüzdesi"""
        if self.target_value == 0:
            return 0.0
        return min((self.current_value / self.target_value) * 100, 100.0)
    
    @property
    def days_remaining(self) -> int:
        """Kalan gün sayısı"""
        return max(0, (self.end_date - datetime.now()).days)
    
    @property
    def is_on_track(self) -> bool:
        """İlerleme yolunda mı?"""
        if self.days_remaining <= 0:
            return self.current_value >= self.target_value
        
        expected_progress = ((datetime.now() - self.start_date).days / 
                             (self.end_date - self.start_date).days) * 100
        return self.progress_percentage >= expected_progress

class SprintDashboard:
    """Sprint dashboard sistemi"""
    
    def __init__(self):
        self.sprints: Dict[str, SprintMetrics] = {}
        self.global_metrics = {
            'overall_progress': 0.0,
            'active_sprints': 0,
            'completed_sprints': 0,
            'average_velocity': 0.0
        }
        self._initialize_sprints()
    
    def _initialize_sprints(self):
        """Sprint'leri başlat"""
        # Sprint 1: Error Prediction
        self.sprints['error_prediction'] = SprintMetrics(
            sprint_number=1,
            feature_name="Error Prediction",
            current_value=20.0,  # Mevcut %20
            target_value=40.0,   # Hedef %40
            start_date=datetime.now(),
            end_date=datetime.now() + timedelta(days=14),
            milestones=[
                {'day': 3, 'target': 25.0, 'description': 'Basic syntax patterns'},
                {'day': 7, 'target': 30.0, 'description': 'Logic patterns'},
                {'day': 10, 'target': 35.0, 'description': 'Learning system'},
                {'day': 14, 'target': 40.0, 'description': 'Full integration'}
            ]
        )
        
        # Sprint 2: Code Completion (planlanmış)
        self.sprints['code_completion'] = SprintMetrics(
            sprint_number=2,
            feature_name="Code Completion",
            current_value=60.0,  # Mevcut %60
            target_value=70.0,   # Ara hedef %70
            start_date=datetime.now() + timedelta(days=14),
            end_date=datetime.now() + timedelta(days=28),
            status="planned"
        )
        
        # Sprint 3: Refactoring (planlanmış)
        self.sprints['refactoring'] = SprintMetrics(
            sprint_number=3,
            feature_name="Refactoring",
            current_value=30.0,  # Mevcut %30
            target_value=45.0,   # Ara hedef %45
            start_date=datetime.now() + timedelta(days=28),
            end_date=datetime.now() + timedelta(days=42),
            status="planned"
        )
        
        # Sprint 4: User Adaptation (planlanmış)
        self.sprints['user_adaptation'] = SprintMetrics(
            sprint_number=4,
            feature_name="User Adaptation",
            current_value=10.0,  # Mevcut %10
            target_value=30.0,   # Ara hedef %30
            start_date=datetime.now() + timedelta(days=42),
            end_date=datetime.now() + timedelta(days=56),
            status="planned"
        )
        
        # Sprint 5: Project Understanding (planlanmış)
        self.sprints['project_understanding'] = SprintMetrics(
            sprint_number=5,
            feature_name="Project Understanding",
            current_value=25.0,  # Mevcut %25
            target_value=40.0,   # Ara hedef %40
            start_date=datetime.now() + timedelta(days=56),
            end_date=datetime.now() + timedelta(days=70),
            status="planned"
        )
    
    def update_progress(self, feature_name: str, new_value: float):
        """Feature ilerlemesini güncelle"""
        if feature_name in self.sprints:
            sprint = self.sprints[feature_name]
            old_value = sprint.current_value
            sprint.current_value = min(new_value, sprint.target_value)
            
            # Günlük ilerlemeyi kaydet
            today = datetime.now().date()
            if len(sprint.daily_progress) == 0 or \
               (datetime.now() - datetime.combine(today, datetime.min.time())).days > len(sprint.daily_progress):
                sprint.daily_progress.append(new_value)
            else:
                sprint.daily_progress[-1] = new_value
            
            # Milestone kontrolü
            self._check_milestones(sprint)
            
            # Global metrikleri güncelle
            self._update_global_metrics()
            
            return sprint.current_value - old_value
        return 0.0
    
    def _check_milestones(self, sprint: SprintMetrics):
        """Milestone kontrolü"""
        days_elapsed = (datetime.now() - sprint.start_date).days
        for milestone in sprint.milestones:
            if days_elapsed >= milestone['day'] and sprint.current_value >= milestone['target']:
                milestone['achieved'] = True
                milestone['achieved_date'] = datetime.now()
    
    def _update_global_metrics(self):
        """Global metrikleri güncelle"""
        active_sprints = [s for s in self.sprints.values() if s.status == "active"]
        completed_sprints = [s for s in self.sprints.values() if s.status == "completed"]
        
        self.global_metrics['active_sprints'] = len(active_sprints)
        self.global_metrics['completed_sprints'] = len(completed_sprints)
        
        if active_sprints:
            total_progress = sum(s.progress_percentage for s in active_sprints)
            self.global_metrics['overall_progress'] = total_progress / len(active_sprints)
            
            # Average velocity (points per day)
            velocities = []
            for sprint in active_sprints:
                if len(sprint.daily_progress) > 1:
                    velocity = (sprint.daily_progress[-1] - sprint.daily_progress[0]) / len(sprint.daily_progress)
                    velocities.append(velocity)
            
            if velocities:
                self.global_metrics['average_velocity'] = sum(velocities) / len(velocities)
    
    def get_sprint_status(self, feature_name: str) -> Dict:
        """Sprint durumunu al"""
        if feature_name in self.sprints:
            sprint = self.sprints[feature_name]
            
            return {
                'sprint_number': sprint.sprint_number,
                'feature_name': sprint.feature_name,
                'current_value': sprint.current_value,
                'target_value': sprint.target_value,
                'progress_percentage': sprint.progress_percentage,
                'days_remaining': sprint.days_remaining,
                'is_on_track': sprint.is_on_track,
                'status': sprint.status,
                'milestones': sprint.milestones,
                'recent_progress': sprint.daily_progress[-7:] if sprint.daily_progress else []
            }
        return {}
    
    def get_dashboard_summary(self) -> Dict:
        """Dashboard özetini al"""
        return {
            'global_metrics': self.global_metrics,
            'active_sprints': {
                name: self.get_sprint_status(name)
                for name, sprint in self.sprints.items() 
                if sprint.status == "active"
            },
            'upcoming_sprints': {
                name: self.get_sprint_status(name)
                for name, sprint in self.sprints.items() 
                if sprint.status == "planned"
            },
            'completed_sprints': {
                name: self.get_sprint_status(name)
                for name, sprint in self.sprints.items() 
                if sprint.status == "completed"
            },
            'next_milestone': self._get_next_milestone(),
            'velocity_forecast': self._get_velocity_forecast()
        }
    
    def _get_next_milestone(self) -> Dict:
        """Sonraki milestone'u al"""
        active_sprints = [s for s in self.sprints.values() if s.status == "active"]
        
        if not active_sprints:
            return {}
        
        next_milestones = []
        for sprint in active_sprints:
            days_elapsed = (datetime.now() - sprint.start_date).days
            for milestone in sprint.milestones:
                if days_elapsed < milestone['day'] and not milestone.get('achieved', False):
                    milestone['sprint'] = sprint.feature_name
                    milestone['days_until'] = milestone['day'] - days_elapsed
                    next_milestones.append(milestone)
        
        if next_milestones:
            next_milestones.sort(key=lambda x: x['days_until'])
            return next_milestones[0]
        
        return {}
    
    def _get_velocity_forecast(self) -> Dict:
        """Velocity tahmini"""
        if self.global_metrics['average_velocity'] > 0:
            # Tüm sprint'lerin bitiş tahmini
            planned_sprints = [s for s in self.sprints.values() if s.status == "planned"]
            if planned_sprints:
                total_remaining_points = sum(s.target_value - s.current_value for s in planned_sprints)
                days_to_complete = total_remaining_points / self.global_metrics['average_velocity']
                
                return {
                    'current_velocity': self.global_metrics['average_velocity'],
                    'remaining_points': total_remaining_points,
                    'estimated_days_to_complete': days_to_complete,
                    'estimated_completion_date': datetime.now() + timedelta(days=days_to_complete)
                }
        
        return {'current_velocity': 0, 'message': 'Insufficient data for forecast'}
    
    def complete_sprint(self, feature_name: str):
        """Sprint'i tamamla"""
        if feature_name in self.sprints:
            sprint = self.sprints[feature_name]
            sprint.status = "completed"
            sprint.current_value = sprint.target_value
            self._update_global_metrics()
    
    def start_next_sprint(self):
        """Sonraki sprint'i başlat"""
        planned_sprints = [s for s in self.sprints.values() if s.status == "planned"]
        if planned_sprints:
            next_sprint = min(planned_sprints, key=lambda x: x.start_date)
            next_sprint.status = "active"
            next_sprint.start_date = datetime.now()
            next_sprint.end_date = datetime.now() + timedelta(days=14)
            self._update_global_metrics()
            return next_sprint.feature_name
        return None

# Global instance
sprint_dashboard = SprintDashboard()

def update_feature_progress(feature_name: str, current_value: float):
    """Feature ilerlemesini güncelle"""
    return sprint_dashboard.update_progress(feature_name, current_value)

def get_sprint_dashboard() -> Dict:
    """Sprint dashboard'ını al"""
    return sprint_dashboard.get_dashboard_summary()

def complete_current_sprint(feature_name: str):
    """Mevcut sprint'i tamamla"""
    sprint_dashboard.complete_sprint(feature_name)
    return sprint_dashboard.start_next_sprint()
