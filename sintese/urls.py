from django.urls import path

from . import views

app_name = 'sintese'

urlpatterns = [
    path('', views.sinteses, name='sinteses'),
    path('<int:pk>/', views.sintese, name='sintese'),
    path('gerar/<int:ambiente_pk>/<str:numero>/', views.gerar, name='gerar'),
    path('execucoes/<int:pk>/', views.execucao, name='execucao'),
    path('execucoes/<int:pk>/andamento/', views.andamento, name='andamento'),
    path('execucoes/<int:pk>/aprovar/', views.aprovar, name='aprovar'),
    path('execucoes/<int:pk>/linha-do-tempo/', views.linha_do_tempo, name='linha_do_tempo'),
    path('execucoes/<int:pk>/atualizar/', views.atualizar, name='atualizar'),
    path('execucoes/<int:pk>/ingerir-citados/', views.ingerir_citados, name='ingerir_citados'),
    path('execucoes/<int:pk>/decidir/', views.decidir, name='decidir'),
    path('execucoes/<int:pk>/documento.<str:formato>', views.baixar, name='baixar'),
]
