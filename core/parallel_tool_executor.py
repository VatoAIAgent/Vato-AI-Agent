"""
Parallel Tool Executor
AI tool çağrılarını paralel çalıştırma ve dependency yönetimi
"""

import os
import time
import logging
from typing import List, Dict, Any, Tuple, Optional, Set
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict
import concurrent.futures

from core.file_write_audit import log_write_file_result


# Global terminal instance
_terminal_instance = None

def get_terminal(root_path: Optional[str] = None):
    """Global terminal instance - singleton pattern with venv support"""
    global _terminal_instance
    if _terminal_instance is None:
        from core.terminal import Terminal
        initial_root = root_path if isinstance(root_path, str) and root_path else os.getcwd()
        _terminal_instance = Terminal(initial_root)
    elif root_path and _terminal_instance.root_path != root_path:
        # Root path değiştiyse terminal'i güncelle
        _terminal_instance.set_working_directory(root_path)
    return _terminal_instance


class ToolType(Enum):
    """Tool tipleri"""
    READ_FILE = "read_file"
    WRITE_FILE = "write_file"
    SEARCH_REPLACE = "search_replace"
    SEARCH_SYMBOL = "search_symbol"
    PYTHON_SANDBOX = "python_sandbox"
    BATCH_SEARCH_REPLACE = "batch_search_replace"
    TERMINAL = "terminal"
    WEB_SEARCH = "web_search"
    LIST_FILES = "list_files"
    GIT_STATUS = "git_status"
    GIT_DIFF = "git_diff"
    RUN_TESTS = "run_tests"


@dataclass
class ToolCall:
    """Tool çağrısı"""
    id: str
    tool_type: ToolType
    parameters: Dict[str, Any]
    priority: int = 5
    dependencies: Set[str] = field(default_factory=set)  # Bağımlı olduğu tool ID'leri
    
    def __post_init__(self):
        if self.dependencies is None:
            self.dependencies = set()


@dataclass
class ToolResult:
    """Tool sonucu"""
    tool_id: str
    success: bool
    result: Any = None
    error: Optional[str] = None
    duration: float = 0.0


class ToolDependencyAnalyzer:
    """Tool çağrıları arası bağımlılık analizi"""
    
    # Tool çakışma kuralları
    CONFLICT_RULES = {
        # Aynı dosyaya yazma çakışır
        ToolType.WRITE_FILE: lambda p1, p2: p1.get('file_path') == p2.get('file_path'),
        # Aynı dosyaya okuma + yazma çakışır (yazma önce olmalı)
        (ToolType.READ_FILE, ToolType.WRITE_FILE): lambda p1, p2: p1.get('file_path') == p2.get('file_path'),
    }
    
    def __init__(self):
        self.file_operations: Dict[str, List[ToolCall]] = defaultdict(list)
    
    def analyze_dependencies(self, tools: List[ToolCall]) -> List[ToolCall]:
        """
        Tool çağrıları arası bağımlılıkları analiz et ve ekle
        
        Args:
            tools: Tool çağrıları listesi
            
        Returns:
            List[ToolCall]: Bağımlılıkları güncellenmiş tools
        """
        # Dosya bazlı gruplama
        file_reads = defaultdict(list)
        file_writes = defaultdict(list)
        
        for tool in tools:
            if tool.tool_type == ToolType.READ_FILE:
                path = tool.parameters.get('file_path', '')
                file_reads[path].append(tool)
            elif tool.tool_type == ToolType.WRITE_FILE:
                path = tool.parameters.get('file_path', '')
                file_writes[path].append(tool)
        
        # Bağımlılıkları belirle
        for tool in tools:
            if tool.tool_type == ToolType.READ_FILE:
                path = tool.parameters.get('file_path', '')
                # Bu dosyaya yazma varsa, önce yazılmalı
                if path in file_writes:
                    for write_tool in file_writes[path]:
                        # Bu read, write'dan sonra gelmeli
                        if write_tool.id != tool.id:
                            tool.dependencies.add(write_tool.id)
            
            elif tool.tool_type == ToolType.SEARCH_REPLACE:
                path = tool.parameters.get('file_path', '')
                # Önce dosyayı oku (implicit dependency)
                # Not: SEARCH_REPLACE kendi içinde okuma/yazma yapıyor
                if path in file_writes:
                    for write_tool in file_writes[path]:
                        tool.dependencies.add(write_tool.id)
        
        return tools
    
    def detect_conflicts(self, tools: List[ToolCall]) -> List[Tuple[ToolCall, ToolCall, str]]:
        """
        Tool çakışmalarını tespit et
        
        Returns:
            List of (tool1, tool2, conflict_reason) tuples
        """
        conflicts = []
        
        for i, tool1 in enumerate(tools):
            for tool2 in tools[i+1:]:
                # Aynı dosyaya yazma çakışması
                if (tool1.tool_type == ToolType.WRITE_FILE and 
                    tool2.tool_type == ToolType.WRITE_FILE):
                    if tool1.parameters.get('file_path') == tool2.parameters.get('file_path'):
                        conflicts.append((tool1, tool2, "Concurrent write to same file"))
                
                # Terminal komutları aynı working directory'de çakışabilir
                if (tool1.tool_type == ToolType.TERMINAL and 
                    tool2.tool_type == ToolType.TERMINAL):
                    # cd komutları sıralı olmalı
                    cmd1 = tool1.parameters.get('command', '')
                    cmd2 = tool2.parameters.get('command', '')
                    if cmd1.startswith('cd ') or cmd2.startswith('cd '):
                        conflicts.append((tool1, tool2, "Directory change commands must be sequential"))
        
        return conflicts


class ParallelToolExecutor:
    """
    Paralel tool executor
    - Dependency graph oluşturma
    - Paralel grup belirleme
    - Concurrent execution
    - Progress tracking
    """
    
    def __init__(self, max_concurrent: Optional[int] = None, root_path: Optional[str] = None):
        try:
            from core.adaptive_config import adaptive_get_int
            _default = adaptive_get_int('tool_max_concurrent')
        except Exception:
            _default = 4
        default_concurrent = _default if isinstance(_default, int) else 4
        self.max_concurrent = max_concurrent if max_concurrent is not None else default_concurrent
        self.root_path = os.path.abspath(root_path) if isinstance(root_path, str) and root_path else os.getcwd()
        self.dependency_analyzer = ToolDependencyAnalyzer()
        self.results: Dict[str, ToolResult] = {}
        self.progress_callback: Optional[Callable[[str, float], None]] = None

    def set_workspace_root(self, root_path: str) -> bool:
        try:
            normalized = os.path.abspath(str(root_path or "").strip())
            if not normalized or not os.path.isdir(normalized):
                return False
            self.root_path = normalized
            return True
        except Exception:
            return False
    
    def execute_parallel(self, 
                         tools: List[ToolCall],
                         progress_callback: Optional[Callable[[str, float], None]] = None) -> Dict[str, ToolResult]:
        """
        Tool'ları paralel çalıştır
        
        Args:
            tools: Tool çağrıları
            progress_callback: İlerleme callback'i (tool_id, progress)
            
        Returns:
            Dict[str, ToolResult]: Sonuçlar
        """
        self.progress_callback = progress_callback
        
        # Bağımlılıkları analiz et
        tools = self.dependency_analyzer.analyze_dependencies(tools)
        
        # Çakışmaları kontrol et
        conflicts = self.dependency_analyzer.detect_conflicts(tools)
        if conflicts:
            for t1, t2, reason in conflicts:
                logging.warning(f"[SECURITY] Tool conflict detected: {t1.id} vs {t2.id} - {reason}")
        
        # Dependency gruplarını oluştur
        groups = self._build_execution_groups(tools)
        
        # Grupları sırayla çalıştır (grup içi paralel)
        for group_idx, group in enumerate(groups):
            logging.info(f"[SECURITY] Executing group {group_idx + 1}/{len(groups)}: {len(group)} tools")
            
            self._execute_group(group)
            
            # Progress update
            progress = (group_idx + 1) / len(groups)
            if self.progress_callback:
                self.progress_callback("batch", progress)
        
        return self.results
    
    def _build_execution_groups(self, tools: List[ToolCall]) -> List[List[ToolCall]]:
        """
        Çalıştırma grupları oluştur (bağımlılıklara göre)
        
        Returns:
            List[List[ToolCall]]: Her grup içindeki tool'lar paralel çalıştırılabilir
        """
        # Kahn's algorithm for topological sort
        # Create adjacency list
        in_degree = {tool.id: 0 for tool in tools}
        dependents = defaultdict(list)
        tool_map = {tool.id: tool for tool in tools}
        
        for tool in tools:
            for dep_id in tool.dependencies:
                if dep_id in tool_map:
                    dependents[dep_id].append(tool.id)
                    in_degree[tool.id] += 1
        
        # Start with nodes having no dependencies
        groups = []
        remaining = set(tool.id for tool in tools)
        
        while remaining:
            # Find all nodes with in_degree = 0
            current_group = []
            for tool_id in list(remaining):
                if in_degree[tool_id] == 0:
                    current_group.append(tool_map[tool_id])
            
            if not current_group:
                # Circular dependency detected
                logging.error(f"[SECURITY] Circular dependency detected: {remaining}")
                break
            
            groups.append(current_group)
            
            # Remove these nodes from graph
            for tool in current_group:
                remaining.remove(tool.id)
                for dependent_id in dependents[tool.id]:
                    in_degree[dependent_id] -= 1
        
        return groups
    
    def _execute_group(self, group: List[ToolCall]):
        """Bir grup tool'u paralel çalıştır"""
        start_time = time.time()
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_concurrent) as executor:
            # Submit all tasks
            future_to_tool = {}
            for tool in group:
                future = executor.submit(self._execute_single_tool, tool)
                future_to_tool[future] = tool
            
            # Collect results
            for future in concurrent.futures.as_completed(future_to_tool):
                tool = future_to_tool[future]
                
                try:
                    result = future.result()
                    self.results[tool.id] = result
                    
                    if result.success:
                        logging.debug(f"[SECURITY] Tool succeeded: {tool.id}")
                    else:
                        logging.warning(f"[SECURITY] Tool failed: {tool.id} - {result.error}")
                    
                except Exception as e:
                    logging.error(f"[SECURITY] Tool execution error: {tool.id} - {e}")
                    self.results[tool.id] = ToolResult(
                        tool_id=tool.id,
                        success=False,
                        error=str(e),
                        duration=time.time() - start_time
                    )
    
    def _execute_single_tool(self, tool: ToolCall) -> ToolResult:
        """Tek tool çalıştır"""
        start_time = time.time()
        
        try:
            # Tool tipine göre handler çağır
            if tool.tool_type == ToolType.READ_FILE:
                result = self._execute_read_file(tool.parameters)
            elif tool.tool_type == ToolType.WRITE_FILE:
                result = self._execute_write_file(tool.parameters)
            elif tool.tool_type == ToolType.SEARCH_REPLACE:
                result = self._execute_search_replace(tool.parameters)
            elif tool.tool_type == ToolType.TERMINAL:
                result = self._execute_terminal(tool.parameters)
            elif tool.tool_type == ToolType.WEB_SEARCH:
                result = self._execute_web_search(tool.parameters)
            else:
                raise ValueError(f"Unknown tool type: {tool.tool_type}")
            
            duration = time.time() - start_time
            
            return ToolResult(
                tool_id=tool.id,
                success=True,
                result=result,
                duration=duration
            )
            
        except Exception as e:
            duration = time.time() - start_time
            return ToolResult(
                tool_id=tool.id,
                success=False,
                error=str(e),
                duration=duration
            )
    
    def _execute_read_file(self, params: Dict[str, Any]) -> str:
        """READ_FILE tool'u çalıştır"""
        from core.file_manager import FileManager
        
        file_path = params.get('file_path')
        if not isinstance(file_path, str) or not file_path:
            raise ValueError("file_path required")
        
        fm = FileManager(root_path=self.root_path)
        content = fm.read_file(file_path)
        if content is None:
            raise Exception(f"Failed to read {file_path}")
        return content
    
    def _execute_write_file(self, params: Dict[str, Any]) -> bool:
        """WRITE_FILE tool'u çalıştır"""
        from core.file_manager import FileManager

        file_path = params.get('file_path')
        content = params.get('content')

        if not isinstance(file_path, str) or not file_path or content is None:
            raise ValueError("file_path and content required")

        fm = FileManager(root_path=self.root_path)
        write_metadata: Dict[str, Any] = {}
        success = fm.write_file(file_path, content, metadata_out=write_metadata)
        log_write_file_result(
            file_path=file_path,
            write_metadata=write_metadata,
            success=success,
            actor='ai',
            action='write_file_tool',
            operation_kind='tool_write',
            executor='parallel_tool_executor',
            extra_details={'tool': 'WRITE_FILE'},
        )
        if success:
            return True
        raise Exception(f"Failed to write {file_path}")

    def _execute_search_replace(self, params: Dict[str, Any]) -> bool:
        """SEARCH_REPLACE tool'u çalıştır"""
        from core.file_manager import FileManager
        
        file_path = params.get('file_path')
        search = params.get('search')
        replace = params.get('replace')
        
        if (
            not isinstance(file_path, str)
            or not file_path
            or not isinstance(search, str)
            or not isinstance(replace, str)
        ):
            raise ValueError("file_path, search, and replace required")
        
        fm = FileManager(root_path=self.root_path)
        content = fm.read_file(file_path)
        if content is None:
            raise Exception(f"Failed to read {file_path}")
        
        # Replace
        new_content = content.replace(search, replace)
        
        if new_content == content:
            logging.warning(f"[SECURITY] No replacement made in {file_path}")
            return False
        
        # Write back
        write_success = fm.write_file(file_path, new_content)
        
        if write_success:
            return True
        else:
            raise Exception(f"Failed to write {file_path}")
    
    def _execute_terminal(self, params: Dict[str, Any]) -> str:
        """TERMINAL tool'u çalıştır - singleton terminal kullan"""
        command = params.get('command')
        working_dir = params.get('working_directory')
        if not isinstance(command, str) or not command:
            raise ValueError("command required")
        
        # Singleton terminal instance kullan - working directory ile!
        terminal = get_terminal(working_dir if isinstance(working_dir, str) else None)
        result = terminal.execute_command(command, timeout=30.0)
        
        return result or ""
    
    def _execute_web_search(self, params: Dict[str, Any]) -> str:
        """WEB_SEARCH tool'u çalıştır"""
        from core.network_security import safe_web_request
        
        url = params.get('url')
        if not url:
            raise ValueError("url required")
        
        success, content = safe_web_request(url)
        
        if success:
            return content
        else:
            raise Exception(content)


# Global executor instance
_parallel_executor = None


def get_parallel_executor(max_concurrent: Optional[int] = None, root_path: Optional[str] = None) -> ParallelToolExecutor:
    """Global parallel executor instance"""
    global _parallel_executor
    if _parallel_executor is None:
        if max_concurrent is None:
            try:
                from core.adaptive_config import adaptive_get_int
                max_concurrent = adaptive_get_int('tool_max_concurrent')
            except Exception:
                max_concurrent = 4
        if not isinstance(max_concurrent, int):
            max_concurrent = 4
        _parallel_executor = ParallelToolExecutor(max_concurrent, root_path=root_path)
    elif root_path:
        _parallel_executor.set_workspace_root(root_path)
    return _parallel_executor
