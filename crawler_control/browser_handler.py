import os
import tempfile
import threading
import time
from datetime import datetime
from typing import Optional

class BrowserQRCodeHandler:
    """
    Handles browser automation and QR code capture for login processes
    """
    
    def __init__(self):
        self.qr_code_path = None
        self.is_capturing = False
        self.capture_thread = None
        
    def start_capture(self, platform: str):
        """
        Start capturing QR codes for the specified platform
        """
        if self.is_capturing:
            return False
            
        self.is_capturing = True
        self.capture_thread = threading.Thread(target=self._capture_qr_code, args=(platform,))
        self.capture_thread.daemon = True
        self.capture_thread.start()
        return True
    
    def stop_capture(self):
        """
        Stop capturing QR codes
        """
        self.is_capturing = False
        if self.capture_thread:
            self.capture_thread.join(timeout=2)
    
    def _capture_qr_code(self, platform: str):
        """
        Internal method to capture QR codes from browser
        This is a simplified implementation - in a real scenario, 
        this would interface with the MediaCrawler's browser instance
        """
        try:
            import sys
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'MediaCrawler-tic'))
            
            # Import required modules from MediaCrawler
            from media_platform.xhs.login import XiaoHongShuLogin
            from tools.browser_launcher import BrowserLauncher
            from tools.cdp_browser import CDPBrowserManager
            import asyncio
            
            # Create a temporary file to store the QR code
            temp_dir = os.path.join(tempfile.gettempdir(), 'mediacrawler_qrcodes')
            os.makedirs(temp_dir, exist_ok=True)
            
            # Generate filename with timestamp
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            qr_filename = os.path.join(temp_dir, f"qrcode_{platform}_{timestamp}.png")
            
            # In a real implementation, we would:
            # 1. Launch a browser instance
            # 2. Navigate to the login page for the specific platform
            # 3. Detect and capture the QR code image
            # 4. Save it to the temporary file
            
            # For now, we'll simulate the process by creating a placeholder
            # In a real implementation, this would involve actual browser automation
            self._simulate_qr_code_capture(qr_filename, platform)
            
            self.qr_code_path = qr_filename
            
        except ImportError as e:
            print(f"Could not import MediaCrawler modules: {e}")
            # Fallback: create a dummy QR code image
            self._create_dummy_qr_code()
        except Exception as e:
            print(f"Error during QR code capture: {e}")
            self._create_dummy_qr_code()
    
    def _simulate_qr_code_capture(self, qr_filename: str, platform: str):
        """
        Simulate QR code capture by creating a placeholder image
        """
        try:
            # Try to create a simple QR code image using qrcode library
            import qrcode
            import cv2
            import numpy as np
            
            # Create a simple QR code with platform info
            qr_data = f"mediacrawler_login://{platform}?ts={int(time.time())}"
            qr = qrcode.QRCode(version=1, box_size=10, border=5)
            qr.add_data(qr_data)
            qr.make(fit=True)
            
            # Create image
            img = qr.make_image(fill_color="black", back_color="white")
            img.save(qr_filename)
            
        except ImportError:
            # If qrcode library is not available, create a dummy image
            self._create_dummy_qr_code()
    
    def _create_dummy_qr_code(self):
        """
        Create a dummy QR code image if libraries are not available
        """
        try:
            import PIL.Image as Image
            import PIL.ImageDraw as ImageDraw
            
            # Create a simple black and white pattern resembling a QR code
            size = 200
            img = Image.new('RGB', (size, size), 'white')
            draw = ImageDraw.Draw(img)
            
            # Draw a simple pattern
            for i in range(0, size, 20):
                for j in range(0, size, 20):
                    if (i // 20 + j // 20) % 2 == 0:
                        draw.rectangle([i, j, i+10, j+10], fill='black')
            
            # Add corner squares like a QR code
            draw.rectangle([0, 0, 60, 60], fill='black')
            draw.rectangle([size-60, 0, size, 60], fill='black')
            draw.rectangle([0, size-60, 60, size], fill='black')
            
            # Save to temp file
            temp_dir = os.path.join(tempfile.gettempdir(), 'mediacrawler_qrcodes')
            os.makedirs(temp_dir, exist_ok=True)
            
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            qr_filename = os.path.join(temp_dir, f"dummy_qrcode_{timestamp}.png")
            img.save(qr_filename)
            
            self.qr_code_path = qr_filename
            
        except ImportError:
            # If PIL is not available, we can't create an image
            print("Pillow library not available, cannot create QR code image")
            pass
    
    def get_latest_qr_code_path(self) -> Optional[str]:
        """
        Get the path to the latest captured QR code
        """
        return self.qr_code_path
    
    def is_capture_active(self) -> bool:
        """
        Check if QR code capture is currently active
        """
        return self.is_capturing and (self.capture_thread is None or self.capture_thread.is_alive())


# Global instance for handling QR code capture
qr_handler = BrowserQRCodeHandler()


def get_qr_code_handler():
    """
    Get the global QR code handler instance
    """
    return qr_handler