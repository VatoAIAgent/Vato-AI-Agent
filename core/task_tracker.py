"""
Task Tracker - AI Task Completion Tracking System

Bu modül AI'ın görev takibini ve tamamlama durumunu izler.
AI görevleri tamamlandığında otomatik durdurma sinyali üretir.
"""

import logging
import re
from typing import List, Dict, Optional
from collections.abc import Callable
from datetime import datetime
import threading


class TaskTracker:
    """
    AI görevlerinin takibi ve tamamlama durumunu izler.
    Tüm görevler tamamlandığında callback çağırarak AI'ı durdurur.
    """
    
    def __init__(self):
        self._lock = threading.RLock()
        self.active_tasks: List[Dict] = []
        self.completed_tasks: List[Dict] = []
        self.all_completed_callback: Optional[Callable] = None
        self.todo_list_id: Optional[str] = None
        self.todo_list_title: str = ""
        self.created_at: Optional[datetime] = None
        self.is_active: bool = False
        
    def set_tasks(self, tasks: List[str], title: str = "Görev Listesi", list_id: Optional[str] = None):
        """
        Yeni görev listesi ayarla
        
        Args:
            tasks: Görev içerikleri listesi
            title: Liste başlığı
            list_id: Liste ID'si (None ise otomatik oluşturulur)
        """
        with self._lock:
            self.todo_list_id = list_id or f"list_{int(datetime.now().timestamp() * 1000)}"
            self.todo_list_title = title
            self.active_tasks = [
                {
                    "id": f"task_{i}",
                    "content": task,
                    "completed": False,
                    "created_at": datetime.now().isoformat(),
                    "completed_at": None
                }
                for i, task in enumerate(tasks)
            ]
            self.completed_tasks = []
            self.created_at = datetime.now()
            self.is_active = True
            
        logging.info(f"TaskTracker: {len(tasks)} tasks set for '{title}'")
        
    def mark_completed(self, task_content: str) -> bool:
        """
        Bir veya birden fazla görevi tamamlandı olarak işaretle.

        Batch-aware: AI bazen tek `<TASK_COMPLETED>` içinde birden çok görevi
        "Test 4-6 tamamlandı: A, B, ve C." gibi özet metinle bildiriyor. Tek
        string'i tek task'a fuzzy match etmeye çalışmak bu durumda eşiği
        tutturamıyor ve sessizce düşüyor (tracker batched-completion bug,
        2026-04-24). Aşağıdaki akış:
          1) Metni iki nokta + virgül + 've'/'and' ile parçalara böler.
          2) Parça varsa her parçayı tek başına _mark_single_match ile dener.
          3) Parça yoksa (düz metin) orijinal tek-match yoluna düşer.

        Args:
            task_content: Tamamlanan görevin içeriği (tek veya batch özet).

        Returns:
            bool: En az bir görev bulundu ve işaretlendi ise True.
        """
        if not task_content:
            return False

        with self._lock:
            # Fast path: already completed (prevents "target not found" debug noise
            # when AI repeats TASK_COMPLETED for auto-completed tasks).
            normalized_input = self._normalize_text(task_content)
            for task in self.active_tasks:
                if task.get("completed") and self._normalize_text(task["content"]) == normalized_input:
                    return True

            parts = self._split_batch_completion(task_content)

            any_marked = False
            all_completed = False
            if len(parts) > 1:
                for part in parts:
                    if self._mark_single_match(part):
                        any_marked = True
                # Batch parçaları threshold altı kaldıysa orijinal metin üzerinde
                # son bir tek-match denemesi yap (ör. tek cümlelik bildirim).
                if not any_marked:
                    any_marked = self._mark_single_match(task_content)
            else:
                any_marked = self._mark_single_match(task_content)

            if any_marked:
                all_completed = self._all_tasks_completed()
            else:
                logging.debug(f"Task completion target not found: {task_content[:120]}...")

        if any_marked and all_completed:
            self._fire_all_completed_callback()
        return any_marked

    def mark_completed_by_index(self, index: int) -> bool:
        """1-tabanlı pozisyonla task'ı işaretle (kanonik yol, 2026-04-24+).

        Prompt AI'dan `<TASK_COMPLETED index="N">...</TASK_COMPLETED>` formunda
        tag bekler. Text-based fuzzy match'in tüm sınır vakalarını (batch, kısa
        metin, emoji, dil farkları) bu yol atlatır.

        Args:
            index: 1-tabanlı task pozisyonu (liste sırasına göre).

        Returns:
            bool: Task bulundu ve tamamlandı olarak işaretlendi ise True.
                Zaten tamamlanmışsa veya geçerli range dışıysa False.
        """
        try:
            i = int(index)
        except (TypeError, ValueError):
            return False
        with self._lock:
            if i < 1 or i > len(self.active_tasks):
                return False
            task = self.active_tasks[i - 1]
            if task.get("completed"):
                return False
            task["completed"] = True
            task["completed_at"] = datetime.now().isoformat()
            self.completed_tasks.append(task)
            logging.info(f"Task completed (index={i}): {task['content'][:50]}...")
            all_completed = self._all_tasks_completed()
        if all_completed:
            self._fire_all_completed_callback()
        return True

    def _split_batch_completion(self, text: str) -> List[str]:
        """Batch completion metnini aday görev parçalarına böl.

        Örnek:
            "Test 4-6 tamamlandı: Çoklu dosya oluşturma (3 dosya), "
            "özel karakter/encoding testi, ve olmayan dosya okuma testi."
        →
            ["Çoklu dosya oluşturma (3 dosya)",
             "özel karakter/encoding testi",
             "olmayan dosya okuma testi"]
        """
        if not text:
            return []

        has_separator = bool(re.search(r',|\s+ve\s+|\s+and\s+', text, flags=re.IGNORECASE))
        has_batch_cue = bool(
            ':' in text
            or re.search(r'\b(?:tamamlandi|tamamlandı|completed|done|finished|bitirildi)\b', text, flags=re.IGNORECASE)
        )
        if not has_separator or not has_batch_cue:
            normalized = text.strip()
            return [normalized] if normalized else []

        # Batch özetlerinde ':' sonrası genelde task özeti içerir.
        payload = text.split(":", 1)[1] if ":" in text else text
        raw_parts = re.split(r',|\s+ve\s+|\s+and\s+', payload, flags=re.IGNORECASE)
        cleaned: List[str] = []
        seen: set = set()
        for raw in raw_parts:
            p = raw.strip().strip('.').strip()
            if not p:
                continue
            # Çok kısa fragmentler (ör. "3 dosya") task eşlemesi üretmez, atla.
            if len(p) < 4:
                continue
            key = p.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(p)
        return cleaned

    def _mark_single_match(self, task_content: str) -> bool:
        """Orijinal tek-task fuzzy match mantığı."""
        normalized_input = self._normalize_text(task_content)
        input_files = set(self._extract_task_files(task_content))
        best_task = None
        best_score = -1.0

        for task in self.active_tasks:
            if task["completed"]:
                continue

            task_content_text = task["content"]
            normalized_task = self._normalize_text(task_content_text)
            task_files = set(self._extract_task_files(task_content_text))

            score = -1.0
            if input_files:
                if not task_files:
                    continue
                overlap = input_files.intersection(task_files)
                if not overlap:
                    continue
                score = 1.0 if input_files == task_files else 0.98
            elif normalized_input == normalized_task:
                score = 1.0
            elif normalized_input in normalized_task or normalized_task in normalized_input:
                score = 0.9
            else:
                from difflib import SequenceMatcher
                score = SequenceMatcher(None, normalized_input, normalized_task).ratio()

            if score > best_score:
                best_task = task
                best_score = score

        if best_task and best_score >= 0.6:
            best_task["completed"] = True
            best_task["completed_at"] = datetime.now().isoformat()
            self.completed_tasks.append(best_task)

            logging.info(f"Task completed: {best_task['content'][:50]}...")
            # Not: _check_all_completed(), üst seviyeden `mark_completed`
            # tarafından batch tamamlandıktan sonra çağrılır. Buradan
            # çağırmak batch'te ilk eşleşmede callback'i erken tetiklerdi.
            return True

        return False

    def _extract_task_files(self, text: str) -> List[str]:
        return [
            match.lower()
            for match in re.findall(
                r'\b[a-z0-9_.-]+\.(?:html|css|js|jsx|ts|tsx|py|json|md|txt|php|xml|yaml|yml|sql|vue|scss|sh|bat|ps1|ini|toml|csv|cpp|c|h|hpp|java|go|rs|kt)\b',
                str(text or '').lower(),
            )
        ]

    def _normalize_text(self, text: str) -> str:
        """Metni karşılaştırma için normalize et"""
        # Küçük harf, boşlukları temizle, özel karakterleri kaldır
        text = text.lower().strip()
        text = re.sub(r'\s+', ' ', text)
        text = re.sub(r'[^\w\s]', '', text)
        return text
        
    def _all_tasks_completed(self) -> bool:
        """Tüm görevlerin tamamlanıp tamamlanmadığını kontrol et.

        Callers must hold ``self._lock``.
        """
        if not self.active_tasks:
            return False
        return all(task["completed"] for task in self.active_tasks)

    def _fire_all_completed_callback(self):
        """Tüm görevler tamamlandığında callback'i kilit dışında tetikle."""
        callback = None
        should_fire = False
        with self._lock:
            if self._all_tasks_completed():
                should_fire = True
                self.is_active = False
                callback = self.all_completed_callback
                logging.info("All tasks completed - triggering stop callback")
        if should_fire and callback:
            try:
                callback()
            except Exception as e:
                logging.error(f"Error in all_completed_callback: {e}")
                    
    def add_task(self, task: str) -> bool:
        """Append a new pending task to the active list.

        Used to re-inject recovery work (e.g. artifact verification) when a
        completion signal is rejected by an external gate. Duplicates are
        silently ignored so the same recovery task is not appended multiple
        times when the contract verifier rejects several times in a row.
        """
        if not task:
            return False
        normalized = self._normalize_text(task)
        with self._lock:
            for existing in self.active_tasks:
                if self._normalize_text(existing.get("content", "")) == normalized:
                    logging.info("TaskTracker: recovery task already exists, skipped: %s", task[:80])
                    return False
            if not self.is_active:
                self.is_active = True
            self.active_tasks.append({
                "id": f"task_{len(self.active_tasks)}",
                "content": task,
                "completed": False,
                "created_at": datetime.now().isoformat(),
                "completed_at": None,
            })
            logging.info("TaskTracker: appended recovery task: %s", task[:80])
        return True

    def has_active_tasks(self) -> bool:
        """Aktif (tamamlanmamış) görev var mı?"""
        with self._lock:
            if not self.is_active or not self.active_tasks:
                return False
            return any(not task["completed"] for task in self.active_tasks)
        
    def get_remaining_count(self) -> int:
        """Kalan görev sayısı"""
        with self._lock:
            if not self.active_tasks:
                return 0
            return sum(1 for task in self.active_tasks if not task["completed"])

    def get_pending_tasks(self) -> List[Dict]:
        """Şu anki tamamlanmamış görevlerin bir kopyasını döndür."""
        with self._lock:
            return [task.copy() for task in self.active_tasks if not task.get("completed")]

    def get_completion_percentage(self) -> float:
        """Tamamlanma yüzdesi (0.0 - 1.0)"""
        with self._lock:
            if not self.active_tasks:
                return 0.0
            completed = sum(1 for task in self.active_tasks if task["completed"])
            return completed / len(self.active_tasks)
        
    def on_all_completed(self, callback: Callable):
        """Tüm görevler tamamlandığında çağrılacak callback'i ayarla"""
        with self._lock:
            self.all_completed_callback = callback
        
    def get_current_task(self) -> Optional[Dict]:
        """Şu anki aktif görevi al (ilk tamamlanmamış)"""
        with self._lock:
            for task in self.active_tasks:
                if not task["completed"]:
                    return task
            return None
        
    def get_task_status(self) -> Dict:
        """Tüm görev durumunu raporla"""
        with self._lock:
            total = len(self.active_tasks)
            completed = len(self.completed_tasks)
            remaining = self.get_remaining_count()
            
            return {
                "list_id": self.todo_list_id,
                "title": self.todo_list_title,
                "is_active": self.is_active,
                "total_tasks": total,
                "completed_tasks": completed,
                "remaining_tasks": remaining,
                "completion_percentage": self.get_completion_percentage(),
                "current_task": self.get_current_task(),
                "all_completed": remaining == 0 and total > 0
            }
        
    def reset(self):
        """Tüm görevleri sıfırla"""
        with self._lock:
            self.active_tasks = []
            self.completed_tasks = []
            self.todo_list_id = None
            self.todo_list_title = ""
            self.created_at = None
            self.is_active = False
        logging.info("TaskTracker reset")
        
    def mark_all_completed(self):
        """Tüm görevleri tamamlandı olarak işaretle (acil durumlar için)"""
        with self._lock:
            for task in self.active_tasks:
                if not task["completed"]:
                    task["completed"] = True
                    task["completed_at"] = datetime.now().isoformat()
                    self.completed_tasks.append(task)
                    
            self.is_active = False
            all_completed = self._all_tasks_completed()
        logging.info("🛑 All tasks force-completed")

        if all_completed:
            self._fire_all_completed_callback()


# Global instance (singleton pattern)
_task_tracker_instance: Optional[TaskTracker] = None
_task_tracker_init_lock = threading.Lock()


def get_task_tracker() -> TaskTracker:
    """Global task tracker instance'ı al"""
    global _task_tracker_instance
    if _task_tracker_instance is None:
        with _task_tracker_init_lock:
            # Double-checked locking
            if _task_tracker_instance is None:
                _task_tracker_instance = TaskTracker()
    return _task_tracker_instance


def reset_task_tracker():
    """Global task tracker'ı sıfırla"""
    global _task_tracker_instance
    with _task_tracker_init_lock:
        if _task_tracker_instance:
            _task_tracker_instance.reset()
        _task_tracker_instance = None
