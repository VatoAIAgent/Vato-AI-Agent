"""
WebSocket-based AI streaming for better performance and lower latency.
"""

import websockets
import json
import logging
from typing import Dict, Any, Optional
from collections.abc import AsyncGenerator


class WebSocketStreamManager:
    def __init__(self, ai_engine):
        self.ai_engine = ai_engine
        self.websocket: Optional[Any] = None
        self.is_connected = False
        self.response_cache: Dict[str, list[str]] = {}  # For response caching
        
    async def connect(self, uri: str = "ws://localhost:11434"):
        """Establish WebSocket connection"""
        try:
            self.websocket = await websockets.connect(uri)
            self.is_connected = True
            logging.info(f"WebSocket connected to {uri}")
            return True
        except Exception as e:
            logging.error(f"WebSocket connection failed: {e}")
            return False
    
    async def stream_chat(self, messages: list, is_continuation: bool = False) -> AsyncGenerator[str, None]:
        """Stream via WebSocket"""
        if not self.is_connected:
            await self.connect()
        
        # Cache kontrolü
        cache_key = self._generate_cache_key(messages, is_continuation)
        if cache_key in self.response_cache:
            logging.info(f"Cache hit for key: {cache_key}")
            for chunk in self.response_cache[cache_key]:
                yield chunk
            return
        
        try:
            websocket_client = self.websocket
            if websocket_client is None:
                raise RuntimeError("WebSocket connection is not available")

            # Request gönder
            request = {
                "messages": messages,
                "stream": True,
                "is_continuation": is_continuation,
                "request_id": cache_key
            }
            
            await websocket_client.send(json.dumps(request))
            
            # Stream al
            full_response = ""
            response_chunks = []
            
            async for message in websocket_client:
                data = json.loads(message)
                
                if data["type"] == "chunk":
                    chunk = data["content"]
                    full_response += chunk
                    response_chunks.append(chunk)
                    yield chunk
                    
                elif data["type"] == "done":
                    # Cache'e kaydet
                    self.response_cache[cache_key] = response_chunks
                    if len(self.response_cache) > 10:  # Son 10 yanıtı sakla
                        oldest_key = next(iter(self.response_cache))
                        del self.response_cache[oldest_key]
                    break
                    
                elif data["type"] == "error":
                    logging.error(f"Stream error: {data['error']}")
                    break
                    
        except Exception as e:
            logging.error(f"WebSocket stream error: {e}")
            yield f"Error: {str(e)}"
    
    def _generate_cache_key(self, messages: list, is_continuation: bool) -> str:
        """Generate cache key"""
        import hashlib
        content = json.dumps({"messages": messages, "continuation": is_continuation})
        return hashlib.md5(content.encode()).hexdigest()[:16]
    
    async def disconnect(self):
        """Close WebSocket connection"""
        if self.websocket:
            await self.websocket.close()
            self.is_connected = False
            logging.info("WebSocket disconnected")
