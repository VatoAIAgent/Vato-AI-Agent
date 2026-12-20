"""
Multi-Modal AI Understanding for Vato AI Agent
Text + Image + Code + Context understanding
"""
import base64
import re
from typing import Dict, List, Any, Tuple, Optional
from dataclasses import dataclass, field
from PIL import Image
import io

@dataclass
class MultiModalInput:
    text: str
    images: List[str] = field(default_factory=list)  # Base64 encoded images
    code_context: Optional[str] = None
    file_context: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None

@dataclass
class UnderstandingResult:
    primary_intent: str
    secondary_intents: List[str]
    entities: Dict[str, Any]
    visual_elements: List[Dict[str, Any]]
    code_elements: List[Dict[str, Any]]
    confidence: float
    suggested_actions: List[Dict[str, Any]]

class MultiModalUnderstanding:
    def __init__(self):
        self.visual_patterns = {
            'ui_elements': ['button', 'input', 'menu', 'dialog', 'window', 'form'],
            'code_elements': ['function', 'class', 'variable', 'loop', 'condition', 'import'],
            'diagram_elements': ['flowchart', 'workflow', 'architecture', 'schema'],
            'error_elements': ['error message', 'exception', 'bug', 'crash'],
            'data_elements': ['table', 'list', 'chart', 'graph', 'database']
        }
        
        self.intent_patterns = {
            'create_ui': ['oluştur', 'tasarla', 'arayüz', 'button', 'form', 'ekran'],
            'fix_error': ['hata', 'sorun', 'düzelt', 'çöz', 'debug', 'fix'],
            'implement_feature': ['özellik', 'fonksiyon', 'ekle', 'geliştir'],
            'analyze_design': ['analiz et', 'incele', 'yorumla', 'açıkla'],
            'generate_code': ['kod yaz', 'implement et', 'geliştir', 'programla'],
            'optimize': ['iyileştir', 'hızlandır', 'optimize et', 'daha iyi']
        }
    
    def understand_multimodal(self, modal_input: MultiModalInput) -> UnderstandingResult:
        """Multi-modal input'u anlar"""
        print("🧠 Processing multi-modal input...")
        
        # 1. Text understanding
        text_understanding = self._understand_text(modal_input.text)
        
        # 2. Image understanding
        image_understanding = self._understand_images(modal_input.images) if modal_input.images else {}
        
        # 3. Code context understanding
        code_understanding = self._understand_code(modal_input.code_context) if modal_input.code_context else {}
        
        # 4. File context understanding
        file_understanding = self._understand_file_context(modal_input.file_context) if modal_input.file_context else {}
        
        # 5. Cross-modal synthesis
        synthesis = self._synthesize_understandings(
            text_understanding, 
            image_understanding, 
            code_understanding, 
            file_understanding
        )
        
        return UnderstandingResult(
            primary_intent=synthesis['primary_intent'],
            secondary_intents=synthesis['secondary_intents'],
            entities=synthesis['entities'],
            visual_elements=synthesis['visual_elements'],
            code_elements=synthesis['code_elements'],
            confidence=synthesis['confidence'],
            suggested_actions=synthesis['suggested_actions']
        )
    
    def _understand_text(self, text: str) -> Dict[str, Any]:
        """Metni anlar"""
        understanding = {
            'keywords': self._extract_keywords(text),
            'sentiment': self._analyze_sentiment(text),
            'complexity': self._assess_text_complexity(text),
            'intent_scores': self._calculate_intent_scores(text)
        }
        return understanding
    
    def _understand_images(self, images_b64: List[str]) -> Dict[str, Any]:
        """Görüntüleri anlar"""
        visual_understanding = {
            'elements_found': [],
            'layout_analysis': {},
            'text_in_images': [],
            'code_in_images': [],
            'ui_components': []
        }
        
        for i, img_b64 in enumerate(images_b64):
            try:
                # Base64'ten decode et
                img_data = base64.b64decode(img_b64)
                img = Image.open(io.BytesIO(img_data))
                
                # Görüntü analizi
                analysis = self._analyze_image(img)
                visual_understanding['elements_found'].append(analysis)
                
            except Exception as e:
                print(f"Error analyzing image {i}: {e}")
                visual_understanding['elements_found'].append({'error': str(e)})
        
        return visual_understanding
    
    def _analyze_image(self, image: Image.Image) -> Dict[str, Any]:
        """Görüntüyü analiz eder"""
        analysis = {
            'size': image.size,
            'mode': image.mode,
            'detected_elements': [],
            'dominant_colors': self._get_dominant_colors(image),
            'text_regions': [],
            'ui_elements': []
        }
        
        # Basit element tespiti (renk ve konum bazlı)
        width, height = image.size
        pixels = image.load()
        
        # UI element tespiti
        ui_elements = self._detect_ui_elements(pixels, width, height)
        analysis['ui_elements'] = ui_elements
        
        # Metin bölgesi tespiti
        text_regions = self._detect_text_regions(pixels, width, height)
        analysis['text_regions'] = text_regions
        
        # Kod bloğu tespiti
        code_blocks = self._detect_code_blocks(pixels, width, height)
        analysis['code_blocks'] = code_blocks
        
        return analysis
    
    def _detect_ui_elements(self, pixels, width: int, height: int) -> List[Dict[str, Any]]:
        """UI elementlerini tespit eder"""
        elements = []
        
        # Basit renk bazlı tespit
        # Button-like regions (darker backgrounds)
        button_regions = self._find_button_regions(pixels, width, height)
        elements.extend(button_regions)
        
        # Input-like regions (lighter backgrounds)
        input_regions = self._find_input_regions(pixels, width, height)
        elements.extend(input_regions)
        
        return elements
    
    def _find_button_regions(self, pixels, width: int, height: int) -> List[Dict[str, Any]]:
        """Button benzeri bölgeleri bulur"""
        buttons = []
        
        # Örnek basit tespit: koyu renkli dikdörtgenler
        for y in range(0, height - 20, 10):
            for x in range(0, width - 60, 10):
                try:
                    # Bölgeyi kontrol et
                    region_colors = []
                    for dy in range(0, 20):
                        for dx in range(0, 60):
                            if x + dx < width and y + dy < height:
                                pixel = pixels[x + dx, y + dy]
                                region_colors.append(pixel)
                    
                    if region_colors:
                        avg_color = self._average_color(region_colors)
                        # Koyu renk mi?
                        if self._is_dark_color(avg_color):
                            buttons.append({
                                'type': 'button',
                                'position': (x, y),
                                'size': (60, 20),
                                'color': avg_color
                            })
                except Exception:
                    continue
        
        return buttons
    
    def _find_input_regions(self, pixels, width: int, height: int) -> List[Dict[str, Any]]:
        """Input benzeri bölgeleri bulur"""
        inputs = []
        
        # Örnek basit tespit: açık renkli dikdörtgenler
        for y in range(0, height - 15, 10):
            for x in range(0, width - 100, 10):
                try:
                    region_colors = []
                    for dy in range(0, 15):
                        for dx in range(0, 100):
                            if x + dx < width and y + dy < height:
                                pixel = pixels[x + dx, y + dy]
                                region_colors.append(pixel)
                    
                    if region_colors:
                        avg_color = self._average_color(region_colors)
                        # Açık renk mi?
                        if self._is_light_color(avg_color):
                            inputs.append({
                                'type': 'input',
                                'position': (x, y),
                                'size': (100, 15),
                                'color': avg_color
                            })
                except Exception:
                    continue
        
        return inputs
    
    def _detect_text_regions(self, pixels, width: int, height: int) -> List[Dict[str, Any]]:
        """Metin bölgelerini tespit eder"""
        text_regions = []
        
        # Basit metin tespiti: yüksek kontrastlı bölgeler
        for y in range(0, height - 10, 5):
            for x in range(0, width - 50, 5):
                try:
                    # Bölgedeki renk varyasyonunu kontrol et
                    region_colors = []
                    for dy in range(0, 10):
                        for dx in range(0, 50):
                            if x + dx < width and y + dy < height:
                                region_colors.append(pixels[x + dx, y + dy])
                    
                    if region_colors:
                        color_variance = self._calculate_color_variance(region_colors)
                        if color_variance > 0.3:  # Yüksek kontrast
                            text_regions.append({
                                'type': 'text',
                                'position': (x, y),
                                'size': (50, 10),
                                'variance': color_variance
                            })
                except Exception:
                    continue
        
        return text_regions
    
    def _detect_code_blocks(self, pixels, width: int, height: int) -> List[Dict[str, Any]]:
        """Kod bloklarını tespit eder"""
        code_blocks = []
        
        # Kod bloğu tespiti: düzenli yapılar
        for y in range(0, height - 30, 15):
            for x in range(0, width - 80, 15):
                try:
                    # Bölgedeki yapısal düzeni kontrol et
                    structure_score = self._analyze_structure(pixels, x, y, 80, 30)
                    if structure_score > 0.6:
                        code_blocks.append({
                            'type': 'code_block',
                            'position': (x, y),
                            'size': (80, 30),
                            'structure_score': structure_score
                        })
                except Exception:
                    continue
        
        return code_blocks
    
    def _analyze_structure(self, pixels, start_x: int, start_y: int, width: int, height: int) -> float:
        """Bölgedeki yapısal düzeni analiz eder"""
        structure_score = 0.0
        total_pixels = width * height
        
        if total_pixels == 0:
            return 0.0
        
        # Dikey ve yatay çizgileri kontrol et
        vertical_lines = 0
        horizontal_lines = 0
        
        for y in range(start_y, start_y + height):
            line_colors = []
            for x in range(start_x, start_x + width):
                try:
                    line_colors.append(pixels[x, y])
                except Exception:
                    continue
            
            if len(line_colors) > 1:
                line_variance = self._calculate_color_variance(line_colors)
                if line_variance < 0.1:  # Düz çizgi
                    vertical_lines += 1
        
        for x in range(start_x, start_x + width):
            column_colors = []
            for y in range(start_y, start_y + height):
                try:
                    column_colors.append(pixels[x, y])
                except Exception:
                    continue
            
            if len(column_colors) > 1:
                column_variance = self._calculate_color_variance(column_colors)
                if column_variance < 0.1:  # Düz çizgi
                    horizontal_lines += 1
        
        # Yapısal skor
        line_density = (vertical_lines + horizontal_lines) / (width + height)
        structure_score = min(line_density * 2, 1.0)
        
        return structure_score
    
    def _get_dominant_colors(self, image: Image.Image) -> List[Tuple[int, int, int]]:
        """Baskın renkleri bulur"""
        # Görüntüyü küçült ve renkleri analiz et
        small_img = image.convert('RGB').resize((50, 50))
        colors = [
            small_img.getpixel((x, y))
            for y in range(small_img.height)
            for x in range(small_img.width)
        ]
        
        # Renk frekansını hesapla
        color_counts = {}
        for color in colors:
            color_counts[color] = color_counts.get(color, 0) + 1
        
        # En sık 5 renk
        sorted_colors = sorted(color_counts.items(), key=lambda x: x[1], reverse=True)
        return [color for color, count in sorted_colors[:5]]
    
    def _average_color(self, colors: List) -> Tuple[int, int, int]:
        """Renklerin ortalamasını alır"""
        if not colors:
            return (0, 0, 0)
        
        r = sum(color[0] for color in colors) // len(colors)
        g = sum(color[1] for color in colors) // len(colors)
        b = sum(color[2] for color in colors) // len(colors)
        
        return (r, g, b)
    
    def _calculate_color_variance(self, colors: List) -> float:
        """Renk varyansını hesaplar"""
        if len(colors) < 2:
            return 0.0
        
        avg_color = self._average_color(colors)
        variance_sum = 0
        
        for color in colors:
            diff = sum(abs(color[i] - avg_color[i]) for i in range(3))
            variance_sum += diff
        
        return variance_sum / (len(colors) * 3 * 255)
    
    def _is_dark_color(self, color: Tuple[int, int, int]) -> bool:
        """Koyu renk mi kontrol eder"""
        r, g, b = color
        brightness = (r + g + b) / 3
        return brightness < 128
    
    def _is_light_color(self, color: Tuple[int, int, int]) -> bool:
        """Açık renk mi kontrol eder"""
        r, g, b = color
        brightness = (r + g + b) / 3
        return brightness > 128
    
    def _understand_code(self, code_context: str) -> Dict[str, Any]:
        """Kod context'ini anlar"""
        if not code_context:
            return {}
        
        understanding = {
            'language': self._detect_programming_language(code_context),
            'functions': self._extract_functions(code_context),
            'classes': self._extract_classes(code_context),
            'imports': self._extract_imports(code_context),
            'complexity': self._analyze_code_complexity(code_context),
            'patterns': self._detect_code_patterns(code_context)
        }
        
        return understanding
    
    def _detect_programming_language(self, code: str) -> str:
        """Programlama dilini tespit eder"""
        patterns = {
            'python': [r'import\s+\w+', r'def\s+\w+\s*\(', r'class\s+\w+\s*:'],
            'javascript': [r'function\s+\w+\s*\(', r'const\s+\w+\s*=', r'let\s+\w+\s*='],
            'html': [r'<html', r'<div', r'<span', r'<body'],
            'css': [r'\.+\s*\{', r'@media', r'#[a-zA-Z-]+\s*\{'],
            'java': [r'public\s+class', r'import\s+java\.', r'system\.out\.println'],
            'cpp': [r'#include\s*<', r'std::', r'cout\s*<<']
        }
        
        scores = {}
        for lang, lang_patterns in patterns.items():
            score = 0
            for pattern in lang_patterns:
                if re.search(pattern, code, re.IGNORECASE):
                    score += 1
            scores[lang] = score
        
        return max(scores, key=lambda language: scores[language]) if scores else 'unknown'
    
    def _extract_functions(self, code: str) -> List[str]:
        """Fonksiyonları çıkarır"""
        functions = []
        
        # Python fonksiyonları
        python_funcs = re.findall(r'def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(', code)
        functions.extend(python_funcs)
        
        # JavaScript fonksiyonları
        js_funcs = re.findall(r'function\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(', code)
        functions.extend(js_funcs)
        
        return list(set(functions))
    
    def _extract_classes(self, code: str) -> List[str]:
        """Sınıfları çıkarır"""
        classes = []
        
        # Python sınıfları
        python_classes = re.findall(r'class\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*[:\(]', code)
        classes.extend(python_classes)
        
        # JavaScript sınıfları
        js_classes = re.findall(r'class\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\{', code)
        classes.extend(js_classes)
        
        return list(set(classes))
    
    def _extract_imports(self, code: str) -> List[str]:
        """Import'ları çıkarır"""
        imports = []
        
        # Python import'ları
        python_imports = re.findall(r'import\s+([a-zA-Z_][a-zA-Z0-9_.]*)', code)
        imports.extend(python_imports)
        
        # JavaScript import'ları
        js_imports = re.findall(r'import\s+.*from\s+([\'"][^\'"]+[\'"])', code)
        imports.extend(js_imports)
        
        return list(set(imports))
    
    def _analyze_code_complexity(self, code: str) -> Dict[str, Any]:
        """Kod karmaşıklığını analiz eder"""
        lines = code.split('\n')
        
        complexity_metrics = {
            'line_count': len(lines),
            'function_count': len(self._extract_functions(code)),
            'class_count': len(self._extract_classes(code)),
            'import_count': len(self._extract_imports(code)),
            'max_line_length': max(len(line) for line in lines) if lines else 0,
            'nested_loops': self._count_nested_loops(code),
            'cyclomatic_complexity': self._calculate_cyclomatic_complexity(code)
        }
        
        return complexity_metrics
    
    def _count_nested_loops(self, code: str) -> int:
        """İç içe döngüleri sayar"""
        loop_keywords = ['for', 'while', 'do']
        max_nesting = 0
        
        for line in code.split('\n'):
            line_nesting = 0
            for keyword in loop_keywords:
                line_nesting += line.lower().count(keyword)
            max_nesting = max(max_nesting, line_nesting)
        
        return max_nesting
    
    def _calculate_cyclomatic_complexity(self, code: str) -> int:
        """Cyclomatic karmaşıklığını hesaplar"""
        decision_points = ['if', 'elif', 'for', 'while', 'case', 'catch', '&&', '||']
        complexity = 1  # Base complexity
        
        for line in code.split('\n'):
            for point in decision_points:
                complexity += line.lower().count(point)
        
        return complexity
    
    def _detect_code_patterns(self, code: str) -> List[str]:
        """Kod pattern'lerini tespit eder"""
        patterns = {
            'error_handling': r'(try|catch|except|throw|raise)',
            'database_operations': r'(select|insert|update|delete|create|drop)',
            'api_calls': r'(\.get\(|\.post\(|\.put\(|\.delete\()',
            'async_operations': r'(async|await|promise|callback)',
            'security_patterns': r'(hash|encrypt|decrypt|auth|token|jwt)',
            'design_patterns': r'(singleton|factory|observer|strategy|decorator)'
        }
        
        detected_patterns = []
        for pattern_name, pattern in patterns.items():
            if re.search(pattern, code, re.IGNORECASE):
                detected_patterns.append(pattern_name)
        
        return detected_patterns
    
    def _understand_file_context(self, file_context: Dict[str, Any]) -> Dict[str, Any]:
        """Dosya context'ini anlar"""
        understanding = {
            'file_types': [],
            'project_structure': {},
            'dependencies': [],
            'recent_changes': []
        }
        
        if not file_context:
            return understanding
        
        # Dosya tiplerini analiz et
        if 'files' in file_context:
            file_types = {}
            for file_path in file_context['files']:
                ext = file_path.split('.')[-1] if '.' in file_path else 'unknown'
                file_types[ext] = file_types.get(ext, 0) + 1
            understanding['file_types'] = file_types
        
        return understanding
    
    def _extract_keywords(self, text: str) -> List[str]:
        """Anahtar kelimeleri çıkarır"""
        # Basit keyword extraction
        words = re.findall(r'\b[a-zA-ZğüşıöçİĞÜŞÖÇ]{3,}\b', text.lower())
        
        # Stop words'leri çıkar
        stop_words = {'ve', 'ile', 'için', 'ama', 'fakat', 'ancak', 'bu', 'şu', 'o'}
        keywords = [word for word in words if word not in stop_words and len(word) > 3]
        
        return list(set(keywords))
    
    def _analyze_sentiment(self, text: str) -> str:
        """Duygu analizini yapar"""
        positive_words = ['güzel', 'harika', 'mükemmel', 'başarılı', 'iyi', 'sev']
        negative_words = ['kötü', 'hata', 'sorun', 'başarısız', 'kötü', 'beğenme']
        
        positive_count = sum(1 for word in positive_words if word in text.lower())
        negative_count = sum(1 for word in negative_words if word in text.lower())
        
        if positive_count > negative_count:
            return 'positive'
        elif negative_count > positive_count:
            return 'negative'
        else:
            return 'neutral'
    
    def _assess_text_complexity(self, text: str) -> str:
        """Metin karmaşıklığını değerlendirir"""
        sentences = text.split('.')
        words = text.split()
        
        avg_sentence_length = len(words) / len(sentences) if sentences else 0
        
        if avg_sentence_length < 10:
            return 'simple'
        elif avg_sentence_length < 20:
            return 'moderate'
        else:
            return 'complex'
    
    def _calculate_intent_scores(self, text: str) -> Dict[str, float]:
        """Intent skorlarını hesaplar"""
        intent_scores = {}
        text_lower = text.lower()
        
        for intent, keywords in self.intent_patterns.items():
            score = 0.0
            for keyword in keywords:
                if keyword in text_lower:
                    score += 1.0 / len(keywords)
            intent_scores[intent] = min(score, 1.0)
        
        return intent_scores
    
    def _synthesize_understandings(self, text_u: Dict, image_u: Dict, code_u: Dict, file_u: Dict) -> Dict[str, Any]:
        """Farklı modalite anlayışlarını birleştirir"""
        synthesis = {
            'primary_intent': 'general',
            'secondary_intents': [],
            'entities': {},
            'visual_elements': [],
            'code_elements': [],
            'confidence': 0.5,
            'suggested_actions': []
        }
        
        # Intent analizi
        text_intents = text_u.get('intent_scores', {})
        if text_intents:
            primary_intent = max(text_intents, key=text_intents.get)
            synthesis['primary_intent'] = primary_intent
            synthesis['secondary_intents'] = [k for k, v in text_intents.items() if v > 0.3 and k != primary_intent]
        
        # Entity birleştirme
        synthesis['entities'] = {
            'text_keywords': text_u.get('keywords', []),
            'visual_elements': image_u.get('elements_found', []),
            'code_functions': code_u.get('functions', []),
            'code_classes': code_u.get('classes', []),
            'file_types': file_u.get('file_types', {})
        }
        
        # Visual element birleştirme
        if image_u:
            for elements in image_u.get('elements_found', []):
                synthesis['visual_elements'].extend(elements.get('detected_elements', []))
        
        # Code element birleştirme
        if code_u:
            synthesis['code_elements'] = {
                'language': code_u.get('language'),
                'functions': code_u.get('functions', []),
                'classes': code_u.get('classes', []),
                'complexity': code_u.get('complexity', {})
            }
        
        # Confidence hesaplama
        confidence_factors = []
        
        # Text confidence
        text_confidence = max(text_intents.values()) if text_intents else 0.5
        confidence_factors.append(text_confidence)
        
        # Image confidence
        if image_u and image_u.get('elements_found'):
            image_confidence = 0.8  # Görüntü analizi daha güvenilir
            confidence_factors.append(image_confidence)
        
        # Code confidence
        if code_u:
            code_confidence = 0.9  # Kod context'i yüksek güvenilirlik
            confidence_factors.append(code_confidence)
        
        synthesis['confidence'] = sum(confidence_factors) / len(confidence_factors)
        
        # Action önerileri
        synthesis['suggested_actions'] = self._generate_suggested_actions(synthesis)
        
        return synthesis
    
    def _generate_suggested_actions(self, synthesis: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Önerilen eylemleri üretir"""
        actions = []
        
        primary_intent = synthesis['primary_intent']
        
        if primary_intent == 'create_ui':
            actions.extend([
                {'type': 'generate_ui_code', 'description': 'Generate UI component code'},
                {'type': 'create_html', 'description': 'Create HTML structure'},
                {'type': 'create_css', 'description': 'Create CSS styling'}
            ])
        
        elif primary_intent == 'fix_error':
            actions.extend([
                {'type': 'analyze_error', 'description': 'Analyze the error'},
                {'type': 'suggest_fix', 'description': 'Suggest code fixes'},
                {'type': 'debug_code', 'description': 'Debug the problematic code'}
            ])
        
        elif primary_intent == 'implement_feature':
            actions.extend([
                {'type': 'generate_feature_code', 'description': 'Generate feature implementation'},
                {'type': 'create_tests', 'description': 'Create unit tests'},
                {'type': 'update_documentation', 'description': 'Update documentation'}
            ])
        
        # Visual element bazlı eylemler
        if synthesis.get('visual_elements'):
            for element in synthesis['visual_elements']:
                if element.get('type') == 'button':
                    actions.append({'type': 'create_button', 'description': 'Create button component'})
                elif element.get('type') == 'input':
                    actions.append({'type': 'create_input', 'description': 'Create input field'})
        
        return actions
