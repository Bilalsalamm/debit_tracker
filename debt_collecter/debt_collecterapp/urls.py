from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("history/", views.transaction_history, name="history"),
    path("history/download/", views.download_history, name="history_download"),
    path("history/download/pdf/", views.download_history_pdf, name="history_download_pdf"),
]