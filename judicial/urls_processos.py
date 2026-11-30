from django.urls import path

from . import views_processos

app_name = 'processos'

urlpatterns = [
    path('', views_processos.lista, name='lista'),
]
