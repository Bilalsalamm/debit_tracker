from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("personal-spending/", views.personal_spending, name="personal_spending"),
    path("history/", views.transaction_history, name="history"),
    path("history/download/", views.download_history, name="history_download"),
    path("history/download/pdf/", views.download_history_pdf, name="history_download_pdf"),
]