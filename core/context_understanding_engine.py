"""
Sprint 5: Context Understanding Engine
Project context analysis and understanding
"""

import os
from typing import Dict, List, Any
from dataclasses import dataclass
from collections import defaultdict, Counter

from core.project_structure_analyzer import ProjectStructure, analyze_project_structure

@dataclass
class UnderstandingProjectContext:
    """Project context understanding"""
    project_structure: ProjectStructure
    technology_stack: List[str]
    architecture_style: str
    business_domain: str
    coding_conventions: Dict[str, Any]
    common_patterns: List[str]
    project_maturity: str
    team_size_estimate: int

class ContextUnderstandingEngine:
    """Advanced project context understanding system"""
    
    def __init__(self):
        self.technology_indicators = {
            'web_frameworks': {
                'django': ['django', 'wsgi', 'settings.py', 'urls.py', 'views.py'],
                'flask': ['flask', 'app.py', 'route', 'request'],
                'express': ['express', 'app.js', 'router', 'middleware'],
                'fastapi': ['fastapi', 'api', 'endpoint', 'pydantic'],
                'spring': ['spring', 'controller', 'service', 'repository'],
                'rails': ['rails', 'routes.rb', 'application.rb', 'models']
            },
            'frontend_frameworks': {
                'react': ['react', 'jsx', 'component', 'hooks', 'useState'],
                'vue': ['vue', 'template', 'script', 'style', 'data()'],
                'angular': ['angular', 'component', 'module', 'service', 'ng'],
                'svelte': ['svelte', 'script', 'export', 'let'],
                'next': ['next', 'pages', 'api', 'getStaticProps']
            },
            'databases': {
                'postgresql': ['postgresql', 'psycopg2', 'sqlalchemy', 'psql'],
                'mysql': ['mysql', 'pymysql', 'mysql-connector', 'mysql2'],
                'mongodb': ['mongodb', 'pymongo', 'mongoose', 'mongo'],
                'redis': ['redis', 'redis-py', 'ioredis', 'redis'],
                'sqlite': ['sqlite', 'sqlite3', 'sqlalchemy', 'db.sqlite3']
            },
            'testing_frameworks': {
                'pytest': ['pytest', 'test_', 'conftest.py', 'fixture'],
                'jest': ['jest', 'test', 'describe', 'it', 'expect'],
                'mocha': ['mocha', 'describe', 'it', 'before', 'after'],
                'unittest': ['unittest', 'TestCase', 'setUp', 'tearDown'],
                'jasmine': ['jasmine', 'describe', 'it', 'spyOn']
            },
            'build_tools': {
                'webpack': ['webpack', 'webpack.config.js', 'bundle', 'loader'],
                'vite': ['vite', 'vite.config.js', 'dev', 'build'],
                'npm': ['npm', 'package.json', 'node_modules', 'scripts'],
                'yarn': ['yarn', 'yarn.lock', 'package.json'],
                'pip': ['pip', 'requirements.txt', 'setup.py', 'pipenv'],
                'maven': ['maven', 'pom.xml', 'mvn', 'repository'],
                'gradle': ['gradle', 'build.gradle', 'gradlew', 'dependencies']
            },
            'cloud_services': {
                'aws': ['aws', 'boto3', 's3', 'ec2', 'lambda'],
                'azure': ['azure', 'blob', 'cosmos', 'functions'],
                'gcp': ['gcp', 'google-cloud', 'storage', 'compute'],
                'docker': ['docker', 'dockerfile', 'container', 'image'],
                'kubernetes': ['kubernetes', 'k8s', 'deployment', 'service']
            }
        }
        self.architecture_styles = {
            'monolithic': ['single', 'app.py', 'main.py', 'index.js', 'server.js'],
            'microservices': ['service', 'api', 'gateway', 'microservice'],
            'mvc': ['model', 'view', 'controller', 'mvc'],
            'layered': ['layer', 'service', 'repository', 'dao'],
            'event_driven': ['event', 'publisher', 'subscriber', 'queue'],
            'serverless': ['lambda', 'function', 'serverless', 'faas']
        }
        self.business_domains = {
            'ecommerce': ['product', 'cart', 'order', 'payment', 'inventory'],
            'social': ['user', 'post', 'comment', 'like', 'follow'],
            'finance': ['account', 'transaction', 'payment', 'balance', 'transfer'],
            'healthcare': ['patient', 'doctor', 'appointment', 'medical', 'record'],
            'education': ['course', 'student', 'teacher', 'lesson', 'exam'],
            'gaming': ['player', 'game', 'score', 'level', 'achievement'],
            'iot': ['sensor', 'device', 'data', 'monitor', 'control'],
            'analytics': ['data', 'report', 'dashboard', 'metric', 'analytics']
        }
    
    def understand_project_context(self, project_structure: ProjectStructure) -> UnderstandingProjectContext:
        """Proje context'ini anla"""
        # Detect technology stack
        technology_stack = self._detect_technology_stack(project_structure)
        
        # Determine architecture style
        architecture_style = self._determine_architecture_style(project_structure)
        
        # Identify business domain
        business_domain = self._identify_business_domain(project_structure)
        
        # Analyze coding conventions
        coding_conventions = self._analyze_coding_conventions(project_structure)
        
        # Extract common patterns
        common_patterns = self._extract_common_patterns(project_structure)
        
        # Assess project maturity
        project_maturity = self._assess_project_maturity(project_structure)
        
        # Estimate team size
        team_size_estimate = self._estimate_team_size(project_structure)
        
        return UnderstandingProjectContext(
            project_structure=project_structure,
            technology_stack=technology_stack,
            architecture_style=architecture_style,
            business_domain=business_domain,
            coding_conventions=coding_conventions,
            common_patterns=common_patterns,
            project_maturity=project_maturity,
            team_size_estimate=team_size_estimate
        )
    
    def _detect_technology_stack(self, project_structure: ProjectStructure) -> List[str]:
        """Technology stack tespit et"""
        detected_technologies = []
        
        # Analyze files for technology indicators
        all_file_content = ""
        all_file_names = ""
        
        for file in project_structure.files:
            # Collect file names and extensions
            all_file_names += file.file_path.lower() + " "
            
            if file.file_size < 100000:  # Skip very large files
                try:
                    # Build proper file path
                    full_path = os.path.join(project_structure.project_path, file.file_path)
                    # Handle case where file_path might already be absolute
                    if os.path.exists(file.file_path):
                        full_path = file.file_path
                        
                    with open(full_path, encoding='utf-8', errors='ignore') as f:
                        content = f.read().lower()
                        all_file_content += content + " "
                except Exception:
                    continue
        
        # 1. Check dependency files (STRONGEST signal - almost certain)
        dep_file_tech = {
            'requirements.txt': {
                'django': ['django'],
                'flask': ['flask'],
                'fastapi': ['fastapi'],
                'sqlalchemy': ['sqlalchemy'],
                'pytest': ['pytest'],
                'requests': ['requests'],
                'numpy': ['numpy'],
                'pandas': ['pandas'],
            },
            'package.json': {
                'react': ['react'],
                'vue': ['vue'],
                'angular': ['angular'],
                'express': ['express'],
                'jest': ['jest'],
                'typescript': ['typescript'],
                'webpack': ['webpack'],
            },
            'pom.xml': {
                'spring': ['spring-boot', 'spring-framework'],
                'maven': ['maven'],
            },
            'Cargo.toml': {
                'rust': ['rust'],
            },
            'go.mod': {
                'golang': ['go'],
            },
            'Gemfile': {
                'rails': ['rails'],
                'ruby': ['ruby'],
            },
            'composer.json': {
                'laravel': ['laravel'],
                'php': ['php'],
            },
        }
        
        # Check each dependency file
        for filename, tech_map in dep_file_tech.items():
            if filename in all_file_names:
                # Try to read and parse the dependency file
                try:
                    dep_file_path = None
                    for f in project_structure.files:
                        if f.file_path.endswith(filename):
                            dep_file_path = os.path.join(project_structure.project_path, f.file_path)
                            if os.path.exists(f.file_path):
                                dep_file_path = f.file_path
                            break
                    
                    if dep_file_path and os.path.exists(dep_file_path):
                        with open(dep_file_path, encoding='utf-8', errors='ignore') as f:
                            dep_content = f.read().lower()
                            for tech, indicators in tech_map.items():
                                if any(ind in dep_content for ind in indicators):
                                    if tech not in detected_technologies:
                                        detected_technologies.append(tech)
                except Exception:
                    pass
        
        # 2. Check file extensions (strong signal)
        extension_tech = {
            '.tsx': ['react', 'typescript'],
            '.jsx': ['react'],
            '.vue': ['vue'],
            '.py': ['python'],
            '.js': ['javascript'],
            '.ts': ['typescript'],
            '.java': ['java'],
            '.go': ['golang'],
            '.rs': ['rust'],
            '.rb': ['ruby'],
            '.php': ['php'],
        }
        
        for ext, techs in extension_tech.items():
            if ext in all_file_names:
                for tech in techs:
                    if tech not in detected_technologies:
                        detected_technologies.append(tech)
        
        # 3. Check file names (strong signal)
        file_tech_map = {
            'django': ['django', 'wsgi.py', 'asgi.py', 'settings.py', 'urls.py', 'models.py', 'views.py'],
            'flask': ['flask', 'app.py', 'blueprint'],
            'fastapi': ['fastapi', 'main.py'],
            'express': ['express', 'app.js', 'server.js', 'routes.js'],
            'react': ['react', 'jsx', '.tsx', 'components', 'app.jsx', 'app.tsx'],
            'vue': ['vue', '.vue', 'app.vue'],
            'angular': ['angular', '.component.ts', 'app.module.ts'],
            'spring': ['spring', 'application.java', 'application.properties', 'pom.xml'],
            'pytest': ['test_', 'conftest.py'],
            'jest': ['jest', '.test.js', '.spec.js'],
            'docker': ['dockerfile', 'docker-compose.yml', 'docker-compose.yaml'],
            'kubernetes': ['k8s', 'kubernetes', '.yaml', 'deployment.yaml', 'service.yaml'],
        }
        
        for tech, indicators in file_tech_map.items():
            matches = sum(1 for ind in indicators if ind in all_file_names)
            if matches >= 1:
                if tech not in detected_technologies:
                    detected_technologies.append(tech)
        
        # 4. Check content indicators (supplementary)
        for _category, technologies in self.technology_indicators.items():
            for tech, indicators in technologies.items():
                if tech in detected_technologies:
                    continue
                    
                matches = sum(1 for indicator in indicators if indicator in all_file_content)
                if matches >= 2:  # Content needs stronger evidence
                    detected_technologies.append(tech)
        
        # 5. Check architecture patterns that indicate technologies
        for pattern in project_structure.architecture_patterns:
            if pattern in ['django', 'flask', 'react', 'vue', 'angular', 'express', 'fastapi', 'spring']:
                if pattern not in detected_technologies:
                    detected_technologies.append(pattern)
        
        return list(set(detected_technologies))  # Remove duplicates
    
    def _determine_architecture_style(self, project_structure: ProjectStructure) -> str:
        """Mimari stilini belirle"""
        style_scores = defaultdict(int)
        
        # Analyze directory structure
        directories = [d.lower() for d in project_structure.directory_structure['directories']]
        files = [f.file_path.lower() for f in project_structure.files]
        
        # Check each architecture style
        for style, indicators in self.architecture_styles.items():
            for indicator in indicators:
                if any(indicator in d for d in directories):
                    style_scores[style] += 2
                if any(indicator in f for f in files):
                    style_scores[style] += 1
        
        # Check for microservices patterns
        if len([d for d in directories if 'service' in d]) >= 2:
            style_scores['microservices'] += 3
        
        # Check for monolithic patterns
        main_files = ['main.py', 'app.py', 'index.js', 'server.js', 'application.py']
        if any(main_file in files for main_file in main_files):
            style_scores['monolithic'] += 2
        
        # Return the style with highest score
        if style_scores:
            return max(style_scores, key=lambda style_name: style_scores[style_name])
        
        return 'unknown'
    
    def _identify_business_domain(self, project_structure: ProjectStructure) -> str:
        """Business domain belirle"""
        domain_scores = defaultdict(int)
        
        # Analyze file names and paths
        all_paths = [f.file_path.lower() for f in project_structure.files]
        
        # Check each business domain
        for domain, indicators in self.business_domains.items():
            for indicator in indicators:
                matches = sum(1 for path in all_paths if indicator in path)
                domain_scores[domain] += matches
        
        # Analyze imports and function names
        all_names = []
        for file in project_structure.files:
            all_names.extend([name.lower() for name in file.functions])
            all_names.extend([name.lower() for name in file.classes])
        
        for domain, indicators in self.business_domains.items():
            for indicator in indicators:
                matches = sum(1 for name in all_names if indicator in name)
                domain_scores[domain] += matches
        
        # Return the domain with highest score
        if domain_scores:
            best_domain = max(domain_scores, key=lambda domain_name: domain_scores[domain_name])
            if domain_scores[best_domain] > 0:
                return best_domain
        
        return 'general'
    
    def _analyze_coding_conventions(self, project_structure: ProjectStructure) -> Dict[str, Any]:
        """Coding convention'ları analiz et"""
        conventions = {
            'naming_conventions': {},
            'file_organization': {},
            'documentation_style': {},
            'testing_patterns': {}
        }
        
        # Analyze naming conventions
        python_files = [f for f in project_structure.files if f.language == 'python']
        if python_files:
            snake_case_count = 0
            camel_case_count = 0
            
            for file in python_files:
                for function in file.functions:
                    if '_' in function:
                        snake_case_count += 1
                    elif any(c.isupper() for c in function[1:]):
                        camel_case_count += 1
                
                for class_name in file.classes:
                    if class_name[0].isupper():
                        snake_case_count += 1  # PascalCase is acceptable for classes
            
            total_functions = sum(len(f.functions) for f in python_files)
            if total_functions > 0:
                conventions['naming_conventions']['function_style'] = 'snake_case' if snake_case_count > camel_case_count else 'camelCase'
        
        # Analyze file organization
        directories = project_structure.directory_structure['directories']
        if directories:
            # Check for common organization patterns
            has_tests = any('test' in d.lower() for d in directories)
            has_docs = any('doc' in d.lower() for d in directories)
            has_src = any('src' in d.lower() for d in directories)
            has_config = any('config' in d.lower() for d in directories)
            
            conventions['file_organization'] = {
                'has_tests': has_tests,
                'has_docs': has_docs,
                'has_src': has_src,
                'has_config': has_config
            }
        
        # Analyze testing patterns
        test_files = [f for f in project_structure.files if 'test' in f.file_path.lower()]
        if test_files:
            test_languages = Counter(f.language for f in test_files)
            conventions['testing_patterns'] = {
                'test_files_count': len(test_files),
                'test_languages': dict(test_languages),
                'test_coverage_estimate': min(len(test_files) / max(len(project_structure.files), 1) * 100, 100)
            }
        
        return conventions
    
    def _extract_common_patterns(self, project_structure: ProjectStructure) -> List[str]:
        """Common pattern'leri çıkar"""
        patterns = []
        
        # Analyze import patterns
        import_patterns = Counter()
        for file in project_structure.files:
            for import_name in file.imports:
                import_patterns[import_name] += 1
        
        # Get most common imports
        common_imports = [imp for imp, count in import_patterns.most_common(10) if count >= 2]
        if common_imports:
            patterns.append(f"Common imports: {', '.join(common_imports[:5])}")
        
        # Analyze function patterns
        function_patterns = Counter()
        for file in project_structure.files:
            for function in file.functions:
                if any(keyword in function.lower() for keyword in ['get', 'set', 'create', 'update', 'delete']):
                    function_patterns['crud_operations'] += 1
                elif any(keyword in function.lower() for keyword in ['init', 'setup', 'configure']):
                    function_patterns['initialization'] += 1
                elif any(keyword in function.lower() for keyword in ['validate', 'check', 'verify']):
                    function_patterns['validation'] += 1
        
        common_function_patterns = [pattern for pattern, count in function_patterns.most_common(5) if count >= 2]
        if common_function_patterns:
            patterns.extend(common_function_patterns)
        
        # Analyze architecture patterns from directory structure
        if 'mvc' in project_structure.architecture_patterns:
            patterns.append('MVC Architecture Pattern')
        if 'microservice' in project_structure.architecture_patterns:
            patterns.append('Microservices Architecture')
        if 'component' in project_structure.architecture_patterns:
            patterns.append('Component-based Architecture')
        
        return patterns
    
    def _assess_project_maturity(self, project_structure: ProjectStructure) -> str:
        """Proje olgunluğunu değerlendir"""
        maturity_score = 0
        
        # Check for configuration files
        config_files = ['package.json', 'requirements.txt', 'setup.py', 'pom.xml', 'build.gradle']
        has_config = any(any(config in f.file_path for config in config_files) for f in project_structure.files)
        if has_config:
            maturity_score += 2
        
        # Check for testing
        test_files = [f for f in project_structure.files if 'test' in f.file_path.lower()]
        if test_files:
            maturity_score += 2
            if len(test_files) >= 3:
                maturity_score += 1
        
        # Check for documentation
        doc_files = [f for f in project_structure.files if any(ext in f.file_path for ext in ['.md', '.txt', '.rst'])]
        if doc_files:
            maturity_score += 1
        
        # Check for CI/CD files
        cicd_files = ['.github', '.gitlab-ci.yml', 'Dockerfile', 'docker-compose.yml']
        has_cicd = any(any(cicd in f.file_path for cicd in cicd_files) for f in project_structure.files)
        if has_cicd:
            maturity_score += 2
        
        # Check project size and complexity
        if project_structure.total_files > 20:
            maturity_score += 1
        if project_structure.complexity_metrics.get('total_lines_of_code', 0) > 1000:
            maturity_score += 1
        
        # Determine maturity level
        if maturity_score >= 7:
            return 'mature'
        elif maturity_score >= 4:
            return 'developing'
        elif maturity_score >= 2:
            return 'initial'
        else:
            return 'prototype'
    
    def _estimate_team_size(self, project_structure: ProjectStructure) -> int:
        """Takım büyüklüğünü tahmin et"""
        team_size = 1
        
        # Base on project size
        if project_structure.total_files > 50:
            team_size += 2
        elif project_structure.total_files > 20:
            team_size += 1
        
        # Base on complexity
        if project_structure.complexity_metrics.get('total_complexity', 0) > 50:
            team_size += 2
        elif project_structure.complexity_metrics.get('total_complexity', 0) > 20:
            team_size += 1
        
        # Base on technology diversity
        if len(project_structure.main_languages) > 2:
            team_size += 1
        
        # Base on architecture complexity
        if 'microservices' in project_structure.architecture_patterns:
            team_size += 2
        elif len(project_structure.architecture_patterns) > 1:
            team_size += 1
        
        # Base on testing and documentation
        test_files = [f for f in project_structure.files if 'test' in f.file_path.lower()]
        if len(test_files) > 5:
            team_size += 1
        
        return min(team_size, 10)  # Cap at 10 for reasonable estimate

# Global instance
context_understanding_engine = ContextUnderstandingEngine()

def understand_project_context(project_path: str) -> UnderstandingProjectContext:
    """Proje context'ini anla"""
    project_structure = analyze_project_structure(project_path)
    return context_understanding_engine.understand_project_context(project_structure)
