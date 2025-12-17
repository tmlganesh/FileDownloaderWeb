# Create a demo torrent file for testing
import os
import hashlib
import bencode3
from datetime import datetime

def create_demo_torrent():
    """Create a simple demo torrent file for testing."""
    
    # Create a demo file to include in torrent
    demo_file_content = b"This is a demo file content for TorrentToZip application testing.\n" * 100
    demo_file_path = "demo_file.txt"
    
    # Write demo file
    with open(demo_file_path, 'wb') as f:
        f.write(demo_file_content)
    
    # Calculate file hash
    piece_length = 32768  # 32KB pieces
    pieces = b''
    
    with open(demo_file_path, 'rb') as f:
        while True:
            piece = f.read(piece_length)
            if not piece:
                break
            pieces += hashlib.sha1(piece).digest()
    
    # Create torrent data structure
    torrent_data = {
        'announce': 'http://tracker.example.com:8080/announce',
        'announce-list': [
            ['http://tracker.example.com:8080/announce'],
            ['http://backup-tracker.example.com:8080/announce']
        ],
        'comment': 'Demo torrent file created for TorrentToZip testing',
        'created by': 'TorrentToZip Demo Creator',
        'creation date': int(datetime.now().timestamp()),
        'info': {
            'name': 'TorrentToZip_Demo_File.txt',
            'length': len(demo_file_content),
            'piece length': piece_length,
            'pieces': pieces
        }
    }
    
    # Encode and save torrent file
    torrent_filename = 'demo.torrent'
    with open(torrent_filename, 'wb') as f:
        f.write(bencode3.bencode(torrent_data))
    
    print(f"Created demo torrent: {torrent_filename}")
    print(f"Demo file: {demo_file_path}")
    print(f"File size: {len(demo_file_content)} bytes")
    
    # Clean up demo file
    os.remove(demo_file_path)
    
    return torrent_filename

if __name__ == "__main__":
    create_demo_torrent()