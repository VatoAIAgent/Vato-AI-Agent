"""
Advanced AI Reasoning Engine for Vato AI Agent
Multi-step reasoning, planning, and execution
"""
import re
import json
import time
import os
import logging
from typing import List, Dict, Optional, Any

from core.file_write_audit import log_write_file_result
from dataclasses import dataclass, asdict, field
from enum import Enum

logger = logging.getLogger(__name__)

class ThoughtProcess(Enum):
    ANALYZE = "analyze"
    PLAN = "plan"
    EXECUTE = "execute"
    REFLECT = "reflect"
    IMPROVE = "improve"

@dataclass
class ReasoningStep:
    step_id: int
    process_type: ThoughtProcess
    description: str
    input_data: Dict[str, Any]
    output_data: Dict[str, Any]
    confidence: float
    timestamp: float
    tools_used: List[str] = field(default_factory=list)

@dataclass
class ExecutionPlan:
    goal: str
    steps: List[ReasoningStep]
    estimated_time: float
    required_tools: List[str]
    success_criteria: List[str]
    fallback_plans: List[str] = field(default_factory=list)

class AdvancedReasoningEngine:
    def __init__(self, file_manager, ai_engine):
        self.file_manager = file_manager
        self.ai_engine = ai_engine
        self.reasoning_history: List[ReasoningStep] = []
        self.current_plan: Optional[ExecutionPlan] = None
        self.max_reasoning_depth = 10
        self.confidence_threshold = 0.7
        
        # Tool registry
        self.available_tools = {
            'file_operations': ['create_file', 'edit_file', 'delete_file', 'read_file'],
            'code_analysis': ['syntax_check', 'semantic_analysis', 'dependency_analysis'],
            'search': ['find_in_files', 'search_patterns', 'replace_in_files'],
            'execution': ['run_code', 'test_code', 'compile_code'],
            'ai_generation': ['generate_code', 'improve_code', 'optimize_code']
        }
    
    def process_request(self, user_request: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Kullanıcı isteğini akıllı şekilde işler"""
        logger.info("🧠 Processing request: %s", user_request)
        
        # 1. Request Analysis
        analysis_result = self._analyze_request(user_request, context)
        
        # 2. Planning Phase
        execution_plan = self._create_execution_plan(analysis_result)
        
        # 3. Execution Phase
        execution_result = self._execute_plan(execution_plan)
        
        # 4. Reflection Phase
        reflection_result = self._reflect_on_execution(execution_result)
        
        # 5. Improvement Phase
        final_result = self._improve_result(reflection_result)
        
        return {
            'analysis': analysis_result,
            'plan': execution_plan,
            'execution': execution_result,
            'reflection': reflection_result,
            'final_result': final_result,
            'reasoning_steps': self.reasoning_history[-10:]  # Son 10 adım
        }
    
    def _analyze_request(self, user_request: str, context: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """İsteği derinlemesine analiz eder"""
        reasoning_step = ReasoningStep(
            step_id=len(self.reasoning_history),
            process_type=ThoughtProcess.ANALYZE,
            description="Analyzing user request",
            input_data={'request': user_request, 'context': context},
            output_data={},
            confidence=0.0,
            timestamp=time.time()
        )
        
        # Request type detection
        request_type = self._classify_request_type(user_request)
        
        # Intent extraction
        intent = self._extract_intent(user_request)
        
        # Entity extraction
        entities = self._extract_entities(user_request)
        
        # Complexity assessment
        complexity = self._assess_complexity(user_request, entities)
        
        # Required tools
        tools_needed = self._identify_required_tools(intent, entities)
        
        analysis_result = {
            'user_request': user_request,
            'context': context or {},
            'request_type': request_type,
            'intent': intent,
            'entities': entities,
            'complexity': complexity,
            'tools_needed': tools_needed,
            'confidence': self._calculate_analysis_confidence(request_type, intent, entities)
        }
        
        reasoning_step.output_data = analysis_result
        reasoning_step.confidence = analysis_result['confidence']
        self.reasoning_history.append(reasoning_step)
        
        return analysis_result
    
    def _classify_request_type(self, request: str) -> str:
        """İsteğin tipini sınıflandırır"""
        request_lower = request.lower()
        
        # Code generation patterns
        if any(keyword in request_lower for keyword in [
            'yaz', 'oluştur', 'geliştir', 'implement et', 'kod yaz', 'function yaz'
        ]):
            return 'code_generation'
        
        # File operation patterns
        if any(keyword in request_lower for keyword in [
            'dosya', 'kaydet', 'oluştur', 'sil', 'düzenle', 'değiştir'
        ]):
            return 'file_operation'
        
        # Analysis patterns
        if any(keyword in request_lower for keyword in [
            'analiz et', 'incele', 'kontrol et', 'hata bul', 'test et'
        ]):
            return 'analysis'
        
        # Creative patterns
        if any(keyword in request_lower for keyword in [
            'şiir', 'hikaye', 'metin', 'yaratıcı', 'tasarla'
        ]):
            return 'creative'
        
        # Question patterns
        if any(keyword in request_lower for keyword in [
            'nedir', 'nasıl', 'neden', 'kim', 'nerede', 'ne zaman'
        ]):
            return 'question'
        
        # Learning patterns
        if any(keyword in request_lower for keyword in [
            'öğret', 'anlat', 'açıkla', 'göster', 'nasıl yapılır'
        ]):
            return 'learning'
        
        return 'general'
    
    def _extract_intent(self, request: str) -> Dict[str, Any]:
        """Kullanıcının niyetini çıkarır"""
        intent_patterns = {
            'create': ['yaz', 'oluştur', 'üret', 'meydana getir'],
            'modify': ['değiştir', 'düzenle', 'güncelle', 'iyileştir'],
            'analyze': ['analiz et', 'incele', 'kontrol et', 'araştır'],
            'execute': ['çalıştır', 'yürüt', 'başlat', 'tetikle'],
            'explain': ['açıkla', 'anlat', 'göster', 'neden'],
            'compare': ['karşılaştır', 'farkları göster', 'benzet'],
            'optimize': ['iyileştir', 'hızlandır', 'optimize et', 'daha iyi'],
            'debug': ['hata bul', 'düzelt', 'debug et', 'sorun çöz'],
            'organize': ['düzenle', 'sırala', 'yapılandır', 'organize et']
        }
        
        detected_intents = {}
        request_lower = request.lower()
        
        for intent, keywords in intent_patterns.items():
            confidence = 0.0
            for keyword in keywords:
                if keyword in request_lower:
                    confidence += 1.0 / len(keywords)
            detected_intents[intent] = min(confidence, 1.0)
        
        return detected_intents
    
    def _extract_entities(self, request: str) -> Dict[str, Any]:
        """İşteki varlıkları çıkarır"""
        entities = {}
        
        # File paths
        file_pattern = r'([a-zA-Z]:\\[^\\:*?"<>|]*\.[a-zA-Z0-9]+|[^\s:*?"<>|]+\.[a-zA-Z0-9]+)'
        files = re.findall(file_pattern, request)
        if files:
            entities['files'] = files
        
        # Programming languages
        lang_pattern = r'\b(python|javascript|java|cpp|c\+\+|html|css|typescript|go|rust|php)\b'
        languages = re.findall(lang_pattern, request, re.IGNORECASE)
        if languages:
            entities['languages'] = [lang.lower() for lang in languages]
        
        # Numbers and quantities
        number_pattern = r'\b(\d+)\s*([a-zA-ZğüşıöçİĞÜŞÖÇ]+)?\b'
        numbers = re.findall(number_pattern, request, re.IGNORECASE)
        if numbers:
            entities['numbers'] = numbers
        
        # Technical terms
        tech_terms = ['function', 'class', 'variable', 'loop', 'array', 'database', 'api', 'framework']
        found_terms = [term for term in tech_terms if term in request.lower()]
        if found_terms:
            entities['technical_terms'] = found_terms
        
        return entities
    
    def _assess_complexity(self, request: str, entities: Dict[str, Any]) -> str:
        """İsteğin karmaşıklığını değerlendirir"""
        complexity_score = 0
        
        # Length factor
        complexity_score += len(request) / 1000
        
        # Entity count factor
        entity_count = sum(len(v) if isinstance(v, list) else 1 for v in entities.values())
        complexity_score += entity_count * 0.5
        
        # Technical complexity
        if 'technical_terms' in entities:
            complexity_score += len(entities['technical_terms']) * 0.3
        
        # Multi-step indicators
        multi_step_keywords = ['sonra', 'önce', 'ardından', 'ek olarak', 'bununla birlikte']
        for keyword in multi_step_keywords:
            if keyword in request.lower():
                complexity_score += 0.5
        
        # Complexity classification
        if complexity_score < 1.0:
            return 'low'
        elif complexity_score < 2.5:
            return 'medium'
        elif complexity_score < 4.0:
            return 'high'
        else:
            return 'very_high'
    
    def _identify_required_tools(self, intent: Dict[str, Any], entities: Dict[str, Any]) -> List[str]:
        """Gerekli araçları belirler"""
        tools_needed = []
        
        # High confidence intents
        for intent_type, confidence in intent.items():
            if confidence > 0.7:
                if intent_type == 'create':
                    if 'files' in entities:
                        tools_needed.extend(['file_operations'])
                    if 'languages' in entities:
                        tools_needed.extend(['code_generation', 'ai_generation'])
                
                elif intent_type == 'modify':
                    tools_needed.extend(['file_operations'])
                    if 'languages' in entities:
                        tools_needed.extend(['code_analysis'])
                
                elif intent_type == 'analyze':
                    tools_needed.extend(['search', 'code_analysis'])
                
                elif intent_type == 'execute':
                    tools_needed.extend(['execution'])
                
                elif intent_type == 'debug':
                    tools_needed.extend(['code_analysis', 'search'])
        
        return list(set(tools_needed))
    
    def _create_execution_plan(self, analysis_result: Dict[str, Any]) -> ExecutionPlan:
        """Yürütme planı oluşturur"""
        request_type = analysis_result['request_type']
        complexity = analysis_result['complexity']
        tools_needed = analysis_result['tools_needed']
        
        # Step planning based on request type
        steps = []
        
        if request_type == 'code_generation':
            steps = self._plan_code_generation(analysis_result)
        elif request_type == 'file_operation':
            steps = self._plan_file_operation(analysis_result)
        elif request_type == 'analysis':
            steps = self._plan_analysis(analysis_result)
        elif request_type == 'creative':
            steps = self._plan_creative_task(analysis_result)
        else:
            steps = self._plan_general_task(analysis_result)
        
        # Time estimation
        estimated_time = self._estimate_execution_time(steps, complexity)
        
        # Success criteria
        success_criteria = self._define_success_criteria(request_type, analysis_result)
        
        plan = ExecutionPlan(
            goal=f"Execute {request_type} request",
            steps=steps,
            estimated_time=estimated_time,
            required_tools=tools_needed,
            success_criteria=success_criteria
        )
        
        self.current_plan = plan
        return plan

    def _build_step_input(self, analysis: Dict[str, Any], **overrides) -> Dict[str, Any]:
        """Plan adımları için ortak bağlamı korur"""
        step_input = dict(analysis)
        step_input.update(overrides)
        return step_input
    
    def _plan_code_generation(self, analysis: Dict[str, Any]) -> List[ReasoningStep]:
        """Kod üretimi için plan oluşturur"""
        steps = []
        step_id = len(self.reasoning_history)
        
        # Step 1: Analyze requirements
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.PLAN,
            description="Analyze code requirements",
            input_data=self._build_step_input(analysis),
            output_data={'requirements_analyzed': True},
            confidence=0.8,
            timestamp=time.time()
        ))
        step_id += 1
        
        # Step 2: Generate code structure
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.EXECUTE,
            description="Generate code structure",
            input_data=self._build_step_input(analysis, phase='structure'),
            output_data={'structure_generated': True},
            confidence=0.7,
            timestamp=time.time(),
            tools_used=['ai_generation']
        ))
        step_id += 1
        
        # Step 3: Generate implementation
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.EXECUTE,
            description="Generate implementation",
            input_data=self._build_step_input(analysis, phase='implementation'),
            output_data={'code_generated': True},
            confidence=0.8,
            timestamp=time.time(),
            tools_used=['ai_generation']
        ))
        step_id += 1
        
        # Step 4: Validate code
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.REFLECT,
            description="Validate generated code",
            input_data=self._build_step_input(analysis, validation_needed=True),
            output_data={'validation_performed': True},
            confidence=0.9,
            timestamp=time.time(),
            tools_used=['code_analysis']
        ))
        
        return steps
    
    def _plan_file_operation(self, analysis: Dict[str, Any]) -> List[ReasoningStep]:
        """Dosya işlemi için plan oluşturur"""
        steps = []
        step_id = len(self.reasoning_history)
        
        # Step 1: Validate operation
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.ANALYZE,
            description="Validate file operation",
            input_data=self._build_step_input(analysis),
            output_data={'operation_validated': True},
            confidence=0.9,
            timestamp=time.time()
        ))
        step_id += 1
        
        # Step 2: Execute file operation
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.EXECUTE,
            description="Execute file operation",
            input_data=self._build_step_input(analysis, operation='file_op'),
            output_data={'operation_executed': True},
            confidence=0.8,
            timestamp=time.time(),
            tools_used=['file_operations']
        ))
        
        return steps
    
    def _plan_analysis(self, analysis: Dict[str, Any]) -> List[ReasoningStep]:
        """Analiz için plan oluşturur"""
        steps = []
        step_id = len(self.reasoning_history)
        
        # Step 1: Gather data
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.EXECUTE,
            description="Gather analysis data",
            input_data=self._build_step_input(analysis, phase='data_collection', query=analysis.get('user_request', '')),
            output_data={'data_collected': True},
            confidence=0.8,
            timestamp=time.time(),
            tools_used=['search']
        ))
        step_id += 1
        
        # Step 2: Perform analysis
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.EXECUTE,
            description="Perform analysis",
            input_data=self._build_step_input(analysis, phase='analysis'),
            output_data={'analysis_performed': True},
            confidence=0.7,
            timestamp=time.time(),
            tools_used=['code_analysis']
        ))
        
        return steps
    
    def _plan_creative_task(self, analysis: Dict[str, Any]) -> List[ReasoningStep]:
        """Yaratıcı görev için plan oluşturur"""
        steps = []
        step_id = len(self.reasoning_history)
        
        # Step 1: Understand creative requirements
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.ANALYZE,
            description="Understand creative requirements",
            input_data=self._build_step_input(analysis),
            output_data={'requirements_understood': True},
            confidence=0.8,
            timestamp=time.time()
        ))
        step_id += 1
        
        # Step 2: Generate creative content
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.EXECUTE,
            description="Generate creative content",
            input_data=self._build_step_input(analysis, phase='creation'),
            output_data={'content_generated': True},
            confidence=0.9,
            timestamp=time.time(),
            tools_used=['ai_generation']
        ))
        
        return steps
    
    def _plan_general_task(self, analysis: Dict[str, Any]) -> List[ReasoningStep]:
        """Genel görev için plan oluşturur"""
        steps = []
        step_id = len(self.reasoning_history)
        
        # Step 1: Process request
        steps.append(ReasoningStep(
            step_id=step_id,
            process_type=ThoughtProcess.EXECUTE,
            description="Process general request",
            input_data=self._build_step_input(analysis),
            output_data={'request_processed': True},
            confidence=0.7,
            timestamp=time.time()
        ))
        
        return steps
    
    def _execute_plan(self, plan: ExecutionPlan) -> Dict[str, Any]:
        """Yürütme planını uygular"""
        execution_results = []
        fallback_actions = []
        
        for step in plan.steps:
            try:
                logger.info(" Executing step %s: %s", step.step_id, step.description)
                
                # Step'i uygula
                result = self._execute_reasoning_step(step)
                execution_results.append(result)
                
                # Confidence check
                if result['confidence'] < self.confidence_threshold:
                    logger.warning(" Low confidence in step %s: %.2f", step.step_id, result['confidence'])

                if not result.get('success', False):
                    fallback_actions.append(self._create_fallback_action(step, result))
                
            except Exception as e:
                error_result = {
                    'step_id': step.step_id,
                    'success': False,
                    'error': str(e),
                    'confidence': 0.0
                }
                execution_results.append(error_result)
                fallback_actions.append(self._create_fallback_action(step, error_result))
        
        return {
            'plan_executed': True,
            'step_results': execution_results,
            'overall_success': all(r.get('success', False) for r in execution_results),
            'fallback_actions': fallback_actions
        }
    
    def _execute_reasoning_step(self, step: ReasoningStep) -> Dict[str, Any]:
        """Reasoning adımını uygular"""
        step_started_at = time.time()

        # Tool'ları çağır
        tool_results = {}
        if step.tools_used:
            for tool in step.tools_used:
                tool_results[tool] = self._call_tool(tool, step.input_data)

        # Eksik 'success' anahtarı başarısızlık olarak sayılır; aksi halde
        # formatı bozuk bir tool sonucu sessizce "başarılı" gibi davranır.
        success = all(result.get('success', False) for result in tool_results.values()) if tool_results else True
        errors = [result.get('error') for result in tool_results.values() if result.get('error')]
        
        return {
            'step_id': step.step_id,
            'success': success,
            'tool_results': tool_results,
            'confidence': step.confidence if success else min(step.confidence, 0.4),
            'execution_time': time.time() - step_started_at,
            'errors': errors
        }
    
    def _call_tool(self, tool_name: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Araç çağırır"""
        try:
            if tool_name == 'code_analysis':
                code = parameters.get('code') or parameters.get('content') or parameters.get('user_request', '')
                file_path = parameters.get('file_path', 'temp.py')
                if hasattr(self.ai_engine, 'analyze_code'):
                    result = self.ai_engine.analyze_code(code, file_path)
                    return {
                        'tool': tool_name,
                        'success': 'error' not in result,
                        'data': result,
                        'error': result.get('error')
                    }

            elif tool_name == 'ai_generation':
                request = parameters.get('user_request') or parameters.get('prompt') or json.dumps(parameters, ensure_ascii=False)
                if hasattr(self.ai_engine, 'process_autonomous'):
                    result = self.ai_engine.process_autonomous(request)
                    return {
                        'tool': tool_name,
                        'success': 'error' not in result,
                        'data': result,
                        'error': result.get('error')
                    }

            elif tool_name == 'file_operations':
                result = self._handle_file_operation(parameters)
                return {
                    'tool': tool_name,
                    'success': result.get('success', False),
                    'data': result,
                    'error': result.get('error')
                }

            elif tool_name == 'search':
                result = self._handle_search(parameters)
                return {
                    'tool': tool_name,
                    'success': result.get('success', False),
                    'data': result,
                    'error': result.get('error')
                }

            elif tool_name == 'execution':
                result = self._handle_execution(parameters)
                return {
                    'tool': tool_name,
                    'success': result.get('success', False),
                    'data': result,
                    'error': result.get('error')
                }

            return {
                'tool': tool_name,
                'success': True,
                'data': {'message': 'No specialized handler available', 'parameters': parameters}
            }
        except Exception as e:
            logger.error("Tool call failed for %s: %s", tool_name, e)
            return {'tool': tool_name, 'success': False, 'error': str(e), 'data': {}}

    def _handle_file_operation(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Dosya işlemlerini güvenli şekilde yürütür"""
        if not self.file_manager:
            return {'success': False, 'error': 'File manager not available'}

        file_path = parameters.get('file_path')
        if not file_path:
            files = parameters.get('entities', {}).get('files', [])
            file_path = files[0] if files else None

        if not file_path:
            return {'success': False, 'error': 'No file path provided'}

        operation = parameters.get('operation') or ('read' if os.path.splitext(file_path)[1] else 'list')
        operation = operation.lower()

        if operation in ['read', 'file_op', 'inspect']:
            content = self.file_manager.read_file(file_path)
            if content is None:
                return {'success': False, 'error': f'Unable to read file: {file_path}'}
            return {'success': True, 'file_path': file_path, 'content_preview': content[:1000], 'content_length': len(content)}

        if operation == 'write':
            content = parameters.get('content', '')
            write_metadata: Dict[str, Any] = {}
            success = self.file_manager.write_file(file_path, content, metadata_out=write_metadata)
            log_write_file_result(
                file_path=file_path,
                write_metadata=write_metadata,
                success=success,
                actor='ai',
                action='advanced_reasoning_write',
                operation_kind='advanced_reasoning_write',
                executor='advanced_reasoning',
                extra_details={'operation': 'write'},
            )
            return {'success': bool(success), 'file_path': file_path, 'written': bool(success), 'error': None if success else f'Unable to write file: {file_path}'}

        if operation == 'delete':
            success = self.file_manager.delete_file(file_path)
            return {'success': bool(success), 'file_path': file_path, 'deleted': bool(success), 'error': None if success else f'Unable to delete file: {file_path}'}

        return {'success': False, 'error': f'Unsupported file operation: {operation}'}

    def _handle_search(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Basit arama işlemleri"""
        if not self.file_manager:
            return {'success': False, 'error': 'File manager not available'}

        query = parameters.get('query') or parameters.get('user_request', '')
        files = self.file_manager.list_files(recursive=True)
        matching_files = [path for path in files if query.lower() in path.lower()][:20] if query else files[:20]
        return {
            'success': True,
            'query': query,
            'matches': matching_files,
            'match_count': len(matching_files)
        }

    def _handle_execution(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Kod yürütme yerine düşük riskli değerlendirme yapar"""
        code = parameters.get('code') or parameters.get('content') or parameters.get('user_request', '')
        language = parameters.get('language', 'python')

        if hasattr(self.ai_engine, 'auto_fix_errors'):
            result = self.ai_engine.auto_fix_errors(code, language)
            return {
                'success': 'error' not in result,
                'language': language,
                'result': result,
                'error': result.get('error')
            }

        return {'success': False, 'error': 'Execution handler not available'}

    def _create_fallback_action(self, step: ReasoningStep, result: Dict[str, Any]) -> Dict[str, Any]:
        """Başarısız adımlar için fallback aksiyonu oluşturur"""
        return {
            'step_id': step.step_id,
            'description': step.description,
            'recommended_action': 'retry_with_user_context' if step.tools_used else 'replan',
            'reason': result.get('error') or '; '.join(result.get('errors', [])) or 'Unknown failure'
        }

    def _reflect_on_execution(self, execution_result: Dict[str, Any]) -> Dict[str, Any]:
        """Yürütme sonuçlarını değerlendirir"""
        reasoning_step = ReasoningStep(
            step_id=len(self.reasoning_history),
            process_type=ThoughtProcess.REFLECT,
            description="Reflect on execution results",
            input_data=execution_result,
            output_data={},
            confidence=0.0,
            timestamp=time.time()
        )
        
        # Success analysis
        success_rate = sum(1 for r in execution_result.get('step_results', []) if r.get('success', False))
        total_steps = len(execution_result.get('step_results', []))
        success_percentage = success_rate / total_steps if total_steps > 0 else 0
        failed_steps = [r for r in execution_result.get('step_results', []) if not r.get('success', False)]
        
        reflection_result = {
            'success_rate': success_percentage,
            'issues_identified': [
                {
                    'step_id': step.get('step_id'),
                    'errors': step.get('errors', []),
                    'error': step.get('error')
                }
                for step in failed_steps
            ],
            'improvements_needed': [
                'Strengthen tool parameter preparation' if failed_steps else 'Continue with current strategy',
                'Increase context quality before execution' if success_percentage < 1.0 else 'Maintain validation pipeline'
            ],
            'lessons_learned': execution_result.get('fallback_actions', [])
        }
        
        reasoning_step.output_data = reflection_result
        reasoning_step.confidence = success_percentage
        self.reasoning_history.append(reasoning_step)
        
        return reflection_result
    
    def _improve_result(self, reflection_result: Dict[str, Any]) -> Dict[str, Any]:
        """Sonucu iyileştirir"""
        reasoning_step = ReasoningStep(
            step_id=len(self.reasoning_history),
            process_type=ThoughtProcess.IMPROVE,
            description="Improve result based on reflection",
            input_data=reflection_result,
            output_data={},
            confidence=0.0,
            timestamp=time.time()
        )
        
        # Improvement logic
        improvements = []
        next_steps = []
        if reflection_result['success_rate'] < 0.8:
            improvements.append("Increase validation checks")
            next_steps.append("Re-run failed steps with richer context")
        if reflection_result['issues_identified']:
            improvements.append("Address failed tool calls before continuing")
            next_steps.append("Inspect fallback actions and request user clarification when needed")
        
        improvement_result = {
            'improvements_applied': improvements,
            'final_confidence': reflection_result['success_rate'],
            'next_steps': next_steps
        }
        
        reasoning_step.output_data = improvement_result
        reasoning_step.confidence = reflection_result['success_rate']
        self.reasoning_history.append(reasoning_step)
        
        return improvement_result
    
    def _calculate_analysis_confidence(self, request_type: str, intent: Dict[str, Any], entities: Dict[str, Any]) -> float:
        """Analiz güven skorunu hesaplar"""
        confidence = 0.5  # Base confidence
        
        # Request type confidence
        if request_type != 'general':
            confidence += 0.2
        
        # Intent confidence
        max_intent_confidence = max(intent.values()) if intent else 0
        confidence += max_intent_confidence * 0.2
        
        # Entity confidence
        entity_confidence = min(len(entities) * 0.1, 0.3)
        confidence += entity_confidence
        
        return min(confidence, 1.0)
    
    def _estimate_execution_time(self, steps: List[ReasoningStep], complexity: str) -> float:
        """Yürütme süresini tahmin eder"""
        base_time = len(steps) * 2.0  # 2 seconds per step
        
        complexity_multipliers = {
            'low': 1.0,
            'medium': 1.5,
            'high': 2.0,
            'very_high': 3.0
        }
        
        return base_time * complexity_multipliers.get(complexity, 1.0)
    
    def _define_success_criteria(self, request_type: str, analysis: Dict[str, Any]) -> List[str]:
        """Başarı kriterlerini belirler"""
        criteria = []
        
        if request_type == 'code_generation':
            criteria.extend([
                "Code compiles without syntax errors",
                "Code follows best practices",
                "Code meets requirements"
            ])
        elif request_type == 'file_operation':
            criteria.extend([
                "File operation completed successfully",
                "File content is correct",
                "No side effects occurred"
            ])
        elif request_type == 'analysis':
            criteria.extend([
                "Analysis covers all requirements",
                "Results are accurate",
                "Insights are valuable"
            ])
        else:
            criteria.extend([
                "Request fully addressed",
                "Response is helpful",
                "No errors occurred"
            ])
        
        return criteria
    
    def get_reasoning_summary(self) -> Dict[str, Any]:
        """Reasoning özetini döndürür"""
        if not self.reasoning_history:
            return {'status': 'No reasoning history'}
        
        recent_steps = self.reasoning_history[-20:]  # Son 20 adım
        
        return {
            'total_steps': len(self.reasoning_history),
            'recent_steps': [asdict(step) for step in recent_steps],
            'success_rate': sum(1 for step in recent_steps if step.confidence > 0.7) / len(recent_steps),
            'most_used_processes': self._get_most_used_processes(recent_steps),
            'average_confidence': sum(step.confidence for step in recent_steps) / len(recent_steps)
        }
    
    def _get_most_used_processes(self, steps: List[ReasoningStep]) -> Dict[str, int]:
        """En çok kullanılan süreçleri döndürür"""
        process_counts = {}
        for step in steps:
            process_name = step.process_type.value
            process_counts[process_name] = process_counts.get(process_name, 0) + 1
        return process_counts
