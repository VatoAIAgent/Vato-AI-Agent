"""
File Controller - File operations separated from UI
"""

import logging
import os
from typing import Dict, List, Any, Optional
from core.file_manager import FileManager


class FileController:
    """Handles file operations - separated from UI logic"""
    
    def __init__(self, file_manager: FileManager, update_callback):
        self.file_manager = file_manager
        self.update_callback = update_callback  # UI update callback

    def _resolve_full_path(self, filename: str) -> Optional[str]:
        full_path = self.file_manager.get_full_path(filename)
        if not full_path:
            self.update_callback(f"\n[❌ Invalid path: {filename}]\n", "error")
            return None
        return full_path
        
    def create_file(self, filename: str, content: str, source: str = "user") -> bool:
        """Create file with validation"""
        try:
            # Validate filename
            if not self._is_valid_filename(filename):
                self.update_callback(f"\n[❌ Invalid filename: {filename}]\n", "error")
                return False
            
            # Validate content
            if not content or len(content.strip()) < 5:
                self.update_callback(f"\n[❌ Content too short for {filename}]\n", "error")
                return False
            
            full_path = self._resolve_full_path(filename)
            if full_path is None:
                return False
            
            # Check if file exists
            if os.path.exists(full_path):
                self.update_callback(f"\n[⚠️ File {filename} already exists]\n", "warning")
                return self.update_file(filename, content, source)
            
            # Create file
            success = self.file_manager.write_file(full_path, content)
            if success:
                self.update_callback(f"\n[✅ {filename} created ({source})]\n", "system")
                return True
            else:
                self.update_callback(f"\n[❌ Failed to create {filename}]\n", "error")
                return False
                
        except Exception as e:
            logging.error(f"Create file error: {e}")
            self.update_callback(f"\n[❌ Error creating {filename}: {e}]\n", "error")
            return False
    
    def update_file(self, filename: str, content: str, source: str = "user") -> bool:
        """Update existing file"""
        try:
            full_path = self._resolve_full_path(filename)
            if full_path is None:
                return False
            
            # Check if file exists
            if not os.path.exists(full_path):
                return self.create_file(filename, content, source)
            
            # Read existing content
            existing_content = self.file_manager.read_file(full_path)
            if existing_content is None:
                self.update_callback(f"\n[❌ Cannot read {filename}]\n", "error")
                return False
            
            # Update file
            success = self.file_manager.write_file(full_path, content)
            if success:
                self.update_callback(f"\n[✅ {filename} updated ({source})]\n", "system")
                return True
            else:
                self.update_callback(f"\n[❌ Failed to update {filename}]\n", "error")
                return False
                
        except Exception as e:
            logging.error(f"Update file error: {e}")
            self.update_callback(f"\n[❌ Error updating {filename}: {e}]\n", "error")
            return False
    
    def delete_file(self, filename: str, source: str = "user") -> bool:
        """Delete file with confirmation"""
        try:
            full_path = self._resolve_full_path(filename)
            if full_path is None:
                return False
            
            # Check if file exists
            if not os.path.exists(full_path):
                self.update_callback(f"\n[⚠️ File {filename} does not exist]\n", "warning")
                return False
            
            # Delete file
            os.remove(full_path)
            self.update_callback(f"\n[🗑️ {filename} deleted ({source})]\n", "system")
            return True
            
        except Exception as e:
            logging.error(f"Delete file error: {e}")
            self.update_callback(f"\n[❌ Error deleting {filename}: {e}]\n", "error")
            return False
    
    def read_file(self, filename: str) -> Optional[str]:
        """Read file content"""
        try:
            full_path = self._resolve_full_path(filename)
            if full_path is None:
                return None
            content = self.file_manager.read_file(full_path)
            
            if content is not None:
                self.update_callback(f"\n[📖 {filename} read]\n", "system")
            else:
                self.update_callback(f"\n[❌ Cannot read {filename}]\n", "error")
            
            return content
            
        except Exception as e:
            logging.error(f"Read file error: {e}")
            self.update_callback(f"\n[❌ Error reading {filename}: {e}]\n", "error")
            return None
    
    def search_replace_in_file(self, filename: str, search_text: str, replace_text: str, source: str = "user") -> bool:
        """Search and replace in file"""
        try:
            full_path = self._resolve_full_path(filename)
            if full_path is None:
                return False
            content = self.file_manager.read_file(full_path)
            
            if content is None:
                self.update_callback(f"\n[❌ Cannot read {filename} for search/replace]\n", "error")
                return False
            
            # Check if search text exists
            if search_text not in content:
                self.update_callback(f"\n[⚠️ Text not found in {filename}]\n", "warning")
                return False
            
            # Replace
            new_content = content.replace(search_text, replace_text)
            success = self.file_manager.write_file(full_path, new_content)
            
            if success:
                self.update_callback(f"\n[🔄 {filename} search/replace completed ({source})]\n", "system")
                return True
            else:
                self.update_callback(f"\n[❌ Failed to update {filename}]\n", "error")
                return False
                
        except Exception as e:
            logging.error(f"Search/replace error: {e}")
            self.update_callback(f"\n[❌ Error in {filename}: {e}]\n", "error")
            return False
    
    def _is_valid_filename(self, filename: str) -> bool:
        """Validate filename"""
        if not filename or not filename.strip():
            return False
        
        filename = str(filename).strip().replace('\\', '/')
        if not filename or '//' in filename:
            return False

        path_parts = [part for part in filename.split('/') if part]
        if not path_parts or any(part in {'.', '..'} for part in path_parts):
            return False

        invalid_chars = {'<', '>', ':', '"', '|', '?', '*'}
        if any(any(char in invalid_chars for char in part) for part in path_parts):
            return False

        basename = path_parts[-1]
        if '.' not in basename:
            return False
        
        # Check for valid extensions
        valid_exts = {
            '.py', '.js', '.jsx', '.ts', '.tsx', '.html', '.htm', '.css', '.scss', '.sass', '.less',
            '.java', '.cpp', '.c', '.h', '.hpp', '.go', '.rs', '.txt', '.md', '.json', '.yaml', '.yml',
            '.xml', '.csv', '.toml', '.ini', '.env', '.php', '.phtml', '.sql', '.sh', '.bat', '.ps1',
            '.svg', '.gitignore', '.dockerfile'
        }
        _root, ext = os.path.splitext(basename)
        if ext.lower() not in valid_exts:
            return False
        
        # Check for reserved names
        reserved_names = ['CON', 'PRN', 'AUX', 'NUL', 'COM1', 'COM2', 'COM3', 'COM4', 'COM5', 'COM6', 'COM7', 'COM8', 'COM9', 'LPT1', 'LPT2', 'LPT3', 'LPT4', 'LPT5', 'LPT6', 'LPT7', 'LPT8', 'LPT9']
        if _root.upper() in reserved_names:
            return False

        resolver = getattr(self.file_manager, 'resolve_workspace_path', None)
        root_path = getattr(self.file_manager, 'root_path', None)
        if callable(resolver) and root_path:
            return resolver(filename) is not None
        
        return True
    
    def get_file_info(self, filename: str) -> Optional[Dict[str, Any]]:
        """Get file information"""
        try:
            full_path = self._resolve_full_path(filename)
            if full_path is None:
                return None
            
            if not os.path.exists(full_path):
                return None
            
            stat = os.stat(full_path)
            content = self.file_manager.read_file(full_path)
            
            return {
                'filename': filename,
                'full_path': full_path,
                'size': stat.st_size,
                'modified': stat.st_mtime,
                'lines': len(content.splitlines()) if content else 0,
                'characters': len(content) if content else 0
            }
            
        except Exception as e:
            logging.error(f"Get file info error: {e}")
            return None
    
    def list_files(self, directory: Optional[str] = None) -> List[Dict[str, Any]]:
        """List files in directory"""
        try:
            if directory is None:
                directory = self.file_manager.root_path
            if not directory:
                return []
            
            files = []
            for item in os.listdir(directory):
                full_path = os.path.join(directory, item)
                
                if os.path.isfile(full_path):
                    stat = os.stat(full_path)
                    files.append({
                        'filename': item,
                        'full_path': full_path,
                        'size': stat.st_size,
                        'modified': stat.st_mtime,
                        'is_file': True
                    })
            
            return sorted(files, key=lambda x: x['filename'].lower())
            
        except Exception as e:
            logging.error(f"List files error: {e}")
            return []
