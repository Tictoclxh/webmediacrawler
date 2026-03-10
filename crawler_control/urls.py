from django.urls import path
from . import views

app_name = 'crawler_control'

urlpatterns = [
    path('', views.index, name='index'),
    path('start/', views.start_crawler, name='start_crawler'),
    path('stop/', views.stop_crawler, name='stop_crawler'),
    path('status/', views.get_status, name='get_status'),
    path('logs/', views.get_logs, name='get_logs'),
    path('results/', views.get_result_files, name='get_result_files'),
    path('download/<path:file_path>/', views.download_result_file, name='download_result_file'),
    path('cleanup/', views.cleanup_old_result_files, name='cleanup_result_files'),
    path('login/', views.login, name='login'),
    path('login/qrcode/', views.qrcode_login, name='qrcode_login'),
    path('login/phone/', views.phone_login, name='phone_login'),
    path('qr-code/', views.get_qr_code, name='get_qr_code'),
    path('submit-verification-code/', views.submit_verification_code, name='submit_verification_code'),
]
