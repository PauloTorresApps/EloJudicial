from django.urls import path

from . import views_processos

app_name = 'processos'

urlpatterns = [
    path('', views_processos.lista, name='lista'),
    path('avisos/', views_processos.avisos, name='avisos'),
    path('avisos/dados/', views_processos.avisos_dados, name='avisos_dados'),
]
