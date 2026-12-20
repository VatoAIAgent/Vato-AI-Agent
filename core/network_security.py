"""
Güvenli network istekleri modülü
URL validation, timeout, size limit kontrolleri
"""

import ipaddress
import logging
import socket
import urllib.parse
from typing import Optional, Tuple


class SafeNetworkClient:
    """Güvenli HTTP istekleri için client"""
    
    def __init__(self):
        # Ayarlardan değerleri al
        try:
            from core.settings_manager import get_setting
            self.max_response_size_mb = get_setting('max_response_size_mb', 10)
            self.default_timeout = get_setting('network_timeout', 30)
            self.enable_url_validation = get_setting('enable_url_validation', True)
        except ImportError:
            # Settings yoksa varsayılan değerler
            self.max_response_size_mb = 10
            self.default_timeout = 30
            self.enable_url_validation = True
        
        self.max_timeout = 300  # Maksimum timeout sabit
        self.max_redirects = 5
        self.blocked_domains = [
            'localhost', '127.0.0.1', '0.0.0.0',
            '10.', '172.16.', '172.17.', '172.18.', '172.19.',
            '172.20.', '172.21.', '172.22.', '172.23.', '172.24.',
            '172.25.', '172.26.', '172.27.', '172.28.', '172.29.',
            '172.30.', '172.31.', '192.168.'
        ]
        self.blocked_extensions = [
            '.exe', '.dll', '.bat', '.cmd', '.sh', '.bin',
            '.msi', '.dmg', '.pkg', '.deb', '.rpm'
        ]

    def _is_private_or_local_ip(self, ip_text: str) -> bool:
        try:
            address = ipaddress.ip_address(str(ip_text or '').split('%', 1)[0])
        except ValueError:
            return False

        return bool(
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_reserved
            or address.is_unspecified
        )

    def _resolve_host_addresses(self, hostname: str, port: Optional[int]) -> tuple[bool, set[str] | str]:
        host = str(hostname or '').strip()
        if not host:
            return False, 'Host bilgisi eksik'

        if self._is_private_or_local_ip(host):
            return False, f'Bloklu domain/IP: {host}'

        try:
            resolved = socket.getaddrinfo(
                host,
                port,
                family=socket.AF_UNSPEC,
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as error:
            return False, f'DNS resolve hatası: {error}'
        except Exception as error:
            return False, f'Host resolve hatası: {error}'

        addresses: set[str] = set()
        for entry in resolved:
            sockaddr = entry[4]
            if not sockaddr:
                continue
            ip_text = str(sockaddr[0] or '').strip()
            if ip_text:
                addresses.add(ip_text)

        if not addresses:
            return False, f'Host icin IP bulunamadi: {host}'

        for ip_text in addresses:
            if self._is_private_or_local_ip(ip_text):
                return False, f'Bloklu domain/IP: {host} -> {ip_text}'

        return True, addresses

    def _validate_resolved_target(self, parsed: urllib.parse.ParseResult) -> Tuple[bool, str]:
        hostname = str(parsed.hostname or '').strip().lower()
        if not hostname:
            return False, 'Host bilgisi eksik'

        for blocked in self.blocked_domains:
            if hostname.startswith(blocked.lower()):
                return False, f'Bloklu domain/IP: {hostname}'

        default_port = 443 if parsed.scheme == 'https' else 80
        resolution_ok, resolution_result = self._resolve_host_addresses(hostname, parsed.port or default_port)
        if not resolution_ok:
            return False, str(resolution_result)

        return True, ''
    
    def validate_url(self, url: str) -> Tuple[bool, str]:
        """
        URL güvenlik kontrolü
        Returns: (is_valid, error_message)
        """
        if not url or not isinstance(url, str):
            return False, "Geçersiz URL formatı"
        
        # URL parsing
        try:
            parsed = urllib.parse.urlparse(url)
        except Exception as e:
            return False, f"URL parse hatası: {e}"
        
        # Scheme kontrolü
        if parsed.scheme not in ['http', 'https']:
            return False, f"Desteklenmeyen protokol: {parsed.scheme}"
        
        # Host kontrolü
        if not parsed.hostname:
            return False, "Host bilgisi eksik"

        resolution_ok, resolution_error = self._validate_resolved_target(parsed)
        if not resolution_ok:
            return False, resolution_error
        
        # Port kontrolü
        if parsed.port and parsed.port > 65535:
            return False, f"Geçersiz port: {parsed.port}"
        
        # Path kontrolü
        path = parsed.path.lower()
        for ext in self.blocked_extensions:
            if path.endswith(ext):
                return False, f"Bloklu dosya uzantısı: {ext}"
        
        # URL length kontrolü
        if len(url) > 2000:
            return False, "URL çok uzun (max 2000 karakter)"
        
        return True, ""
    
    def validate_timeout(self, timeout: Optional[int]) -> int:
        """Timeout değerini doğrula ve sınırla"""
        if timeout is None:
            return self.default_timeout
        
        try:
            timeout_int = int(timeout)
            if timeout_int < 1:
                return self.default_timeout
            if timeout_int > self.max_timeout:
                logging.warning(f"Timeout sınırlandı: {timeout_int}s -> {self.max_timeout}s")
                return self.max_timeout
            return timeout_int
        except (ValueError, TypeError):
            return self.default_timeout
    
    def check_response_size(self, content_length: Optional[int]) -> bool:
        """Yanıt boyutunu kontrol et"""
        if content_length is None:
            return True  # Bilinmiyorsa devam et
        
        max_bytes = self.max_response_size_mb * 1024 * 1024
        if content_length > max_bytes:
            logging.error(f"Yanıt çok büyük: {content_length / (1024*1024):.1f}MB (limit: {self.max_response_size_mb}MB)")
            return False
        return True
    
    def safe_request(self, url: str, timeout: Optional[int] = None) -> Tuple[bool, str]:
        """
        Güvenli HTTP isteği yap
        
        Returns: (success, content_or_error)
        """
        # URL validasyonu
        is_valid, error = self.validate_url(url)
        if not is_valid:
            return False, f"URL validasyon hatası: {error}"
        
        # Timeout validasyonu
        safe_timeout = self.validate_timeout(timeout)
        
        try:
            import requests
        except ImportError as e:
            return False, f"Requests modülü kullanılamıyor: {e}"

        try:
            session = requests.Session()
            current_url = url

            for redirect_count in range(self.max_redirects + 1):
                response = session.get(
                    current_url,
                    timeout=safe_timeout,
                    stream=True,
                    allow_redirects=False,
                    headers={'User-Agent': 'VatoAIEditor/1.0'}
                )

                is_redirect = bool(
                    getattr(response, 'is_redirect', False)
                    or getattr(response, 'is_permanent_redirect', False)
                    or 300 <= int(getattr(response, 'status_code', 0) or 0) < 400
                )
                if is_redirect:
                    if redirect_count >= self.max_redirects:
                        return False, f'Redirect limiti aşıldı ({self.max_redirects})'
                    location = str(response.headers.get('Location') or '').strip()
                    response.close()
                    if not location:
                        return False, 'Redirect konumu eksik'
                    current_url = urllib.parse.urljoin(current_url, location)
                    is_valid, error = self.validate_url(current_url)
                    if not is_valid:
                        return False, f'Redirect validasyon hatası: {error}'
                    continue

                response.raise_for_status()

                # Content-Length kontrolü
                content_length = response.headers.get('Content-Length')
                if content_length:
                    if not self.check_response_size(int(content_length)):
                        response.close()
                        return False, 'Yanıt boyutu limiti aşıldı'

                # İçeriği oku (boyut limiti ile)
                max_bytes = self.max_response_size_mb * 1024 * 1024
                content = b''
                for chunk in response.iter_content(chunk_size=8192):
                    content += chunk
                    if len(content) > max_bytes:
                        response.close()
                        return False, f'Yanıt boyutu limiti aşıldı ({self.max_response_size_mb}MB)'

                response.close()
                return True, content.decode('utf-8', errors='replace')

            return False, 'İstek tamamlanamadı'
            
        except requests.Timeout:
            return False, f"İstek zaman aşımı ({safe_timeout}s)"
        except requests.RequestException as e:
            return False, f"HTTP istek hatası: {e}"
        except Exception as e:
            return False, f"İstek hatası: {e}"


# Global instance
_safe_network_client = None

def get_safe_network_client() -> SafeNetworkClient:
    """Global SafeNetworkClient instance'ı al"""
    global _safe_network_client
    if _safe_network_client is None:
        _safe_network_client = SafeNetworkClient()
    return _safe_network_client


def safe_web_request(url: str, timeout: Optional[int] = None) -> Tuple[bool, str]:
    """
    Kolay kullanım için helper fonksiyon
    
    Returns: (success, content_or_error)
    """
    client = get_safe_network_client()
    return client.safe_request(url, timeout)


def validate_url(url: str) -> Tuple[bool, str]:
    """
    URL validasyonu için helper fonksiyon
    
    Returns: (is_valid, error_message)
    """
    client = get_safe_network_client()
    return client.validate_url(url)
