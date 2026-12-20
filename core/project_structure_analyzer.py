"""
Sprint 5: Project Understanding System
Project-wide context analysis and intelligent suggestions
"""

import os
from typing import Dict, List, Any
from dataclasses import dataclass, field
from collections import Counter
from datetime import datetime
import logging
import ast
import re

@dataclass
class ProjectFile:
    """Project file information"""
    file_path: str
    file_type: str
    file_size: int
    last_modified: datetime
    language: str
    dependencies: List[str] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    functions: List[str] = field(default_factory=list)
    classes: List[str] = field(default_factory=list)
    complexity_score: float = 0.0
    lines_of_code: int = 0

@dataclass
class ProjectStructure:
    """Project structure information"""
    project_path: str
    total_files: int
    file_types: Dict[str, int]
    directory_structure: Dict[str, Any]
    files: List[ProjectFile]
    main_languages: List[str]
    architecture_patterns: List[str]
    dependency_graph: Dict[str, List[str]]
    complexity_metrics: Dict[str, float]

@dataclass
class ProjectContext:
    """Project context understanding"""
    project_structure: ProjectStructure
    technology_stack: List[str]
    architecture_style: str
    business_domain: str
    coding_conventions: Dict[str, Any]
    common_patterns: List[str]
    project_maturity: str
    team_size_estimate: int

class ProjectStructureAnalyzer:
    """Advanced project structure analysis system"""
    
    def __init__(self):
        self.ignored_directories = {'node_modules', '__pycache__', 'venv', 'env', '.venv', '.git', '.idea', '.vscode'}
        self.text_file_types = {
            'python', 'javascript', 'typescript', 'react', 'react_typescript', 'html',
            'css', 'scss', 'sass', 'json', 'xml', 'yaml', 'markdown', 'text', 'sql',
            'shell', 'batch', 'dockerfile', 'gitignore', 'environment'
        }
        self.analyze_large_files = False
        self.max_content_analysis_bytes = 2 * 1024 * 1024
        self.language_patterns = {
            'python': {
                'extensions': ['.py'],
                'import_pattern': r'^(?:from\s+(\S+)\s+)?import\s+(.+)$',
                'function_pattern': r'def\s+(\w+)\s*\(',
                'class_pattern': r'class\s+(\w+)(?:\s*\([^)]*\))?:'
            },
            'javascript': {
                'extensions': ['.js', '.ts', '.jsx', '.tsx'],
                'import_pattern': r'^(?:import.*from\s+[\'"]([^\'"]+)[\'"]|const\s+\w+\s*=\s*require\s*\([\'"]([^\'"]+)[\'"]\))',
                'function_pattern': r'(?:function\s+(\w+)|const\s+(\w+)\s*=\s*(?:\([^)]*\)\s*=>|\([^)]*\)\s*\{))',
                'class_pattern': r'class\s+(\w+)(?:\s+extends\s+\w+)?\s*\{'
            },
            'html': {
                'extensions': ['.html', '.htm'],
                'tag_pattern': r'<(\w+)(?:\s+[^>]*)?>',
                'script_pattern': r'<script[^>]*src=[\'"]([^\'"]+)[\'"][^>]*>'
            },
            'css': {
                'extensions': ['.css', '.scss', '.sass'],
                'rule_pattern': r'([.#]?[\w-]+)\s*\{',
                'import_pattern': r'@import\s+[\'"]([^\'"]+)[\'"]'
            }
        }
        self.architecture_indicators = {
            'mvc': ['controllers', 'models', 'views'],
            'mvc_pattern': ['controller', 'model', 'view'],
            'layered': ['src', 'lib', 'utils', 'services', 'repositories'],
            'microservice': ['service', 'api', 'gateway', 'config'],
            'component': ['components', 'pages', 'layouts', 'shared'],
            'modular': ['modules', 'features', 'packages', 'libs']
        }
        self.framework_indicators = {
            'django': ['django', 'wsgi', 'settings', 'urls', 'views'],
            'flask': ['flask', 'app', 'route', 'request'],
            'react': ['react', 'jsx', 'component', 'hooks'],
            'vue': ['vue', 'template', 'script', 'style'],
            'angular': ['angular', 'component', 'module', 'service'],
            'express': ['express', 'app', 'router', 'middleware'],
            'fastapi': ['fastapi', 'api', 'endpoint', 'pydantic'],
            'spring': ['spring', 'controller', 'service', 'repository']
        }
        self._refresh_runtime_settings()

    def _refresh_runtime_settings(self) -> None:
        """Apply runtime overrides for project-context file analysis."""
        analyze_large_files = False
        max_content_analysis_mb = 2

        try:
            from core.settings_manager import get_setting

            analyze_large_files = bool(get_setting('project_context_analyze_large_files', False))
            max_content_analysis_mb = max(1, int(get_setting('project_context_max_content_analysis_mb', 2)))
        except Exception as e:
            logging.debug(f"Project structure analyzer settings fallback in use: {e}")

        self.analyze_large_files = analyze_large_files
        self.max_content_analysis_bytes = max_content_analysis_mb * 1024 * 1024
    
    def analyze_project_structure(self, project_path: str) -> ProjectStructure:
        """Proje yapısını analiz et"""
        if not os.path.exists(project_path):
            raise ValueError(f"Project path does not exist: {project_path}")

        self._refresh_runtime_settings()
        
        # Scan project files
        files = self._scan_project_files(project_path)
        
        # Analyze directory structure
        directory_structure = self._analyze_directory_structure(project_path)
        
        # Calculate file type distribution
        file_types = Counter(file.file_type for file in files)
        
        # Determine main languages
        main_languages = self._determine_main_languages(file_types)
        
        # Detect architecture patterns
        architecture_patterns = self._detect_architecture_patterns(directory_structure, files)
        
        # Build dependency graph
        dependency_graph = self._build_dependency_graph(files)
        
        # Calculate complexity metrics
        complexity_metrics = self._calculate_complexity_metrics(files)
        
        return ProjectStructure(
            project_path=project_path,
            total_files=len(files),
            file_types=dict(file_types),
            directory_structure=directory_structure,
            files=files,
            main_languages=main_languages,
            architecture_patterns=architecture_patterns,
            dependency_graph=dependency_graph,
            complexity_metrics=complexity_metrics
        )
    
    def _scan_project_files(self, project_path: str) -> List[ProjectFile]:
        """Proje dosyalarını tara"""
        files = []
        
        for root, dirs, filenames in os.walk(project_path):
            # Skip hidden directories and common ignore patterns
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in self.ignored_directories]
            
            for filename in filenames:
                if filename.startswith('.'):
                    continue
                
                file_path = os.path.join(root, filename)
                relative_path = os.path.relpath(file_path, project_path)
                
                try:
                    # Get file info
                    stat_info = os.stat(file_path)
                    file_size = stat_info.st_size
                    last_modified = datetime.fromtimestamp(stat_info.st_mtime)
                    
                    # Determine file type and language
                    file_type = self._get_file_type(filename)
                    language = self._detect_language(file_type)
                    
                    # Analyze file content
                    file_analysis = self._analyze_file_content(file_path, language, file_type=file_type, file_size=file_size)
                    
                    project_file = ProjectFile(
                        file_path=relative_path,
                        file_type=file_type,
                        file_size=file_size,
                        last_modified=last_modified,
                        language=language,
                        dependencies=file_analysis.get('dependencies', []),
                        imports=file_analysis.get('imports', []),
                        functions=file_analysis.get('functions', []),
                        classes=file_analysis.get('classes', []),
                        complexity_score=file_analysis.get('complexity', 0.0),
                        lines_of_code=file_analysis.get('lines_of_code', 0)
                    )
                    
                    files.append(project_file)
                    
                except Exception as e:
                    logging.warning(f"Failed to analyze file {file_path}: {e}")
                    continue
        
        return files
    
    def _analyze_directory_structure(self, project_path: str) -> Dict[str, Any]:
        """Directory yapısını analiz et"""
        structure = {
            'directories': [],
            'depth': 0,
            'total_directories': 0,
            'naming_patterns': Counter(),
            'special_directories': []
        }
        
        for root, dirs, _filenames in os.walk(project_path):
            # Skip hidden directories
            dirs[:] = [d for d in dirs if not d.startswith('.')]
            
            relative_root = os.path.relpath(root, project_path)
            if relative_root != '.':
                structure['directories'].append(relative_root)
                
                # Analyze naming patterns
                dir_name = os.path.basename(relative_root)
                if dir_name.islower():
                    structure['naming_patterns']['lowercase'] += 1
                elif '_' in dir_name:
                    structure['naming_patterns']['snake_case'] += 1
                elif any(c.isupper() for c in dir_name):
                    structure['naming_patterns']['mixed_case'] += 1
                
                # Check for special directories
                if dir_name.lower() in ['src', 'lib', 'utils', 'config', 'tests', 'docs', 'assets']:
                    structure['special_directories'].append(dir_name)
            
            # Calculate depth
            depth = len(relative_root.split(os.sep)) if relative_root != '.' else 0
            structure['depth'] = max(structure['depth'], depth)
        
        structure['total_directories'] = len(structure['directories'])
        
        return structure
    
    def _get_file_type(self, filename: str) -> str:
        """File type'ını belirle"""
        ext = os.path.splitext(filename)[1].lower()
        
        type_mapping = {
            '.py': 'python',
            '.js': 'javascript',
            '.ts': 'typescript',
            '.jsx': 'react',
            '.tsx': 'react_typescript',
            '.html': 'html',
            '.htm': 'html',
            '.css': 'css',
            '.scss': 'scss',
            '.sass': 'sass',
            '.json': 'json',
            '.xml': 'xml',
            '.yaml': 'yaml',
            '.yml': 'yaml',
            '.md': 'markdown',
            '.txt': 'text',
            '.sql': 'sql',
            '.sh': 'shell',
            '.bat': 'batch',
            '.dockerfile': 'dockerfile',
            '.gitignore': 'gitignore',
            '.env': 'environment'
        }
        
        return type_mapping.get(ext, 'unknown')
    
    def _detect_language(self, file_type: str) -> str:
        """Programlama dilini tespit et"""
        language_mapping = {
            'python': 'python',
            'javascript': 'javascript',
            'typescript': 'javascript',
            'react': 'javascript',
            'react_typescript': 'javascript',
            'html': 'html',
            'css': 'css',
            'scss': 'css',
            'sass': 'css',
            'json': 'json',
            'xml': 'xml',
            'yaml': 'yaml',
            'markdown': 'text'
        }
        
        return language_mapping.get(file_type, 'unknown')
    
    def _analyze_file_content(self, file_path: str, language: str, file_type: str = 'unknown', file_size: int = 0) -> Dict[str, Any]:
        """Dosya içeriğini analiz et"""
        analysis = {
            'dependencies': [],
            'imports': [],
            'functions': [],
            'classes': [],
            'complexity': 0.0,
            'lines_of_code': 0
        }
        
        try:
            if file_type not in self.text_file_types and language == 'unknown':
                return analysis

            if file_size and file_size > self.max_content_analysis_bytes and not self.analyze_large_files:
                return analysis

            with open(file_path, encoding='utf-8', errors='ignore') as f:
                content = f.read(self.max_content_analysis_bytes + 1)
                if len(content) > self.max_content_analysis_bytes:
                    content = content[:self.max_content_analysis_bytes]
                
                # Count lines of code (non-empty, non-comment lines)
                lines = content.split('\n')
                code_lines = [line for line in lines if line.strip() and not line.strip().startswith('#') and not line.strip().startswith('//')]
                analysis['lines_of_code'] = len(code_lines)
                
                # Language-specific analysis
                if language in self.language_patterns:
                    patterns = self.language_patterns[language]
                    
                    # Extract imports/dependencies
                    if 'import_pattern' in patterns:
                        import_matches = re.findall(patterns['import_pattern'], content, re.MULTILINE)
                        for match in import_matches:
                            if isinstance(match, tuple):
                                analysis['imports'].extend([m for m in match if m])
                            else:
                                analysis['imports'].append(match)
                    
                    # Extract functions
                    if 'function_pattern' in patterns:
                        function_matches = re.findall(patterns['function_pattern'], content, re.MULTILINE)
                        for match in function_matches:
                            if isinstance(match, tuple):
                                analysis['functions'].extend([m for m in match if m])
                            else:
                                analysis['functions'].append(match)
                    
                    # Extract classes
                    if 'class_pattern' in patterns:
                        class_matches = re.findall(patterns['class_pattern'], content, re.MULTILINE)
                        for match in class_matches:
                            if isinstance(match, tuple):
                                analysis['classes'].extend([m for m in match if m])
                            else:
                                analysis['classes'].append(match)
                
                # Calculate complexity (simplified)
                if language == 'python':
                    try:
                        tree = ast.parse(content)
                        analysis['complexity'] = self._calculate_python_complexity(tree)
                    except Exception as e:
                        logging.debug(f"AST parse ignored: {e}")
                        pass
                else:
                    # Simplified complexity based on control structures
                    control_keywords = ['if', 'for', 'while', 'try', 'except', 'catch', 'switch']
                    complexity = sum(content.count(keyword) for keyword in control_keywords)
                    analysis['complexity'] = complexity
        
        except Exception as e:
            logging.warning(f"Failed to analyze content of {file_path}: {e}")
        
        return analysis
    
    def _calculate_python_complexity(self, tree: ast.AST) -> float:
        """Python kodu için complexity hesapla"""
        complexity = 1  # Base complexity
        
        for node in ast.walk(tree):
            if isinstance(node, (ast.If, ast.While, ast.For, ast.ExceptHandler, ast.With, ast.And, ast.Or)):
                complexity += 1
            elif isinstance(node, ast.FunctionDef):
                # Add complexity for function parameters
                complexity += len(node.args.args) * 0.1
            elif isinstance(node, ast.ClassDef):
                # Add complexity for class methods
                method_count = sum(1 for n in ast.walk(node) if isinstance(n, ast.FunctionDef))
                complexity += method_count * 0.2
        
        return complexity
    
    def _determine_main_languages(self, file_types: Dict[str, int]) -> List[str]:
        """Ana dilleri belirle"""
        # Map file types to languages
        language_mapping = {
            'python': 'python',
            'javascript': 'javascript',
            'typescript': 'javascript',
            'react': 'javascript',
            'react_typescript': 'javascript',
            'html': 'html',
            'css': 'css',
            'scss': 'css',
            'sass': 'css'
        }
        
        language_counts = Counter()
        for file_type, count in file_types.items():
            language = language_mapping.get(file_type, file_type)
            language_counts[language] += count
        
        # Return top 3 languages
        return [lang for lang, _ in language_counts.most_common(3)]
    
    def _detect_architecture_patterns(self, directory_structure: Dict[str, Any], files: List[ProjectFile]) -> List[str]:
        """Mimari pattern'leri tespit et"""
        detected_patterns = []
        directories = [d.lower() for d in directory_structure['directories']]
        
        # Check for architecture patterns
        for pattern, indicators in self.architecture_indicators.items():
            matches = sum(1 for indicator in indicators if any(indicator in d for d in directories))
            if matches >= 2:  # Need at least 2 matching indicators
                detected_patterns.append(pattern)
        
        # Check for frameworks
        for framework, indicators in self.framework_indicators.items():
            framework_files = [f for f in files if any(indicator in f.file_path.lower() for indicator in indicators)]
            if len(framework_files) >= 2:
                detected_patterns.append(framework)
        
        return detected_patterns
    
    def _build_dependency_graph(self, files: List[ProjectFile]) -> Dict[str, List[str]]:
        """Dependency graph oluştur"""
        dependency_graph = {}
        
        for file in files:
            dependencies = []
            
            # Add imports as dependencies
            for import_name in file.imports:
                # Try to find corresponding file
                matching_files = [f.file_path for f in files if import_name in f.file_path or import_name in f.classes or import_name in f.functions]
                dependencies.extend(matching_files)
            
            dependency_graph[file.file_path] = list(set(dependencies))  # Remove duplicates
        
        return dependency_graph
    
    def _calculate_complexity_metrics(self, files: List[ProjectFile]) -> Dict[str, float]:
        """Complexity metriklerini hesapla"""
        if not files:
            return {}
        
        total_complexity = sum(f.complexity_score for f in files)
        total_loc = sum(f.lines_of_code for f in files)
        
        return {
            'total_complexity': total_complexity,
            'average_complexity': total_complexity / len(files),
            'complexity_per_loc': total_complexity / max(total_loc, 1),
            'total_lines_of_code': total_loc,
            'average_lines_per_file': total_loc / len(files),
            'complex_files': len([f for f in files if f.complexity_score > 10])
        }

# Global instance
project_structure_analyzer = ProjectStructureAnalyzer()

def analyze_project_structure(project_path: str) -> ProjectStructure:
    """Proje yapısını analiz et"""
    return project_structure_analyzer.analyze_project_structure(project_path)
