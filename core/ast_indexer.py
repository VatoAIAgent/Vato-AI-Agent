"""
AST-Based Code Indexer for Production-Level Performance
Dosyaları hızlı şekilde index eder, functions/classes bulur
"""
import ast
import re
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field

@dataclass
class CodeSymbol:
    """Bir symbol (function, class, vb) temsil eder"""
    name: str
    type: str  # "function", "class", "method", "async_function"
    start_line: int
    end_line: int
    parent: Optional[str] = None  # Class name eğer method ise
    decorators: List[str] = field(default_factory=list)
    arguments: List[str] = field(default_factory=list)
    docstring: Optional[str] = None
    
    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "type": self.type,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "parent": self.parent,
            "decorators": self.decorators,
            "arguments": self.arguments,
            "docstring": self.docstring
        }

@dataclass
class FileIndex:
    """Bir dosyanın tüm index bilgisi"""
    file_path: str
    file_hash: str
    language: str
    imports: List[str] = field(default_factory=list)
    functions: Dict[str, CodeSymbol] = field(default_factory=dict)
    classes: Dict[str, CodeSymbol] = field(default_factory=dict)
    async_functions: Dict[str, CodeSymbol] = field(default_factory=dict)
    
    def get_all_symbols(self) -> Dict[str, CodeSymbol]:
        """Tüm symbol'leri bir dictionary'de döndür"""
        result = {}
        result.update(self.functions)
        result.update(self.classes)
        result.update(self.async_functions)
        return result
    
    def to_dict(self) -> Dict:
        return {
            "file_path": self.file_path,
            "file_hash": self.file_hash,
            "language": self.language,
            "imports": self.imports,
            "functions": {k: v.to_dict() for k, v in self.functions.items()},
            "classes": {k: v.to_dict() for k, v in self.classes.items()},
            "async_functions": {k: v.to_dict() for k, v in self.async_functions.items()},
        }

class ASTIndexer:
    """
    Python dosyalarını AST ile parse ederek index oluşturur
    Fonksiyon/class bulmaları anında hale getirir
    """
    
    def __init__(self):
        self.indices: Dict[str, FileIndex] = {}
    
    def index_file(self, file_path: str, content: str) -> FileIndex:
        """
        Dosyayı parse et ve index oluştur
        
        Args:
            file_path: Dosya yolu
            content: Dosya içeriği
            
        Returns:
            FileIndex nesnesi
        """
        try:
            tree = ast.parse(content)
            imports = self._extract_imports(tree)
            functions, async_functions = self._extract_functions(tree, content)
            classes = self._extract_classes(tree, content)
            
            # File hash
            import hashlib
            file_hash = hashlib.md5(content.encode()).hexdigest()
            
            index = FileIndex(
                file_path=file_path,
                file_hash=file_hash,
                language="python",
                imports=imports,
                functions=functions,
                classes=classes,
                async_functions=async_functions
            )
            
            self.indices[file_path] = index
            return index
            
        except SyntaxError:
            # Syntax error durumunda boş index döndür
            import hashlib
            file_hash = hashlib.md5(content.encode()).hexdigest()
            return FileIndex(
                file_path=file_path,
                file_hash=file_hash,
                language="python"
            )
    
    def _extract_imports(self, tree: ast.AST) -> List[str]:
        """Import statement'larını çıkar"""
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for alias in node.names:
                    if alias.name == "*":
                        imports.append(f"from {module} import *")
                    else:
                        imports.append(f"from {module} import {alias.name}")
        return imports
    
    def _extract_functions(
        self, tree: ast.AST, content: str
    ) -> Tuple[Dict[str, CodeSymbol], Dict[str, CodeSymbol]]:
        """Function ve async function'ları çıkar"""
        functions = {}
        async_functions = {}
        
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                symbol = self._create_symbol_from_def(node, content)
                functions[node.name] = symbol
            elif isinstance(node, ast.AsyncFunctionDef):
                symbol = self._create_symbol_from_def(node, content, async_=True)
                async_functions[node.name] = symbol
        
        return functions, async_functions
    
    def _extract_classes(self, tree: ast.AST, content: str) -> Dict[str, CodeSymbol]:
        """Classes'ları çıkar"""
        classes = {}
        
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                symbol = self._create_symbol_from_class(node, content)
                classes[node.name] = symbol
        
        return classes
    
    def _create_symbol_from_def(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef, content: str, async_: bool = False
    ) -> CodeSymbol:
        """FunctionDef node'undan CodeSymbol oluştur"""
        decorators = [ast.unparse(d) for d in node.decorator_list]
        arguments = [arg.arg for arg in node.args.args]
        docstring = ast.get_docstring(node)
        
        symbol_type = "async_function" if async_ else "function"
        
        return CodeSymbol(
            name=node.name,
            type=symbol_type,
            start_line=node.lineno,
            end_line=node.end_lineno or node.lineno,
            decorators=decorators,
            arguments=arguments,
            docstring=docstring
        )
    
    def _create_symbol_from_class(
        self, node: ast.ClassDef, content: str
    ) -> CodeSymbol:
        """ClassDef node'undan CodeSymbol oluştur"""
        docstring = ast.get_docstring(node)
        
        return CodeSymbol(
            name=node.name,
            type="class",
            start_line=node.lineno,
            end_line=node.end_lineno or node.lineno,
            docstring=docstring
        )
    
    def find_symbol(self, file_path: str, symbol_name: str) -> Optional[CodeSymbol]:
        """
        Dosyada sembol bul
        Örn: find_symbol("main.py", "login_user") -> CodeSymbol
        """
        if file_path not in self.indices:
            return None
        
        index = self.indices[file_path]
        all_symbols = index.get_all_symbols()
        return all_symbols.get(symbol_name)
    
    def search_by_pattern(
        self, file_path: str, pattern: str, limit: int = 10
    ) -> List[CodeSymbol]:
        """
        Regex pattern'e göre symbol'ler ara
        Örn: search_by_pattern("main.py", "login.*") -> [CodeSymbol, ...]
        """
        if file_path not in self.indices:
            return []
        
        index = self.indices[file_path]
        all_symbols = index.get_all_symbols()
        
        try:
            regex = re.compile(pattern, re.IGNORECASE)
            matches = [
                symbol for name, symbol in all_symbols.items() 
                if regex.search(name)
            ]
            return matches[:limit]
        except re.error:
            return []
    
    def get_line_range(
        self, file_path: str, start_line: int, end_line: int, content: str
    ) -> str:
        """
        Dosyadan belirli satırları çıkar
        """
        lines = content.split("\n")
        # Line numbers 1-based
        selected = lines[start_line - 1:end_line]
        return "\n".join(selected)
    
    def get_dependencies(
        self, file_path: str, symbol_name: str
    ) -> Dict[str, Any]:
        """
        Bir symbol'ün dependencies'ini bulur (imports, related classes/functions)
        """
        if file_path not in self.indices:
            return {}
        
        index = self.indices[file_path]
        symbol = self.find_symbol(file_path, symbol_name)
        
        if not symbol:
            return {}
        
        return {
            "symbol": symbol.to_dict(),
            "imports": index.imports,
            "same_type": [
                s.to_dict() for s in index.get_all_symbols().values()
                if s.type == symbol.type and s.name != symbol_name
            ][:5]  # İlk 5'ini göster
        }
    
    def is_cache_valid(self, file_path: str, content: str) -> bool:
        """
        Index'in cache'si hala geçerli mi? (Hash check)
        """
        import hashlib
        
        if file_path not in self.indices:
            return False
        
        current_hash = hashlib.md5(content.encode()).hexdigest()
        cached_hash = self.indices[file_path].file_hash
        
        return current_hash == cached_hash

# Global instance
_indexer = None

def get_indexer() -> ASTIndexer:
    """Get or create global indexer instance"""
    global _indexer
    if _indexer is None:
        _indexer = ASTIndexer()
    return _indexer
