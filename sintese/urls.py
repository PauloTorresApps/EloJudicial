from django.urls import path

from . import views

app_name = 'sintese'

urlpatterns = [
    path('', views.sinteses, name='sinteses'),
]
