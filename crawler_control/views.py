from django.shortcuts import render
from django.http import JsonResponse, FileResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
import json
import requests
import os
import subprocess
import signal
import threading
import queue
from datetime import datetime
from enum import Enum
from typing import Optional
import mimetypes
import shutil
from pathlib import Path

# Import our browser handler
from .browser_handler import get_qr_code_handler

# Define the same enums and classes as in the MediaCrawler API
class PlatformEnum(str, Enum):
    XHS = "xhs"
    DOUYIN = "dy"
    KUAISHOU = "ks"
    BILIBILI = "bili"
    WEIBO = "wb"
    TIEBA = "tieba"
    ZHIHU = "zhihu"

class LoginTypeEnum(str, Enum):
    QRCODE = "qrcode"
    PHONE = "phone"
    COOKIE = "cookie"

class CrawlerTypeEnum(str, Enum):
    SEARCH = "search"
    DETAIL = "detail"
    CREATOR = "creator"

class SaveDataOptionEnum(str, Enum):
    CSV = "csv"
    DB = "db"
    JSON = "json"
    JSONL = "jsonl"
    SQLITE = "sqlite"
    MONGODB = "mongodb"
    EXCEL = "excel"

# Global variables to track crawler process
crawler_process = None
crawler_status = "idle"
crawler_started_at = None
current_config = None
logs = []
log_queue = queue.Queue()
process_lock = threading.Lock()  # Add a lock to prevent race conditions

# Variables to store login-related information
qr_code_image_path = None
waiting_for_verification_code = False
verification_phone_number = None

def index(request):
    return render(request, 'crawler_control/index.html')

def log_reader_thread(process):
    """Thread function to read logs from the subprocess"""
    global logs, qr_code_image_path, waiting_for_verification_code, verification_phone_number
    try:
        for line in iter(process.stdout.readline, ''):
            if line:
                # Add timestamp to the log line
                timestamp = datetime.now().strftime("%H:%M:%S")
                log_entry = {
                    'id': len(logs) + 1,
                    'timestamp': timestamp,
                    'level': 'info',
                    'message': line.strip()
                }
                
                logs.append(log_entry)
                
                # Check if the log contains information about needing a QR code or phone verification
                log_lower = line.lower()
                if 'qrcode' in log_lower and ('login' in log_lower or 'scan' in log_lower):
                    # This indicates we need to capture a QR code
                    # In a real implementation, we would capture the QR code from the browser
                    log_message("Detected QR code login requirement", "info")
                    
                elif 'phone' in log_lower and ('verify' in log_lower or 'code' in log_lower or 'sms' in log_lower):
                    # This indicates we need phone verification
                    log_message("Detected phone verification requirement", "info")
                    waiting_for_verification_code = True
                
                # Keep only the last 500 logs
                if len(logs) > 500:
                    logs = logs[-500:]
            
            # Check if process is still running
            if process.poll() is not None:
                break
    except Exception as e:
        timestamp = datetime.now().strftime("%H:%M:%S")
        log_entry = {
            'id': len(logs) + 1,
            'timestamp': timestamp,
            'level': 'error',
            'message': f'Error reading logs: {str(e)}'
        }
        logs.append(log_entry)

@csrf_exempt
def start_crawler(request):
    """
    Start the MediaCrawler with the given parameters
    """
    global crawler_process, crawler_status, crawler_started_at, current_config, logs
    
    if request.method == 'POST':
        try:
            # Get parameters from POST request
            platform = request.POST.get('platform', 'xhs')
            login_type = request.POST.get('login_type', 'qrcode')
            crawler_type = request.POST.get('crawler_type', 'search')
            keywords = request.POST.get('keywords', '')
            start_page = int(request.POST.get('start_page', 1))
            enable_comments = request.POST.get('enable_comments', 'false') == 'true'
            enable_sub_comments = request.POST.get('enable_sub_comments', 'false') == 'true'
            save_option = request.POST.get('save_option', 'jsonl')
            cookies = request.POST.get('cookies', '')
            headless = request.POST.get('headless', 'true') == 'true'
            specified_ids = request.POST.get('specified_ids', '')
            creator_ids = request.POST.get('creator_ids', '')
            
            # Validate platform
            try:
                PlatformEnum(platform)
            except ValueError:
                return JsonResponse({'status': 'error', 'message': 'Invalid platform'})
            
            # Validate login type
            try:
                LoginTypeEnum(login_type)
            except ValueError:
                return JsonResponse({'status': 'error', 'message': 'Invalid login type'})
            
            # Validate crawler type
            try:
                CrawlerTypeEnum(crawler_type)
            except ValueError:
                return JsonResponse({'status': 'error', 'message': 'Invalid crawler type'})
            
            # Validate save option
            try:
                SaveDataOptionEnum(save_option)
            except ValueError:
                return JsonResponse({'status': 'error', 'message': 'Invalid save option'})
            
            # Check if crawler is already running
            with process_lock:  # Use lock to prevent race conditions
                if crawler_process and crawler_process.poll() is None:
                    return JsonResponse({'status': 'error', 'message': 'Crawler is already running'})
            
            # Clear old logs
            logs = []
            
            # Build command line arguments
            cmd = ["python", os.path.join(os.path.dirname(__file__), "..", "..", "MediaCrawler-tic", "main.py")]
            
            cmd.extend(["--platform", platform])
            cmd.extend(["--lt", login_type])
            cmd.extend(["--type", crawler_type])
            cmd.extend(["--save_data_option", save_option])
            
            # Pass different arguments based on crawler type
            if crawler_type == "search" and keywords:
                cmd.extend(["--keywords", keywords])
            elif crawler_type == "detail" and specified_ids:
                cmd.extend(["--specified_id", specified_ids])
            elif crawler_type == "creator" and creator_ids:
                cmd.extend(["--creator_id", creator_ids])
            
            if start_page != 1:
                cmd.extend(["--start", str(start_page)])
            
            cmd.extend(["--get_comment", "true" if enable_comments else "false"])
            cmd.extend(["--get_sub_comment", "true" if enable_sub_comments else "false"])
            
            if cookies:
                cmd.extend(["--cookies", cookies])
            
            # Use headless mode based on user preference, but disable for login purposes
            # Setting headless to false allows users to see and interact with the login process
            # For QR code and phone login, we must disable headless mode to allow user interaction
            effective_headless = headless if login_type == 'cookie' else False
            cmd.extend(["--headless", "true" if effective_headless else "false"])
            
            # Log start information
            timestamp = datetime.now().strftime("%H:%M:%S")
            log_entry = {
                'id': len(logs) + 1,
                'timestamp': timestamp,
                'level': 'info',
                'message': f"Starting crawler: {' '.join(cmd)}"
            }
            logs.append(log_entry)
            
            try:
                # If using QR code login, start capturing QR codes
                if login_type == 'qrcode':
                    qr_handler = get_qr_code_handler()
                    qr_handler.start_capture(platform)
                
                # Start subprocess
                crawler_process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding='utf-8',
                    bufsize=1,
                    universal_newlines=True,
                    cwd=os.path.join(os.path.dirname(__file__), "..", "..", "MediaCrawler-tic"),
                    env={**os.environ, "PYTHONUNBUFFERED": "1"}
                )
                
                crawler_status = "running"
                crawler_started_at = datetime.now()
                
                # Store current config
                current_config = {
                    'platform': platform,
                    'crawler_type': crawler_type,
                    'keywords': keywords,
                    'start_page': start_page,
                    'enable_comments': enable_comments,
                    'enable_sub_comments': enable_sub_comments,
                    'save_option': save_option
                }
                
                # Start thread to read logs from subprocess
                log_thread = threading.Thread(target=log_reader_thread, args=(crawler_process,))
                log_thread.daemon = True
                log_thread.start()
                
                # Clean up old result files (keep only the 10 most recent)
                cleanup_old_result_files(max_files=10)
                
                timestamp = datetime.now().strftime("%H:%M:%S")
                log_entry = {
                    'id': len(logs) + 1,
                    'timestamp': timestamp,
                    'level': 'success',
                    'message': f"Crawler started on platform: {platform}, type: {crawler_type}"
                }
                logs.append(log_entry)
                
                return JsonResponse({'status': 'success', 'message': 'Crawler started successfully'})
                
            except Exception as e:
                crawler_status = "error"
                timestamp = datetime.now().strftime("%H:%M:%S")
                log_entry = {
                    'id': len(logs) + 1,
                    'timestamp': timestamp,
                    'level': 'error',
                    'message': f"Failed to start crawler: {str(e)}"
                }
                logs.append(log_entry)
                return JsonResponse({'status': 'error', 'message': f'Failed to start crawler: {str(e)}'})
                
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})
    
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'})

@csrf_exempt
def stop_crawler(request):
    """
    Stop the running MediaCrawler
    """
    global crawler_process, crawler_status, current_config
    
    if request.method == 'POST':
        try:
            with process_lock:  # Use lock to prevent race conditions
                if not crawler_process or crawler_process.poll() is not None:
                    return JsonResponse({'status': 'error', 'message': 'No crawler is running'})
                
                crawler_status = "stopping"
                timestamp = datetime.now().strftime("%H:%M:%S")
                log_entry = {
                    'id': len(logs) + 1,
                    'timestamp': timestamp,
                    'level': 'warning',
                    'message': "Sending termination signal to crawler process..."
                }
                logs.append(log_entry)
                
                try:
                    # On Windows, we need to handle process termination differently
                    import sys
                    if sys.platform.startswith('win'):
                        # On Windows, use CTRL_BREAK_EVENT to terminate the process group
                        import signal
                        crawler_process.send_signal(signal.CTRL_BREAK_EVENT)
                    else:
                        # On Unix-like systems, send SIGTERM
                        crawler_process.send_signal(signal.SIGTERM)
                    
                    # Wait for graceful exit (up to 15 seconds)
                    for _ in range(30):
                        if crawler_process.poll() is not None:
                            break
                        import time
                        time.sleep(0.5)
                    
                    # If still not exited, force kill
                    if crawler_process.poll() is None:
                        timestamp = datetime.now().strftime("%H:%M:%S")
                        log_entry = {
                            'id': len(logs) + 1,
                            'timestamp': timestamp,
                            'level': 'warning',
                            'message': "Process not responding, attempting to kill..."
                        }
                        logs.append(log_entry)
                        crawler_process.kill()
                    
                    # Wait a bit more to ensure process is terminated
                    for _ in range(10):
                        if crawler_process.poll() is not None:
                            break
                        import time
                        time.sleep(0.1)
                    
                    timestamp = datetime.now().strftime("%H:%M:%S")
                    log_entry = {
                        'id': len(logs) + 1,
                        'timestamp': timestamp,
                        'level': 'info',
                        'message': "Crawler process terminated"
                    }
                    logs.append(log_entry)
                    
                except Exception as e:
                    timestamp = datetime.now().strftime("%H:%M:%S")
                    log_entry = {
                        'id': len(logs) + 1,
                        'timestamp': timestamp,
                        'level': 'error',
                        'message': f"Error stopping crawler: {str(e)}"
                    }
                    logs.append(log_entry)
                    return JsonResponse({'status': 'error', 'message': f'Error stopping crawler: {str(e)}'})
                
                crawler_status = "idle"
                current_config = None
                
                # Clean up old result files (keep only the 10 most recent)
                cleanup_old_result_files(max_files=10)
                
                return JsonResponse({'status': 'success', 'message': 'Crawler stopped successfully'})
            
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})
    
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'})

def get_status(request):
    """
    Get the current status of the MediaCrawler
    """
    global crawler_status, current_config, crawler_started_at
    
    with process_lock:  # Use lock to ensure consistency
        # Update status based on actual process state
        if crawler_process and crawler_process.poll() is None:
            actual_status = "running"
        elif crawler_status == "stopping":
            actual_status = "stopping"
        else:
            actual_status = crawler_status if crawler_status != "running" else "idle"
        
        status_response = {
            "status": actual_status,
            "platform": current_config['platform'] if current_config else None,
            "crawler_type": current_config['crawler_type'] if current_config else None,
            "started_at": crawler_started_at.isoformat() if crawler_started_at else None,
            "error_message": None
        }
    
    return JsonResponse(status_response)

def get_logs(request):
    """
    Get the recent logs from the MediaCrawler
    """
    try:
        limit = int(request.GET.get('limit', 100))
        recent_logs = logs[-limit:] if limit > 0 else logs
        
        return JsonResponse({'logs': recent_logs})
        
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})

def login(request):
    """
    Handle the login process
    """
    if request.method == 'POST':
        login_type = request.POST.get('login_type', 'qrcode')
        
        if login_type == 'qrcode':
            return JsonResponse({'status': 'redirect', 'url': '/login/qrcode/'})
        elif login_type == 'phone':
            return JsonResponse({'status': 'redirect', 'url': '/login/phone/'})
        else:
            return JsonResponse({'status': 'error', 'message': 'Invalid login type'})
    
    return render(request, 'crawler_control/login.html')

@csrf_exempt
def qrcode_login(request):
    """
    Handle QR code login process
    """
    if request.method == 'GET':
        # This would normally display the QR code to scan
        return render(request, 'crawler_control/qrcode_login.html')
    
    elif request.method == 'POST':
        # Handle the QR code scanning confirmation
        try:
            # In a real implementation, this would interact with the MediaCrawler
            # to initiate QR code login and return the QR code image
            return JsonResponse({
                'status': 'success', 
                'message': 'QR code login initiated',
                'qrcode_url': '/static/qrcode.png'  # Placeholder
            })
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})

@csrf_exempt
def phone_login(request):
    """
    Handle phone login process
    """
    if request.method == 'GET':
        return render(request, 'crawler_control/phone_login.html')
    
    elif request.method == 'POST':
        try:
            phone_number = request.POST.get('phone_number')
            
            # In a real implementation, this would trigger sending an SMS
            # and handle the verification process
            return JsonResponse({
                'status': 'success',
                'message': 'Verification code sent to your phone',
                'phone_number': phone_number
            })
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})

def log_message(message: str, level: str = "info"):
    """
    Add a log message to the logs list
    """
    global logs
    import time
    
    log_entry = {
        'id': len(logs) + 1,
        'timestamp': datetime.now().strftime("%H:%M:%S"),
        'level': level,
        'message': message
    }
    
    logs.append(log_entry)
    
    # Keep last 500 logs
    if len(logs) > 500:
        logs = logs[-500:]

def get_qr_code(request):
    """
    Return the current QR code image if available
    """
    import base64
    import os
    
    # Get the QR code handler and check for the latest QR code
    qr_handler = get_qr_code_handler()
    qr_code_path = qr_handler.get_latest_qr_code_path()
    
    if qr_code_path and os.path.exists(qr_code_path):
        try:
            with open(qr_code_path, "rb") as img_file:
                img_data = base64.b64encode(img_file.read()).decode('utf-8')
                return JsonResponse({
                    'status': 'success',
                    'qr_code_data': f"data:image/png;base64,{img_data}",
                    'qr_code_path': qr_code_path
                })
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})
    else:
        return JsonResponse({'status': 'error', 'message': 'No QR code available'})

@csrf_exempt
def submit_verification_code(request):
    """
    Submit the verification code received via SMS
    """
    global waiting_for_verification_code, verification_phone_number
    if request.method == 'POST':
        try:
            verification_code = request.POST.get('verification_code')
            phone_number = request.POST.get('phone_number')
            
            # In a real implementation, this would send the verification code to the MediaCrawler process
            # For now, we'll just log it
            log_message(f"Received verification code {verification_code} for phone {phone_number}", "info")
            
            # Reset the verification state
            waiting_for_verification_code = False
            verification_phone_number = None
            
            return JsonResponse({
                'status': 'success',
                'message': 'Verification code submitted successfully'
            })
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})
    
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'})

def get_results_directory():
    """Get the directory where crawler results are stored"""
    # Default to data directory in MediaCrawler-tic project
    results_dir = os.path.join(os.path.dirname(__file__), "..", "..", "MediaCrawler-tic", "data")
    return results_dir

def get_result_files(request):
    """Get list of result files from the data directory"""
    try:
        results_dir = get_results_directory()
        if not os.path.exists(results_dir):
            return JsonResponse({'files': []})
        
        # Get all files in the results directory and subdirectories
        result_files = []
        for root, dirs, files in os.walk(results_dir):
            for file in files:
                if file.endswith(('.csv', '.json', '.jsonl', '.xlsx', '.db', '.sqlite')):
                    file_path = os.path.relpath(os.path.join(root, file), results_dir)
                    abs_path = os.path.join(results_dir, file_path)
                    file_size = os.path.getsize(abs_path)
                    mod_time = os.path.getmtime(abs_path)
                    result_files.append({
                        'name': file,
                        'path': file_path,
                        'size': file_size,
                        'modified': datetime.fromtimestamp(mod_time).strftime('%Y-%m-%d %H:%M:%S'),
                        'full_path': abs_path
                    })
        
        # Sort files by modification time (newest first)
        result_files.sort(key=lambda x: x['modified'], reverse=True)
        
        # Keep only the 10 most recent files
        result_files = result_files[:10]
        
        return JsonResponse({'files': result_files})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})


def download_result_file(request, file_path):
    """Download a specific result file"""
    try:
        results_dir = get_results_directory()
        full_file_path = os.path.join(results_dir, file_path)
        
        # Security check: ensure the file is within the results directory
        if not full_file_path.startswith(os.path.abspath(results_dir)):
            return JsonResponse({'status': 'error', 'message': 'Invalid file path'})
        
        if not os.path.exists(full_file_path):
            return JsonResponse({'status': 'error', 'message': 'File not found'})
        
        # Determine the content type based on file extension
        content_type, _ = mimetypes.guess_type(full_file_path)
        if content_type is None:
            content_type = 'application/octet-stream'
        
        response = FileResponse(
            open(full_file_path, 'rb'),
            content_type=content_type,
            as_attachment=True,
            filename=os.path.basename(full_file_path)
        )
        return response
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})


def cleanup_old_result_files(max_files=10):
    """Remove old result files, keeping only the most recent ones"""
    try:
        results_dir = get_results_directory()
        if not os.path.exists(results_dir):
            return
        
        # Get all files in the results directory and subdirectories
        all_files = []
        for root, dirs, files in os.walk(results_dir):
            for file in files:
                if file.endswith(('.csv', '.json', '.jsonl', '.xlsx', '.db', '.sqlite')):
                    file_path = os.path.join(root, file)
                    mod_time = os.path.getmtime(file_path)
                    all_files.append((file_path, mod_time))
        
        # Sort files by modification time (newest first)
        all_files.sort(key=lambda x: x[1], reverse=True)
        
        # Remove files beyond the limit
        for file_path, mod_time in all_files[max_files:]:
            try:
                os.remove(file_path)
                print(f"Removed old result file: {file_path}")
            except OSError as e:
                print(f"Error removing file {file_path}: {e}")
    except Exception as e:
        print(f"Error during cleanup: {e}")
