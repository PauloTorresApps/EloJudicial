from django.urls import path

from . import views_processos

app_name = 'painel'

# Painel: página principal do ambiente selecionado (processos com avisos pendentes).
urlpatterns = [
    path('', views_processos.painel, name='index'),
    path('avisos/', views_processos.painel_avisos, name='avisos'),
    path('avisos/<int:pk>/abrir-prazo/', views_processos.abrir_prazo, name='abrir_prazo'),
]
