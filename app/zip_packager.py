import os
import zipfile
import threading
from typing import Callable, Optional, List
import time
import logging

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ZipPackager:
    """
    High-performance ZIP file creator with progress tracking and compression options.
    """
    
    def __init__(self, compression_level: int = 6, chunk_size: int = 64 * 1024):
        """
        Initialize the ZIP packager.
        
        Args:
            compression_level (int): ZIP compression level (0-9, 0=no compression, 9=max compression)
            chunk_size (int): Chunk size for reading files (default 64KB)
        """
        self.compression_level = compression_level
        self.chunk_size = chunk_size
        self.progress_callback = None
        self.active_operations = {}
        
        # Determine compression method
        if compression_level == 0:
            self.compression_method = zipfile.ZIP_STORED
        else:
            self.compression_method = zipfile.ZIP_DEFLATED
    
    def set_progress_callback(self, callback: Callable[[dict], None]):
        """
        Set callback function for progress updates.
        
        Args:
            callback: Function that receives progress data
        """
        self.progress_callback = callback
    
    def create_zip_from_directory(self, source_dir: str, zip_path: str, 
                                operation_id: str, exclude_patterns: Optional[List[str]] = None) -> str:
        """
        Create a ZIP file from a directory with progress tracking.
        
        Args:
            source_dir (str): Source directory to compress
            zip_path (str): Output ZIP file path
            operation_id (str): Unique identifier for this operation
            exclude_patterns (List[str], optional): Patterns to exclude from ZIP
            
        Returns:
            str: Path to created ZIP file
        """
        try:
            # Ensure output directory exists
            os.makedirs(os.path.dirname(zip_path), exist_ok=True)
            
            # Get list of files to compress
            files_to_compress = self._get_file_list(source_dir, exclude_patterns)
            total_files = len(files_to_compress)
            total_size = sum(os.path.getsize(filepath) for filepath in files_to_compress)
            
            logger.info(f"Creating ZIP: {total_files} files, {self._format_size(total_size)} total")
            
            # Store operation info
            self.active_operations[operation_id] = {
                'total_files': total_files,
                'total_size': total_size,
                'processed_files': 0,
                'processed_size': 0,
                'start_time': time.time()
            }
            
            # Create ZIP file
            with zipfile.ZipFile(zip_path, 'w', 
                               compression=self.compression_method,
                               compresslevel=self.compression_level) as zipf:
                
                for i, file_path in enumerate(files_to_compress):
                    # Calculate relative path for ZIP entry
                    arcname = os.path.relpath(file_path, source_dir)
                    
                    # Add file to ZIP
                    self._add_file_to_zip(zipf, file_path, arcname, operation_id)
                    
                    # Update progress
                    self.active_operations[operation_id]['processed_files'] = i + 1
                    
                    if self.progress_callback:
                        self._send_progress_update(operation_id)
            
            # Final progress update
            if self.progress_callback:
                self._send_progress_update(operation_id, completed=True)
            
            logger.info(f"ZIP creation completed: {zip_path}")
            return zip_path
            
        except Exception as e:
            logger.error(f"ZIP creation failed: {str(e)}")
            raise
        finally:
            # Clean up operation info
            if operation_id in self.active_operations:
                del self.active_operations[operation_id]
    
    def create_zip_from_file_list(self, file_list: List[tuple], zip_path: str, 
                                operation_id: str) -> str:
        """
        Create ZIP from a list of (file_path, arcname) tuples.
        
        Args:
            file_list (List[tuple]): List of (source_path, archive_name) tuples
            zip_path (str): Output ZIP file path
            operation_id (str): Unique identifier for this operation
            
        Returns:
            str: Path to created ZIP file
        """
        try:
            # Ensure output directory exists
            os.makedirs(os.path.dirname(zip_path), exist_ok=True)
            
            # Calculate totals
            valid_files = [(src, arc) for src, arc in file_list if os.path.exists(src)]
            total_files = len(valid_files)
            total_size = sum(os.path.getsize(src) for src, _ in valid_files)
            
            logger.info(f"Creating ZIP from file list: {total_files} files, {self._format_size(total_size)} total")
            
            # Store operation info
            self.active_operations[operation_id] = {
                'total_files': total_files,
                'total_size': total_size,
                'processed_files': 0,
                'processed_size': 0,
                'start_time': time.time()
            }
            
            # Create ZIP file
            with zipfile.ZipFile(zip_path, 'w', 
                               compression=self.compression_method,
                               compresslevel=self.compression_level) as zipf:
                
                for i, (source_path, arcname) in enumerate(valid_files):
                    # Add file to ZIP
                    self._add_file_to_zip(zipf, source_path, arcname, operation_id)
                    
                    # Update progress
                    self.active_operations[operation_id]['processed_files'] = i + 1
                    
                    if self.progress_callback:
                        self._send_progress_update(operation_id)
            
            # Final progress update
            if self.progress_callback:
                self._send_progress_update(operation_id, completed=True)
            
            logger.info(f"ZIP creation completed: {zip_path}")
            return zip_path
            
        except Exception as e:
            logger.error(f"ZIP creation failed: {str(e)}")
            raise
        finally:
            # Clean up operation info
            if operation_id in self.active_operations:
                del self.active_operations[operation_id]
    
    def _add_file_to_zip(self, zipf: zipfile.ZipFile, file_path: str, 
                        arcname: str, operation_id: str):
        """
        Add a single file to the ZIP archive with chunked reading for large files.
        
        Args:
            zipf: ZipFile object
            file_path (str): Path to source file
            arcname (str): Name in archive
            operation_id (str): Operation identifier for progress tracking
        """
        file_size = os.path.getsize(file_path)
        
        # For small files, use regular method
        if file_size <= self.chunk_size * 2:
            zipf.write(file_path, arcname)
            self.active_operations[operation_id]['processed_size'] += file_size
            return
        
        # For large files, use chunked method
        with zipf.open(arcname, 'w') as zf:
            with open(file_path, 'rb') as f:
                while True:
                    chunk = f.read(self.chunk_size)
                    if not chunk:
                        break
                    
                    zf.write(chunk)
                    self.active_operations[operation_id]['processed_size'] += len(chunk)
                    
                    # Send progress update more frequently for large files
                    if self.progress_callback and len(chunk) == self.chunk_size:
                        self._send_progress_update(operation_id)
    
    def _get_file_list(self, directory: str, exclude_patterns: Optional[List[str]] = None) -> List[str]:
        """
        Get list of all files in directory, optionally excluding patterns.
        
        Args:
            directory (str): Directory to scan
            exclude_patterns (List[str], optional): Patterns to exclude
            
        Returns:
            List[str]: List of file paths
        """
        files = []
        exclude_patterns = exclude_patterns or []
        
        for root, dirs, filenames in os.walk(directory):
            # Remove excluded directories
            dirs[:] = [d for d in dirs if not self._should_exclude(d, exclude_patterns)]
            
            for filename in filenames:
                if not self._should_exclude(filename, exclude_patterns):
                    file_path = os.path.join(root, filename)
                    files.append(file_path)
        
        return files
    
    def _should_exclude(self, name: str, exclude_patterns: List[str]) -> bool:
        """
        Check if a file/directory should be excluded.
        
        Args:
            name (str): File or directory name
            exclude_patterns (List[str]): Patterns to exclude
            
        Returns:
            bool: True if should be excluded
        """
        import fnmatch
        
        for pattern in exclude_patterns:
            if fnmatch.fnmatch(name, pattern):
                return True
        return False
    
    def _send_progress_update(self, operation_id: str, completed: bool = False):
        """
        Send progress update via callback.
        
        Args:
            operation_id (str): Operation identifier
            completed (bool): Whether operation is completed
        """
        if operation_id not in self.active_operations:
            return
        
        op_info = self.active_operations[operation_id]
        elapsed_time = time.time() - op_info['start_time']
        
        # Calculate progress percentage
        if op_info['total_size'] > 0:
            progress = (op_info['processed_size'] / op_info['total_size']) * 100
        else:
            progress = (op_info['processed_files'] / op_info['total_files']) * 100
        
        # Calculate speed
        if elapsed_time > 0:
            speed = op_info['processed_size'] / elapsed_time
        else:
            speed = 0
        
        # Calculate ETA
        if speed > 0 and not completed:
            remaining_size = op_info['total_size'] - op_info['processed_size']
            eta = remaining_size / speed
        else:
            eta = 0
        
        progress_data = {
            'operation_id': operation_id,
            'progress': min(100.0, progress) if not completed else 100.0,
            'processed_files': op_info['processed_files'],
            'total_files': op_info['total_files'],
            'processed_size': op_info['processed_size'],
            'total_size': op_info['total_size'],
            'speed': speed,
            'eta': eta,
            'elapsed_time': elapsed_time,
            'completed': completed,
            'speed_formatted': self._format_speed(speed),
            'processed_size_formatted': self._format_size(op_info['processed_size']),
            'total_size_formatted': self._format_size(op_info['total_size'])
        }
        
        self.progress_callback(progress_data)
    
    def _format_size(self, size: int) -> str:
        """
        Format size in human-readable format.
        
        Args:
            size (int): Size in bytes
            
        Returns:
            str: Formatted size string
        """
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024.0:
                return f"{size:.2f} {unit}"
            size /= 1024.0
        return f"{size:.2f} PB"
    
    def _format_speed(self, speed: float) -> str:
        """
        Format speed in human-readable format.
        
        Args:
            speed (float): Speed in bytes per second
            
        Returns:
            str: Formatted speed string
        """
        return f"{self._format_size(speed)}/s"
    
    def get_operation_status(self, operation_id: str) -> Optional[dict]:
        """
        Get current status of an operation.
        
        Args:
            operation_id (str): Operation identifier
            
        Returns:
            Optional[dict]: Operation status or None if not found
        """
        if operation_id in self.active_operations:
            op_info = self.active_operations[operation_id]
            elapsed_time = time.time() - op_info['start_time']
            
            return {
                'operation_id': operation_id,
                'processed_files': op_info['processed_files'],
                'total_files': op_info['total_files'],
                'processed_size': op_info['processed_size'],
                'total_size': op_info['total_size'],
                'elapsed_time': elapsed_time,
                'progress': (op_info['processed_size'] / op_info['total_size']) * 100 if op_info['total_size'] > 0 else 0
            }
        
        return None
    
    def cancel_operation(self, operation_id: str) -> bool:
        """
        Cancel an active operation (note: this is limited as ZIP creation can't be easily interrupted).
        
        Args:
            operation_id (str): Operation to cancel
            
        Returns:
            bool: True if operation was found and marked for cancellation
        """
        if operation_id in self.active_operations:
            # Mark for cancellation (implementation would need to check this flag)
            self.active_operations[operation_id]['cancelled'] = True
            return True
        return False


class FastZipPackager(ZipPackager):
    """
    Ultra-fast ZIP packager optimized for maximum speed.
    """
    
    def __init__(self, num_threads: int = 4):
        """
        Initialize with no compression for maximum speed.
        
        Args:
            num_threads (int): Number of threads for parallel processing
        """
        super().__init__(compression_level=0, chunk_size=256 * 1024)  # No compression, larger chunks
        self.num_threads = num_threads
    
    def create_zip_parallel(self, source_dir: str, zip_path: str, operation_id: str) -> str:
        """
        Create ZIP using multiple threads for maximum speed.
        Note: This is a simplified version - full parallel ZIP creation is complex.
        
        Args:
            source_dir (str): Source directory
            zip_path (str): Output ZIP path
            operation_id (str): Operation identifier
            
        Returns:
            str: Path to created ZIP file
        """
        # For now, use the regular method but with optimized settings
        # Full parallel implementation would require more complex coordination
        return self.create_zip_from_directory(source_dir, zip_path, operation_id)


if __name__ == "__main__":
    # Test the packager
    packager = ZipPackager(compression_level=6)
    
    def progress_callback(data):
        print(f"ZIP Progress: {data['progress']:.1f}% - "
              f"{data['processed_files']}/{data['total_files']} files - "
              f"Speed: {data['speed_formatted']}")
    
    packager.set_progress_callback(progress_callback)
    print("ZipPackager initialized and ready for use!")