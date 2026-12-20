"""
Update Checker Module for Vato AI Agent
Checks for updates from vato.tr server
"""

import json
import time
from typing import Optional, Dict, Any
from core.settings_manager import get_app_dir
import os


def _get_requests() -> Any:
    import importlib

    return importlib.import_module("requests")


class UpdateChecker:
    """Check for application updates from vato.tr server"""

    # Current application version (update this when releasing new versions)
    CURRENT_VERSION = "3.2.131"

    # Fallback update API endpoint
    _FALLBACK_UPDATE_URL = "https://vato.tr/api/update.php"

    def __init__(self):
        self.current_version = self.CURRENT_VERSION
        self.update_info: Optional[Dict[str, Any]] = None

    def _get_update_url(self) -> str:
        try:
            from core.remote_model_client import get_remote_client
            client = get_remote_client()
            return client.update_api_url
        except Exception:
            return self._FALLBACK_UPDATE_URL

    def check_for_updates(self) -> Dict[str, Any]:
        """
        Check if a new version is available
        
        Returns:
            Dict with keys:
            - success: bool
            - has_update: bool
            - current_version: str
            - latest_version: str
            - download_url: str (if update available)
            - changelog: str (if update available)
            - file_size: int (if update available)
            - is_critical: bool (if update available)
            - error: str (if failed)
        """
        requests = _get_requests()
        try:
            params = {
                'action': 'check',
                'version': self.current_version
            }

            response = requests.get(
                self._get_update_url(),
                params=params,
                timeout=10,
                headers={
                    'Accept': 'application/json'
                }
            )

            if response.status_code == 200:
                data = response.json()
                self.update_info = data
                return data
            else:
                return {
                    'success': False,
                    'error': f'HTTP {response.status_code}'
                }

        except requests.exceptions.ConnectionError:
            return {
                'success': False,
                'error': 'Cannot connect to update server. Please check your internet connection.'
            }
        except requests.exceptions.Timeout:
            return {
                'success': False,
                'error': 'Connection timeout. Please try again.'
            }
        except json.JSONDecodeError:
            return {
                'success': False,
                'error': 'Invalid response from server.'
            }
        except Exception as e:
            return {
                'success': False,
                'error': f'Update check failed: {str(e)}'
            }

    def get_download_url(self, version: str) -> Dict[str, Any]:
        """
        Get download URL for a specific version
        
        Args:
            version: Version to download
            
        Returns:
            Dict with keys:
            - success: bool
            - download_url: str (if success)
            - file_size: int (if success)
            - error: str (if failed)
        """
        requests = _get_requests()
        try:
            data = {
                'action': 'download',
                'version': version
            }

            response = requests.post(
                self._get_update_url(),
                data=data,
                timeout=10,
                headers={
                    'Content-Type': 'application/x-www-form-urlencoded',
                    'Accept': 'application/json'
                }
            )

            if response.status_code == 200:
                return response.json()
            else:
                return {
                    'success': False,
                    'error': f'HTTP {response.status_code}'
                }

        except requests.exceptions.ConnectionError:
            return {
                'success': False,
                'error': 'Cannot connect to update server.'
            }
        except requests.exceptions.Timeout:
            return {
                'success': False,
                'error': 'Connection timeout.'
            }
        except Exception as e:
            return {
                'success': False,
                'error': f'Download URL fetch failed: {str(e)}'
            }

    def get_last_check_time(self) -> Optional[str]:
        """Get the last update check time from file"""
        last_check_file = os.path.join(get_app_dir(), "last_update_check.txt")
        if os.path.exists(last_check_file):
            try:
                with open(last_check_file) as f:
                    return f.read().strip()
            except Exception:
                pass
        return None

    def set_last_check_time(self):
        """Save the last update check time to file"""
        last_check_file = os.path.join(get_app_dir(), "last_update_check.txt")
        try:
            with open(last_check_file, 'w') as f:
                f.write(str(int(time.time())))
        except Exception:
            pass

    def should_check_for_updates(self, interval_hours: int = 24) -> bool:
        """
        Check if enough time has passed since last update check
        
        Args:
            interval_hours: Minimum hours between checks
            
        Returns:
            bool: True if should check for updates
        """
        import time

        last_check = self.get_last_check_time()
        if not last_check:
            return True

        try:
            last_check_timestamp = int(last_check)
            current_timestamp = int(time.time())
            hours_since_last_check = (current_timestamp - last_check_timestamp) / 3600
            return hours_since_last_check >= interval_hours
        except Exception:
            return True

    def get_current_version(self) -> str:
        """Get current application version"""
        return self.current_version

    def set_current_version(self, version: str):
        """Set current application version"""
        self.current_version = version


# Global update checker instance
update_checker = UpdateChecker()
