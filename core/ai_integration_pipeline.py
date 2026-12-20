"""
AI Editor Integration - 4 module'ü birleştiren production pipeline
Chunk-chunk okuma → Minimal context flow (FIXED ✅)
"""
from typing import Dict, Optional, Any
from core.ast_indexer import get_indexer
from core.cache_manager import get_cache_manager
from core.smart_context_builder import get_context_builder
from core.request_manager import get_request_engine
import logging

logger = logging.getLogger(__name__)

class AIEditorPipeline:
    """
    Complete AI Editor pipeline:
    File Load → Parse → Index → Cache → Request Parse → Context Build → AI
    
    Chunk problem: SOLVED ✅
    Token usage: -90% ✅
    """
    
    def __init__(self):
        self.indexer = get_indexer()
        self.cache_manager = get_cache_manager()
        self.context_builder = get_context_builder()
        self.request_engine = self._create_request_engine()
    
    def _create_request_engine(self):
        """Initialize request engine with all components"""
        return get_request_engine(self.indexer, self.cache_manager, self.context_builder)
    
    def process_ai_request(
        self,
        file_path: str,
        file_content: str,
        user_message: str
    ) -> Dict[str, Any]:
        """
        User AI request'ini end-to-end işle
        
        PIPELINE:
        1. File index'ini yükle/oluştur (cache'den varsa)
        2. User intent'ini parse et
        3. Smart search yap (AST → Regex → Vector)
        4. Minimal context oluştur
        5. AI'ye gönderilmeye hazır data döndür
        
        Returns:
            {
                "status": "success" | "error",
                "intent": RequestIntent,
                "search_result": SearchResult,
                "ai_context": {
                    "prompt": str,
                    "token_estimate": int,
                    "includes": [...]
                },
                "error": str (if status == error)
            }
        """
        try:
            # Process through request engine
            result = self.request_engine.process_request(
                file_path, file_content, user_message
            )
            
            if result.get("error"):
                return {
                    "status": "error",
                    "error": result["error"]
                }
            
            intent = result.get("intent")
            search_result = result.get("search_result")
            context = result.get("context")
            
            # Build AI context
            ai_context = None
            if context:
                ai_context = {
                    "prompt": context.to_prompt(),
                    "token_estimate": context.total_tokens_estimate,
                    "includes": {
                        "imports": len(context.imports) > 0,
                        "target_code": len(context.target_code) > 0,
                        "related_code": len(context.related_code) > 0,
                    },
                    "line_mapping": context.line_mapping
                }

            intent_summary = {
                "target": intent.target,
                "action": intent.action,
                "context_level": intent.context_level,
                "raw_text": intent.raw_text
            } if intent else None
            search_summary = {
                "found": search_result.found,
                "confidence": search_result.confidence,
                "strategy_used": search_result.strategy_used.name if search_result.strategy_used else None
            } if search_result else None
            summary = {
                "target": intent.target if intent else None,
                "action": intent.action if intent else None,
                "context_level": intent.context_level if intent else None,
                "found": search_result.found if search_result else False,
                "strategy_used": search_result.strategy_used.name if search_result and search_result.strategy_used else None,
                "confidence": search_result.confidence if search_result else 0.0,
            }
            
            return {
                "status": "success",
                "intent": intent,
                "search_result": search_result,
                "ai_context": ai_context,
                "reasoning_context": {
                    "file_path": file_path,
                    "user_message": user_message,
                    "intent": intent_summary,
                    "search": search_summary,
                    "context_summary": ai_context["includes"] if ai_context else {}
                },
                "summary": summary
            }
            
        except Exception as e:
            logger.error(f"Pipeline error: {e}", exc_info=True)
            return {
                "status": "error",
                "error": f"Pipeline işleminde hata: {str(e)}"
            }
    
    def prepare_ai_input(
        self, ai_context: Dict[str, Any]
    ) -> Optional[str]:
        """
        AI'ye gönderilecek prompt'u hazırla
        
        Args:
            ai_context: process_ai_request'den dönen ai_context
        
        Returns:
            Hazır prompt string
        """
        if not ai_context:
            return None
        
        # System context ekle
        system_prompt = (
            "```python\n"
            f"{ai_context['prompt']}\n"
            "```\n\n"
            f"[CONTEXT: {ai_context['token_estimate']} tokens approx, "
            f"includes: {', '.join([k for k, v in ai_context['includes'].items() if v])}]"
        )
        
        return system_prompt
    
    def get_cache_stats(self) -> Dict[str, Any]:
        """Cache statistics döndür"""
        return self.cache_manager.get_stats()
    
    def clear_cache(self) -> None:
        """Cache'i temizle"""
        self.cache_manager.clear_all()
    
    def get_indexer_stats(self) -> Dict[str, Any]:
        """Indexer statistics döndür"""
        return {
            "indexed_files": len(self.indexer.indices),
            "indices": {
                path: {
                    "functions": len(index.functions),
                    "classes": len(index.classes),
                    "async_functions": len(index.async_functions),
                    "imports": len(index.imports)
                }
                for path, index in self.indexer.indices.items()
            }
        }

# Global instance
_pipeline = None

def get_pipeline() -> AIEditorPipeline:
    """Get or create global pipeline"""
    global _pipeline
    if _pipeline is None:
        _pipeline = AIEditorPipeline()
    return _pipeline


# ============================================================================
# ENTEGRASYON HEDEFLERİ (ai_engine.py'de kullanılacak)
# ============================================================================

def create_ai_request_from_pipeline(
    file_path: str,
    file_content: str,
    user_message: str,
    system_prompt: Optional[str] = None
) -> Dict[str, Any]:
    """
    Complete AI request'i pipeline'dan oluştur
    ai_engine.py'de bu function'u çağır
    
    Returns:
        {
            "system_prompt": str,
            "context": str,
            "intent": RequestIntent,
            "metadata": {...}
        }
    """
    pipeline = get_pipeline()
    
    # Process through pipeline
    result = pipeline.process_ai_request(file_path, file_content, user_message)
    
    if result["status"] == "error":
        return {
            "error": result["error"]
        }
    
    ai_context = result.get("ai_context")
    context_str = pipeline.prepare_ai_input(ai_context) if ai_context else ""
    
    # System prompt (eğer verilmediyse default oluştur)
    if not system_prompt:
        system_prompt = (
            "You are an expert code assistant. "
            "Analyze the provided code and help with the user's request. "
            "Always provide clear, actionable suggestions."
        )
    
    return {
        "system_prompt": system_prompt,
        "context": context_str,
        "intent": result["intent"],
        "search_result": result["search_result"],
        "metadata": result["summary"],
        "reasoning_context": result.get("reasoning_context", {})
    }
